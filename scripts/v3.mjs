const rendering = "/assets/editions/v3-module.webp?rev=r05";
const viewer = "/assets/v3/visor/";

const copy = {
  es: {
    homeHref: "/es/",
    consoleHref: "/es/v2/",
    moduleHref: "/es/v2/v3/",
    console: "Consola V2",
    module: "Módulo V3",
    title: "Un módulo para",
    emphasis: "diez iPhone.",
    intro: "La V3 se diseñó como módulo adjunto de la consola V2. La V2 asigna las tareas y Virtual Entity las ejecuta de forma autónoma en la Raspberry Pi 5 del módulo.",
    viewFiles: "Ver archivos de fabricación",
    viewConsole: "Ver la consola V2",
    viewerTitle: "Visor 3D interactivo de la FT412 V3",
    loadViewer: "Cargar modelo 3D",
    openViewer: "Abrir visor completo",
    alt: "Vista CAD del módulo V3 con diez iPhone de canto, cada uno conectado por cable USB. La tapa cubre el hub y deja accesibles los once pulsadores.",
    hardware: "Un puerto por teléfono",
    panel: "Diez cables cortos conectan los iPhone a los diez USB-A de datos del hub Wenter. El undécimo puerto, de color rojo, queda libre para cargar otro dispositivo.",
    buttons: "Cada puerto tiene su propio pulsador. La tapa, con la marca Sentient sobre la fila de USB, cubre el cuerpo del hub y deja al alcance los once botones.",
    cableExit: "La R05 añade un compartimento trasero de 84 mm con espacio para que el USB-B recto del Wenter describa una curva de 50 mm de radio. Retirá la tapa para tender los cables y colocar las dos alimentaciones en el pasacables de 34 × 21,8 mm. Los adaptadores quedan fuera.",
    footprint: "Huella de la carcasa",
    pitch: "Entre centros de ranuras",
    hub: "Hub USB con alimentación externa",
    print: "Fabricar el módulo V3",
    printDetail: "El proyecto R05 está preparado para PETG en la Bambu Lab X2D con boquilla de 0,4 mm. Imprimí primero las plantillas del panel y del pasacables para comprobar el encaje con tu Wenter y sus cables.",
    project: "Descargar proyecto Bambu (3MF)",
    step: "Descargar ensamble CAD (STEP)",
    attachment: "Módulo adjunto",
    cardTitle: "V3 para diez iPhone",
    cardDetail: "La V2 asigna el trabajo. El módulo V3 incorpora una Raspberry Pi 5 que ejecuta Virtual Entity y conecta cada iPhone por USB.",
    explore: "Explorar el módulo V3",
  },
  en: {
    homeHref: "/",
    consoleHref: "/v2/",
    moduleHref: "/v2/v3/",
    console: "V2 console",
    module: "V3 module",
    title: "One module for",
    emphasis: "ten iPhones.",
    intro: "V3 is designed as an add-on to the V2 console. V2 assigns tasks and Virtual Entity carries them out autonomously on the module’s Raspberry Pi 5.",
    viewFiles: "See build files",
    viewConsole: "Explore the V2 console",
    viewerTitle: "Interactive FT412 V3 model",
    loadViewer: "Load 3D model",
    openViewer: "Open full viewer",
    alt: "CAD view of the V3 module with ten iPhones resting on their long edges, each connected by USB. The lid covers the hub and leaves all eleven switches accessible.",
    hardware: "One port per phone",
    panel: "Ten short cables connect the iPhones to the Wenter hub’s ten USB-A data ports. The eleventh port, marked in red, stays free for charging another device.",
    buttons: "Each port has its own switch. The lid carries the Sentient mark above the USB ports and covers the hub body, leaving all eleven switches within reach.",
    cableExit: "R05 adds an 84 mm rear compartment with room for a 50 mm bend radius behind the straight Wenter USB-B plug. Remove the cover to lay the cables into place and seat both power cords in the 34 × 21.8 mm outlet. The adapters stay outside.",
    footprint: "Enclosure footprint",
    pitch: "Phone slot spacing, centre to centre",
    hub: "Externally powered USB hub",
    print: "Build the V3 module",
    printDetail: "The R05 project is set up for PETG on the Bambu Lab X2D with a 0.4 mm nozzle. Print the panel and cable-outlet templates first to check the fit of your Wenter hub and its cables.",
    project: "Download Bambu project (3MF)",
    step: "Download CAD assembly (STEP)",
    attachment: "Add-on module",
    cardTitle: "V3 for ten iPhones",
    cardDetail: "V2 assigns the work. The V3 module houses a Raspberry Pi 5 that runs Virtual Entity and connects to each iPhone over USB.",
    explore: "Explore the V3 module",
  },
};

