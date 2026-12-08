import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

const root = document.documentElement;
const params = new URLSearchParams(location.search);
const lang = params.get("lang") === "es" ? "es" : "en";
const byId = (id) => document.getElementById(id);
const workspace = document.querySelector(".workspace");
const viewport = byId("viewer");
const status = byId("status");
const viewButtons = [...document.querySelectorAll("[data-view]")];
const zoomButtons = [...document.querySelectorAll("[data-zoom]")];
const strings = {
  en: {
    title: "FT412 V3 3D viewer",
    back: "← Back to V3",
    perspective: "Perspective",
    top: "Top",
    panel: "USB panel",
    exit: "Cable exit",
    gestures: "Drag or use the arrow keys to rotate. Pinch or scroll to zoom.",
    openBay: "Lid removed. Teal shows USB-B and beige shows the two power leads.",
    poster: "CAD view of the FT412 V3 rack with ten iPhones and the full Sentient logo engraved on the continuous lid.",
    views: "Model views",
    zoom: "Zoom",
    zoomIn: "Zoom in",
    zoomOut: "Zoom out",
    loading: "Loading the 3D model…",
    fallback: "The 3D viewer could not load. Showing the CAD render.",
  },
  es: {
    title: "Visor 3D de la FT412 V3",
    back: "← Volver a la V3",
    perspective: "Perspectiva",
    top: "Planta",
    panel: "Panel USB",
    exit: "Pasacables",
    gestures: "Arrastrá o usá las flechas para girar. Pellizcá o usá la rueda para acercar.",
    openBay: "Vista con la tapa retirada. El USB-B se muestra en verde azulado y las dos alimentaciones en beige.",
    poster: "Vista CAD del rack FT412 V3 con diez iPhones y el logo completo de Sentient grabado en la tapa continua.",
    views: "Vistas del modelo",
    zoom: "Acercamiento",
    zoomIn: "Acercar",
    zoomOut: "Alejar",
    loading: "Cargando el modelo 3D…",
    fallback: "No se pudo cargar el visor 3D. Se muestra la imagen del modelo.",
  },
}[lang];

root.lang = lang;
document.title = `${strings.title} · Living in a Cat World`;
for (const element of document.querySelectorAll("[data-text]")) {
  element.textContent = strings[element.dataset.text];
}
byId("back").href = `${lang === "es" ? "/es" : ""}/v2/v3/#viewer`;
byId("poster").alt = strings.poster;
byId("views").setAttribute("aria-label", strings.views);
byId("zoom").setAttribute("aria-label", strings.zoom);
for (const button of zoomButtons) {
  button.setAttribute("aria-label", button.dataset.zoom === "in" ? strings.zoomIn : strings.zoomOut);
}

if (root.classList.contains("embed") && window.parent !== window) {
  new ResizeObserver(() => {
    const height = Math.ceil(workspace.getBoundingClientRect().height);
    window.parent.postMessage({ type: "ft412:visor-height", height }, location.origin);
  }).observe(workspace);
}

function setStatus(state, message = "") {
  root.dataset.render = state;
  status.textContent = message;
  status.hidden = !message;
  byId("toolbar").hidden = state !== "live";
  byId("gestures").hidden = state !== "live";
}

async function createViewer() {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  const canvas = renderer.domElement;
  canvas.setAttribute("aria-label", strings.title);
  canvas.setAttribute("aria-describedby", "gestures");
  canvas.tabIndex = 0;

  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera();
  const controls = new OrbitControls(camera, canvas);
  controls.minZoom = .7;
  controls.maxZoom = 5;
  controls.zoomToCursor = true;
  const ambient = new THREE.HemisphereLight(0xffffff, 0xb8b9ac, 1.8);
  const key = new THREE.DirectionalLight(0xfff7e9, 2);
  key.position.set(-2, 5, 3);
  const fill = new THREE.DirectionalLight(0xd9efff, 1.15);
  fill.position.set(4, 2, -3);
  scene.add(ambient, key, fill);

  let environment;
  let model;
  let observer;
  let disposed = false;
  function dispose() {
    if (disposed) return;
    disposed = true;
    observer?.disconnect();
    controls.dispose();
    canvas.remove();
    model?.traverse((part) => {
      if (!part.isMesh) return;
      part.geometry.dispose();
      part.material.dispose();
    });
    environment?.dispose();
    renderer.dispose();
  }
  canvas.addEventListener("webglcontextlost", (event) => {
    event.preventDefault();
    dispose();
    setStatus("static", strings.fallback);
  }, { once: true });
  viewport.prepend(canvas);

  try {
    const room = new RoomEnvironment();
    const pmrem = new THREE.PMREMGenerator(renderer);
    try {
      environment = pmrem.fromScene(room, .04);
      scene.environment = environment.texture;
      scene.environmentIntensity = .7;
    } finally {
      room.dispose();
      pmrem.dispose();
    }

    model = (await new GLTFLoader().loadAsync(new URL("./ft412-v3.glb?rev=r06-horizontal", import.meta.url).href)).scene;
    const topAssembly = model.getObjectByName("TopAssembly");
    const integratedBase = model.getObjectByName("IntegratedBase");
    const rearWiring = model.getObjectByName("RearBayWiring");
    if (!topAssembly || !integratedBase || !rearWiring) throw new Error("R06 geometry unavailable");
    const bounds = new THREE.Box3().setFromObject(model);
    if (disposed || bounds.isEmpty()) throw new Error("Model unavailable");
    const radius = bounds.getBoundingSphere(new THREE.Sphere()).radius;
    const interiorBounds = new THREE.Box3().setFromObject(integratedBase)
      .union(new THREE.Box3().setFromObject(rearWiring));
    scene.add(model);
    camera.near = radius * .01;
    camera.far = radius * 10;

    const directions = {
      reset: new THREE.Vector3(1, 1.45, .72),
      top: new THREE.Vector3(.001, 1, 0),
      panel: new THREE.Vector3(1, 1.1, .45),
      exit: new THREE.Vector3(.34, 1.44, 1),
    };
    const right = new THREE.Vector3();
    const up = new THREE.Vector3();
    const offset = new THREE.Vector3();
    const spherical = new THREE.Spherical();
    let framedWidth;
    let framedHeight;

    function draw() {
      if (disposed) return;
      renderer.render(scene, camera);
      zoomButtons[0].disabled = camera.zoom <= controls.minZoom;
      zoomButtons[1].disabled = camera.zoom >= controls.maxZoom;
    }

    function resize() {
      const { clientWidth: width, clientHeight: height } = viewport;
      if (!width || !height || disposed) return;
      const aspect = width / height;
      const half = Math.max(framedHeight, framedWidth / aspect) * 1.12;
      Object.assign(camera, { left: -half * aspect, right: half * aspect, top: half, bottom: -half });
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
      draw();
    }

    function setView(name) {
      const open = name === "exit";
      topAssembly.visible = !open;
      rearWiring.visible = open;
      byId("gestures").textContent = open ? strings.openBay : strings.gestures;
      const viewBounds = open ? interiorBounds : bounds;
      const center = viewBounds.getCenter(new THREE.Vector3());
      const corners = [];
      for (const x of [viewBounds.min.x, viewBounds.max.x]) {
        for (const y of [viewBounds.min.y, viewBounds.max.y]) {
          for (const z of [viewBounds.min.z, viewBounds.max.z]) {
            corners.push(new THREE.Vector3(x, y, z).sub(center));
          }
        }
      }
      controls.target.copy(center);
      camera.position.copy(center).addScaledVector(directions[name], radius * 3.2 / directions[name].length());
      camera.zoom = 1;
      camera.lookAt(center);
      camera.updateMatrixWorld();
      right.setFromMatrixColumn(camera.matrixWorld, 0);
      up.setFromMatrixColumn(camera.matrixWorld, 1);
      framedWidth = Math.max(...corners.map((corner) => Math.abs(corner.dot(right))));
      framedHeight = Math.max(...corners.map((corner) => Math.abs(corner.dot(up))));
      resize();
      controls.update();
    }

    setView(params.get("view") === "exit" ? "exit" : "reset");
    controls.addEventListener("change", draw);
    observer = new ResizeObserver(resize);
    observer.observe(viewport);
    for (const button of viewButtons) {
      button.addEventListener("click", () => setView(button.dataset.view));
    }
    for (const button of zoomButtons) {
      button.addEventListener("click", () => {
        const factor = button.dataset.zoom === "in" ? 1.25 : .8;
        camera.zoom = THREE.MathUtils.clamp(camera.zoom * factor, controls.minZoom, controls.maxZoom);
        camera.updateProjectionMatrix();
        draw();
      });
    }
    canvas.addEventListener("keydown", (event) => {
      const step = .16;
      const angles = {
        ArrowLeft: [step, 0],
        ArrowRight: [-step, 0],
        ArrowUp: [0, -step],
        ArrowDown: [0, step],
      };
      if (!Object.hasOwn(angles, event.key)) return;
      event.preventDefault();
      const [horizontal, vertical] = angles[event.key];
      spherical.setFromVector3(offset.copy(camera.position).sub(controls.target));
      spherical.theta += horizontal;
      spherical.phi += vertical;
      spherical.makeSafe();
      camera.position.copy(controls.target).add(offset.setFromSpherical(spherical));
      controls.update();
    });
  } catch (error) {
    dispose();
    throw error;
  }
}

setStatus("loading", strings.loading);
try {
  await createViewer();
  setStatus("live");
} catch {
  setStatus("static", strings.fallback);
}