export function v3Page(lang) {
  const w = copy[lang];
  const fullViewer = `${viewer}?lang=${lang}&amp;rev=r05`;
  return `<div class="wrap v3-page">
  <div class="crumb"><a href="${w.homeHref}">FT412</a><span aria-hidden="true">/</span><a href="${w.consoleHref}">${w.console}</a><span aria-hidden="true">/</span><span aria-current="page">${w.module}</span></div>
  <section class="hero version-hero v3-hero" aria-labelledby="v3-title">
    <div class="hero-copy"><p class="kicker">FT412 V2 <span>/</span> ${w.module}</p>
      <h1 id="v3-title">${w.title} <em>${w.emphasis}</em></h1><p class="lead">${w.intro}</p>
      <div class="actions"><a class="button" href="#print">${w.viewFiles}</a><a class="button quiet" href="${w.consoleHref}">${w.viewConsole}</a></div>
    </div>
    <section id="viewer" class="v3-viewer" aria-label="${w.viewerTitle}">
      <div class="viewer-box" data-viewer-box data-src="${viewer}?embed=1&amp;lang=${lang}&amp;rev=r05" data-title="${w.viewerTitle}">
        <div class="viewer-poster">
          <img src="${rendering}" width="1600" height="1200" fetchpriority="high" decoding="async" alt="${w.alt}">
          <a class="button load-model" href="${fullViewer}" data-load>${w.loadViewer}</a>
        </div>
      </div>
      <a class="text-action v3-viewer-link" href="${fullViewer}">${w.openViewer}</a>
    </section>
  </section>
  <section class="section v3-hardware" aria-labelledby="v3-hardware-heading">
    <div class="section-head"><h2 id="v3-hardware-heading">${w.hardware}</h2><div><p>${w.panel}</p><p>${w.buttons}</p><p>${w.cableExit}</p></div></div>
    <div class="spec-strip"><div><b>242 × 326 mm</b><span>${w.footprint}</span></div><div><b>20 mm</b><span>${w.pitch}</span></div><div><b>Wenter B0BH252R3J</b><span>${w.hub}</span></div></div>
  </section>
  <section id="print" class="section closing" aria-labelledby="v3-build-heading">
    <div><h2 id="v3-build-heading">${w.print}</h2><p>${w.printDetail}</p></div>
    <div class="actions"><a class="button" href="/downloads/ft412-v3.3mf?rev=r05" download="FT412-V3-R05-PETG-X2D.3mf">${w.project}</a><a class="button quiet" href="/downloads/ft412-v3.step?rev=r05" download="FT412-V3-R05.step">${w.step}</a></div>
  </section></div>`;
}

export function v3ModuleSection(lang) {
  const w = copy[lang];
  return `<section class="section hero v3-module" aria-labelledby="v3-module-heading">
    <div class="hero-copy"><p class="kicker">FT412 V2 <span>/</span> ${w.attachment}</p>
      <h2 id="v3-module-heading">${w.cardTitle}</h2><p class="lead">${w.cardDetail}</p>
      <div class="actions"><a class="button" href="${w.moduleHref}">${w.explore}</a></div>
    </div>
    <figure class="model-stage v3-stage"><img src="${rendering}" width="1600" height="1200" loading="lazy" decoding="async" alt="${w.alt}"></figure>
  </section>`;
}
