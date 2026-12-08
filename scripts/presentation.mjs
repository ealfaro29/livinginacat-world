import { esc } from "./lib.mjs";
import { v3ModuleSection } from "./v3.mjs";

const v1Name = "Alfonsito";
export const v1Label = `V1 · ${v1Name}`;

const words = {
  en: {
    home: "Overview",
    v1: v1Label,
    v2: "V2 · Console",
    v3: "V3 · Module",
    guide: "Assembly guide",
    files: "Documentation",
    skip: "Skip to content",
    lang: "Read in Spanish",
    footer: "An open hardware project based on PhysiClaw.",
    license: "Credits & licenses",
  },
  es: {
    home: "Inicio",
    v1: v1Label,
    v2: "V2 · Consola",
    v3: "V3 · Módulo",
    guide: "Guía de montaje",
    files: "Documentación",
    skip: "Ir al contenido",
    lang: "Leer en inglés",
    footer: "Un proyecto de hardware abierto basado en PhysiClaw.",
    license: "Créditos y licencias",
  },
};
export const route = (lang, page = "home") =>
  (lang === "es" ? "/es/" : "/") + (page === "home" ? "" : page + "/");
const t = (lang, en, es) => (lang === "es" ? es : en);
const viewer = "/assets/v2/visor/";
const mechanical = "/assets/v2/visor/ft412-v2-step.zip";
const versionImage = {
  v1: "/assets/editions/v1-corexy.webp",
  v2: "/assets/editions/v2-console.webp",
};

export function shell({
  site,
  title,
  description,
  lang = "en",
  page = "",
  url,
  body,
  other,
  noindex = false,
  social,
  assets,
}) {
  const w = words[lang];
  const publicUrl = url ?? route(lang, page);
  const alternate =
    other ??
    (["home", "v1", "v2", "v2/v3"].includes(page)
      ? route(lang === "es" ? "en" : "es", page)
      : null);
  const nav = [
    ["home", w.home],
    ["v1", w.v1],
    ["v2", w.v2],
    ["v2/v3", w.v3],
  ];
  const returnHome = page === "v2/v3"
    ? `<div class="wrap return-row"><a class="return-home" href="${route(lang, "v2")}">← ${t(lang, "Back to V2", "Volver a la V2")}</a></div>`
    : page === "home" ? "" : `<div class="wrap return-row"><a class="return-home" data-landing href="${route(lang)}">← ${t(lang, "Back to home", "Volver al inicio")}</a></div>`;
  const brand = `<img width="36" height="36" src="/assets/brand/robot-cat-48.png" alt=""><span>living in a cat world</span>`;
  return `<!doctype html><html lang="${lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(title)} · ${esc(site.name)}</title><meta name="description" content="${esc(description)}"><meta name="theme-color" content="#faf9f5"><link rel="canonical" href="${site.url + publicUrl}">${alternate ? `<link rel="alternate" hreflang="${lang}" href="${site.url + publicUrl}"><link rel="alternate" hreflang="${lang === "es" ? "en" : "es"}" href="${site.url + alternate}">` : ""}${noindex ? '<meta name="robots" content="noindex,follow">' : ""}<meta property="og:type" content="website"><meta property="og:site_name" content="living in a cat world"><meta property="og:title" content="${esc(title)}"><meta property="og:description" content="${esc(description)}"><meta property="og:url" content="${site.url + publicUrl}"><meta property="og:image" content="${site.url + (social ?? versionImage.v2)}"><meta name="twitter:card" content="summary_large_image"><link rel="icon" type="image/png" href="/assets/brand/robot-cat-48.png"><link rel="stylesheet" href="${assets.css}"><script src="${assets.js}" defer></script></head>
<body><a class="skip" href="#main">${w.skip}</a><header class="mast"><div class="wrap mast-inner"><a class="wordmark" href="${route(lang)}">${brand}</a><nav class="primary" aria-label="${t(lang, "Main navigation", "Navegación principal")}">${nav.map(([p, label]) => `<a href="${route(lang, p)}"${page === p ? ' aria-current="page"' : ""}>${label}</a>`).join("")}</nav><div class="mast-tools"><a class="manual-link" href="/documentation/assembly/?home=${lang}">${w.guide}</a>${alternate ? `<a class="lang" href="${alternate}" hreflang="${lang === "es" ? "en" : "es"}" aria-label="${w.lang}">${lang === "es" ? "EN" : "ES"}</a>` : ""}</div></div></header>
<main id="main">${returnHome}${body}</main><footer class="foot"><div class="wrap foot-inner"><div><a class="foot-brand" href="${route(lang)}">living in a cat world</a><p>${w.footer}</p></div><nav aria-label="${t(lang, "Resources", "Recursos")}"><a href="${route(lang, "v1")}">${w.v1}</a><a href="${route(lang, "v2")}">V2</a><a href="${route(lang, "v2/v3")}">${w.v3}</a><a href="${route(lang, "documentation")}">${w.files}</a><a href="/documentation/attribution/">${w.license}</a></nav></div></footer></body></html>`;
}
function link(href, label, secondary = false, download = false) {
  return `<a class="button${secondary ? " quiet" : ""}" href="${esc(href)}"${download ? " download" : ""}>${esc(label)}</a>`;
}
function image(version, alt, priority = false) {
  return `<img src="${versionImage[version]}" alt="${esc(alt)}" width="1600" height="1200" ${priority ? 'fetchpriority="high"' : 'loading="lazy"'} decoding="async">`;
}
function navCrumb(lang, label) {
  return `<div class="crumb"><a href="${route(lang)}">FT412</a><span aria-hidden="true">/</span><span>${esc(label)}</span></div>`;
}
const models = {
  en: {
    v1: {
      title: v1Name,
      detail: "Aluminum frame · CoreXY drive",
      alt: "CAD view of Alfonsito with its open aluminum frame and an iPhone bed in the center.",
    },
    v2: {
      title: "Integrated console",
      detail: "196 × 302 × 231 mm · nominal height",
      alt: "Three-quarter CAD view of the V2 console with a front display, iPhone bed and overhead camera.",
    },
  },
  es: {
    v1: {
      title: v1Name,
      detail: "Marco de aluminio · transmisión CoreXY",
      alt: "Vista CAD de Alfonsito con su marco abierto de aluminio y la cama del iPhone en el centro.",
    },
    v2: {
      title: "Consola integrada",
      detail: "196 × 302 × 231 mm · altura nominal",
      alt: "Vista en perspectiva de la consola V2 con la pantalla frontal, la cama del iPhone y la cámara superior.",
    },
  },
};
function modelStage(lang, initial = "v2", selectable = false) {
  const labels = models[lang],
    versions = selectable ? ["v2", "v1"] : [initial];
  return `<figure class="model-stage" data-model-stage><div class="stage-bar"><span class="drawing-key">${t(lang, "CAD study", "Estudio CAD")}</span>${selectable ? `<div class="segments" role="group" aria-label="${t(lang, "Compare designs", "Comparar diseños")}">${versions.map((k) => `<button type="button" data-model="${k}" aria-controls="drawing-${k}" aria-pressed="${k === initial}">${k.toUpperCase()}</button>`).join("")}</div>` : `<span class="model-id">FT412 / ${initial.toUpperCase()}</span>`}</div>
${versions.map((k) => `<div class="model-view" id="drawing-${k}" data-drawing="${k}"${k === initial ? "" : " hidden"}><div class="render">${image(k, labels[k].alt, k === initial)}</div><div class="drawing-caption"><strong>${labels[k].title}</strong><span>${labels[k].detail}</span></div></div>`).join("")}</figure>`;
}
export function homePage(lang) {
  const es = lang === "es",
    tr = (a, b) => t(lang, a, b);
  return `<div class="wrap"><section class="hero home-hero"><div class="hero-copy"><p class="kicker">FT412 <span>/</span> ${tr("Open hardware", "Hardware abierto")}</p><h1>${es ? "Un robot que usa <em>un iPhone.</em>" : "A robot that uses <em>an iPhone.</em>"}</h1><p class="lead">${tr("A camera reads the screen. Two motors move a conductive tip to tap the glass. Alfonsito is the working V1 prototype. V2 brings the mechanism into a printed console.", "Una cámara observa la pantalla. Dos motores mueven una punta conductora para tocar el vidrio. Alfonsito es el prototipo V1 en funcionamiento. La V2 integra el mecanismo en una consola impresa.")}</p><div class="actions">${link(route(lang, "v2"), tr("Explore V2", "Explorar la V2"))}${link(route(lang, "v1"), tr("See Alfonsito", "Ver a Alfonsito"), true)}</div></div>${modelStage(lang, "v2", true)}</section>
<section class="section versions" aria-labelledby="versions"><div class="section-head"><h2 id="versions">${tr("The two versions", "Las dos versiones")}</h2><p>${tr("The same motion system, built around two different frames.", "El mismo sistema de movimiento en dos estructuras distintas.")}</p></div><div class="edition-grid">
<article class="edition">
  <div class="edition-top"><span class="edition-id">V1</span><span>${tr("Working prototype", "Prototipo en funcionamiento")}</span></div>
  <h3><a href="${route(lang, "v1")}">${v1Name}</a></h3>
  <p>${tr("Alfonsito has operated the iPhone calculator with physical taps. Entity by Sentient coordinates the camera, the stylus and the task queue.", "Alfonsito ya operó la calculadora del iPhone con toques físicos. Entity by Sentient coordina la cámara, la punta y la cola de tareas.")}</p>
  <div class="row-links"><a href="${route(lang, "v1")}#entity">${tr("How Entity works", "Cómo funciona Entity")}</a><a href="${route(lang, "v1")}#parts">${tr("Parts & cost", "Piezas e inversión")}</a><a href="/documentation/assembly/?home=${lang}">${words[lang].guide}</a></div>
</article>
<article class="edition">
  <div class="edition-top"><span class="edition-id">V2</span><span>${tr("Print files available", "Archivos de impresión disponibles")}</span></div>
  <h3><a href="${route(lang, "v2")}">${tr("The integrated console", "La consola integrada")}</a></h3>
  <p>${tr("The printed chassis houses the camera, phone and electronics. The complete print project includes a reinforced rear shell, with a separate repair for the first revision.", "El chasis impreso reúne la cámara, el teléfono y la electrónica. El proyecto completo incluye la carcasa trasera reforzada y ofrece una reparación para la primera revisión.")}</p>
  <div class="row-links"><a href="${route(lang, "v2")}#print">${tr("3D print files", "Archivos de impresión 3D")}</a><a href="${route(lang, "v2")}#viewer">${tr("3D viewer", "Visor 3D")}</a><a href="${route(lang, "v2")}#budget">${tr("Parts & budget", "Piezas y presupuesto")}</a><a href="${route(lang, "v2")}#fasteners">${tr("Fastener guide", "Guía de tornillería")}</a><a href="${route(lang, "v2/v3")}">${words[lang].v3}</a></div>
</article></div></section></div>`;
}
function entitySection(lang) {
  const tr = (a, b) => t(lang, a, b);
  const steps = [
    [
      tr("Map the screen", "Calibrar la pantalla"),
      tr(
        "A 15-point pattern maps the camera image to the glass. In one five-target reference test, the iPhone registered every tap with a maximum error of about 0.59 mm.",
        "Un patrón de 15 puntos relaciona la imagen de la cámara con el vidrio. En una prueba de cinco blancos, el iPhone registró todos los toques y el error máximo fue de aproximadamente 0,59 mm.",
      ),
    ],
    [
      tr("Run a task", "Ejecutar una tarea"),
      tr(
        "The operator can queue or schedule a task. Entity reads the controls on screen and moves the CoreXY carriage and stylus to interact with them.",
        "El operador puede agregar una tarea a la cola o programarla. Entity lee los controles en pantalla y mueve el carro CoreXY y la punta para interactuar con ellos.",
      ),
    ],
    [
      tr("Check the outcome", "Comprobar el resultado"),
      tr(
        "Entity records the result and checks that the iPhone returns to the Home Screen. If the camera cannot confirm the return, the task reports it.",
        "Entity registra el resultado y comprueba que el iPhone vuelva a Inicio. Si la cámara no puede confirmar el regreso, el estado de la tarea lo indica.",
      ),
    ],
  ];
  return `<section id="entity" class="section" aria-labelledby="entity-title">
  <div class="section-head"><h2 id="entity-title">Entity by Sentient</h2><p>${tr("The software that operates Alfonsito, from calibration through the final check.", "El software que opera Alfonsito, desde la calibración hasta la verificación del resultado.")}</p></div>
  <div class="resources">
  ${steps.map(([title, description]) => `<div class="resource"><strong>${title}</strong><span>${description}</span></div>`).join("\n  ")}
  </div>
  <div class="entity-mac">
    <h3>${tr("Entity for Mac", "Entity para Mac")}</h3>
    <p>${tr("The Mac app is in testing and brings two modes into one interface. Alfonsito taps the glass with a stylus and Virtual Entity operates an iPhone through software. The operator can schedule tasks and follow each device’s queue and results.", "La app para Mac está en pruebas y reúne dos modos en una interfaz. Alfonsito toca el vidrio con la punta y Virtual Entity opera un iPhone por software. El operador puede programar tareas y seguir la cola y los resultados de cada equipo.")}</p>
    <a class="text-action" href="/documentation/entity/?home=${lang}#${tr("english", "espanol")}">${tr("Read the Alfonsito operator guide", "Leé la guía de operación de Alfonsito")}</a>
  </div>
</section>`;
}
function partsSection(lang, catalog) {
  const tr = (a, b) => t(lang, a, b);
  const groups = catalog.groups;
  const head = `<div class="section-head"><h2>${tr("Parts & workshop equipment", "Componentes y herramientas")}</h2><p>${tr("Quantities are those listed for purchase. A pack counts as one unit.", "Las cantidades corresponden a la lista de compras. Un paquete cuenta como una unidad.")}</p></div>`;
  const rows = groups
    .map((group) => {
      const items = catalog.items.filter((item) => item.group === group.id);
      return `<tbody data-part-group="${esc(group.id)}"><tr class="group-label"><th colspan="2" scope="rowgroup">${esc(group.name[lang])}</th></tr>${items.map((i) => `<tr data-part-row><td>${esc(i.name[lang])}${i.note ? `<small>${esc(i.note[lang])}</small>` : ""}</td><td>${esc(i.quantity)}</td></tr>`).join("")}</tbody>`;
    })
    .join("");
  return `<section id="parts" class="section parts-section"><div class="cost-band"><div><p class="kicker">${tr("V1 investment", "Inversión de la V1")}</p><p class="price">≈ US$${new Intl.NumberFormat(lang === "es" ? "es-CR" : "en-US", { useGrouping: true }).format(catalog.estimate.roundUSD)}</p></div><div><h2>${tr("Cost of the build", "Costo del proyecto")}</h2><p>${esc(catalog.estimate.note[lang])}</p></div></div>${head}
<form class="parts-controls" role="search" data-parts-controls hidden><label>${tr("Find a part", "Buscar una pieza")}<input type="search" data-part-search placeholder="${tr("Name or reference", "Nombre o referencia")}" autocomplete="off"></label><label>${tr("Group", "Grupo")}<select data-group-select><option value="">${tr("All groups", "Todos los grupos")}</option>${groups.map((g) => `<option value="${esc(g.id)}">${esc(g.name[lang])}</option>`).join("")}</select></label></form>
<div class="list-meta"><output data-part-count data-en="lines" data-es="referencias" aria-live="polite">${catalog.items.length} ${tr("lines", "referencias")}</output><a href="/downloads/v1-${lang}.csv" download>${tr("Download list (CSV)", "Descargar lista (CSV)")}</a></div>
<table class="parts-table"><thead><tr><th scope="col">${tr("Item", "Artículo")}</th><th scope="col">${tr("Qty.", "Cant.")}</th></tr></thead>${rows}</table><p class="empty" data-empty hidden>${tr("No parts match this search.", "Ninguna pieza coincide con la búsqueda.")} <button type="button" data-reset>${tr("Clear filters", "Borrar filtros")}</button></p></section>`;
}
export function v1Page(lang, catalog, hardware) {
  const tr = (a, b) => t(lang, a, b);
  return `<div class="wrap">${navCrumb(lang, v1Label)}<section class="hero version-hero"><div class="hero-copy"><p class="kicker">V1 <span>/</span> ${tr("Working prototype", "Prototipo en funcionamiento")}</p><h1>${v1Name}</h1><p class="lead">${tr("Printed mounts and aluminum profiles hold a CoreXY carriage over an iPhone 14. A solenoid lowers the mesh tip for each tap.", "Piezas impresas y perfiles de aluminio sostienen el carro CoreXY sobre un iPhone 14. Un solenoide baja la punta de malla en cada toque.")}</p><div class="actions">${link("#entity", tr("How Entity works", "Cómo funciona Entity"))}${link("#parts", tr("See the parts list", "Ver lista de piezas"), true)}${link("/documentation/assembly/?home=" + lang, words[lang].guide, true)}</div></div>${modelStage(lang, "v1")}</section>
${entitySection(lang)}
<section class="section resource-block" aria-labelledby="bench"><div class="section-head"><h2 id="bench">${tr("At the workbench", "En la mesa de montaje")}</h2><p>${tr("Start with the illustrated sequence. The two revisions replace the original cradle and tip coupler.", "Empezá con la secuencia ilustrada. Las dos revisiones sustituyen la cuna y el acoplador de punta originales.")}</p></div><div class="resources">
${resource("/documentation/assembly/", tr("Illustrated assembly guide", "Guía ilustrada de montaje"), tr("30 operations in Spanish, with hardware and diagrams for each step.", "30 operaciones con la tornillería y las ilustraciones de cada paso."))}
${resource("/downloads/" + hardware.filename, tr("Original print files", "Piezas originales para imprimir"), tr("STL and STEP for 16 designs, 22 installed pieces and three fit coupons.", "STL y STEP de 16 diseños, 22 piezas instaladas y tres cupones de prueba."))}
${resource(route(lang, "documentation") + "#revisions", tr("Cradle and coupler revisions", "Correcciones de cuna y punta"), tr("Replacement geometry for the solenoid cradle and the mesh tip.", "Geometría de reemplazo para la cuna del solenoide y la punta de malla."))}</div></section>
${partsSection(lang, catalog)}</div>`;
}
export function resource(href, title, desc) {
  return `<a class="resource" href="${esc(href)}"><strong>${esc(title)}</strong><span>${esc(desc)}</span></a>`;
}
function v2Budget(lang, { estimate, groups }) {
  const tr = (en, es) => t(lang, en, es);
  const number = (value, decimals = 0) =>
    new Intl.NumberFormat(lang === "es" ? "es-ES" : "en-US", {
      useGrouping: "always",
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }).format(value);
  const usd = (amount) => "US$" + number(amount, 2);
  const crc = (amount) => "₡" + number(amount);
  const freightCRC = estimate.shippingWeightLb * estimate.shippingCRCPerLb;
  const totalCRC = estimate.purchasesUSD * estimate.crcPerUSD + freightCRC;
  const shoppingRows = groups.map((group) =>
    `<tbody><tr class="group-label"><th colspan="2" scope="rowgroup">${esc(group[lang])}</th></tr>
    ${group.items.map((item) => `<tr><td>${esc(item[lang])}${item.note ? `<small>${esc(item.note[lang])}</small>` : ""}</td><td>${item.quantity}</td></tr>`).join("")}</tbody>`
  ).join("");
  return `<section id="budget" class="section" aria-labelledby="budget-title">
    <div class="section-head"><h2 id="budget-title">${tr("V2 build budget", "Presupuesto de la V2")}</h2>
    <p>${tr("This is a second machine with its own iPhone 14, C922, motors and electronics. Alfonsito (V1) stays assembled.", "La V2 lleva su propio iPhone 14, su C922, sus motores y su electrónica. Alfonsito (V1) sigue armado.")}</p></div>
    <div class="cost-band v2-budget-band"><div><p class="kicker">${tr("Estimated total in Costa Rica", "Total estimado en Costa Rica")}</p>
    <p class="price">${usd(totalCRC / estimate.crcPerUSD)}</p><p class="budget-local">${crc(totalCRC)}</p></div>
    <dl class="budget-lines">
      <div><dt>${tr("Parts, including the iPhone", "Compras, incluido el iPhone")}</dt><dd>${usd(estimate.purchasesUSD)}</dd></div>
      <div><dt>${tr("Estimated packed weight", "Peso estimado con empaque")}</dt><dd>${estimate.packedWeightLb.join("–")} lb</dd></div>
      <div><dt>${tr("Shipping", "Envío")} · ${estimate.shippingWeightLb} lb × ${crc(estimate.shippingCRCPerLb)}/lb</dt><dd>${crc(freightCRC)} · ${usd(freightCRC / estimate.crcPerUSD)}</dd></div>
      <div><dt>${tr("Budget exchange rate", "Tipo de cambio usado")}</dt><dd>${crc(estimate.crcPerUSD)} / US$1</dd></div>
    </dl><p class="budget-terms">${tr("The shipping estimate assumes the rate covers import and delivery. Any tax or shipping charged separately by a retailer would add to the total.", "El cálculo supone que el flete cubre la importación y la entrega. Cualquier impuesto o envío que una tienda cobre aparte se sumaría al total.")}</p></div>
    <div class="budget-list-head"><h3 id="shopping-title">${tr("What to buy", "Qué comprar")}</h3>
    <div class="row-links"><a class="text-action" href="${route(lang, "v2/planner")}">${tr("Adjust the estimate", "Ajustar el estimado")}</a><a class="text-action" href="/downloads/v2-${lang}.csv" download>${tr("Download list (CSV)", "Descargar lista (CSV)")}</a></div></div>
    <table class="parts-table" aria-labelledby="shopping-title"><thead><tr><th scope="col">${tr("Item", "Artículo")}</th><th scope="col">${tr("Qty.", "Cant.")}</th></tr></thead>${shoppingRows}</table>
    <p class="spec-note"><strong>${tr("Already on hand.", "Ya disponibles.")}</strong> ${tr("The 3D printer, AMS and tools are shared with V1. The enclosure and camera frame use PETG already in stock. Spare touch tips, foam and wiring are also on hand.", "La impresora 3D, el AMS y las herramientas sirven para ambas versiones. La carcasa y el marco de la cámara se imprimen con el PETG disponible. También hay puntas táctiles de repuesto, espuma y cables.")}</p>
    <p class="spec-note" id="power"><strong>${tr("One external power lead.", "Un solo cable de alimentación.")}</strong> ${tr(`The ${usd(estimate.powerBundleUSD)} allowance for the MEAN WELL, Kycon inlet and two converters is already included. The MKS uses the 12 V input directly. The Geekworm powers the Pi and the DFRobot charges the iPhone. The panel opening, cable clearance and temperature under simultaneous load still need a physical check.`, `Los ${usd(estimate.powerBundleUSD)} de la MEAN WELL, la toma Kycon y los dos convertidores ya están incluidos. La MKS recibe 12 V directamente. El Geekworm alimenta la Pi y el DFRobot carga el iPhone. Quedan por probar el hueco del panel, el espacio para las fichas y la temperatura con las tres ramas funcionando a la vez.`)} <a href="https://www.meanwell.com/Upload/PDF/GST160A/GST160A-SPEC.PDF">${tr("Power supply datasheet", "Ficha de la fuente")}</a> · <a href="https://www.kycon.com/Pub_Eng_Draw/KPJX-PM-4S.pdf">Kycon</a> · <a href="https://github.com/makerbase-mks/MKS-DLC32#hardware">MKS</a> · <a href="https://wiki.geekworm.com/Pi5-5V5APD">Geekworm</a> · <a href="https://www.dfrobot.com/product-2166.html">DFRobot</a></p>
  </section>`;
}
export function v2Page(lang, catalog) {
  const tr = (a, b) => t(lang, a, b);
  return `<div class="wrap">${navCrumb(lang, tr("V2 · Console", "V2 · Consola"))}<section class="v2-intro"><div><p class="kicker">V2 <span>/</span> ${tr("Design in development", "Diseño en desarrollo")}</p><h1>${tr("The integrated", "La consola")} <em>${tr("console.", "integrada.")}</em></h1><p class="lead">${tr("The printed chassis replaces the aluminum frame. The electronics sit underneath the phone, with the display and power switch at the front.", "El chasis impreso reemplaza los perfiles de aluminio. La electrónica queda debajo del teléfono, con la pantalla y el interruptor al frente.")}</p><div class="row-links"><a href="#print">${tr("3D print files", "Archivos de impresión 3D")}</a><a href="#budget">${tr("Parts & budget", "Piezas y presupuesto")}</a><a href="#viewer">${tr("3D viewer", "Visor 3D")}</a><a href="#v3-module-heading">${words[lang].v3}</a></div></div><dl class="dimension"><dt>${tr("Exterior at nominal camera height", "Exterior a la altura nominal de cámara")}</dt><dd>196 × 302 × 231 <small>mm</small></dd><dt>${tr("Width × depth × height", "Ancho × fondo × alto")}</dt></dl></section>
<section id="viewer" class="viewer-section" aria-labelledby="viewer-title"><div class="viewer-title"><div><h2 id="viewer-title">${tr("Explore the model", "Explorá el modelo")}</h2><p>${tr("Rotate the assembly, move the carriage and inspect the two screw families. Viewer controls are in Spanish.", "Girá el conjunto, mové el carro y revisá las dos familias de tornillos.")}</p></div><a class="text-action" href="${viewer}?home=${lang}">${tr("Open full viewer", "Abrir visor completo")}</a></div>
<div class="viewer-box" data-viewer-box data-src="${viewer}?embed=1" data-title="${tr("Interactive FT412 V2 CAD viewer", "Visor CAD interactivo FT412 V2")}"><div class="viewer-poster">${image("v2", models[lang].v2.alt, true)}<a class="button load-model" href="${viewer}?home=${lang}" data-load>${tr("Load interactive 3D", "Cargar modelo 3D")}</a></div></div></section>
<div class="spec-strip"><div><b>100 mm</b><span>${tr("Glass to lens at nominal setting", "Del vidrio al lente a la altura nominal")}</span></div><div><b>${tr("106.1 × 206.1", "106,1 × 206,1")} mm</b><span>${tr("Usable XY travel with 2 mm at each end", "Recorrido XY con 2 mm de reserva en cada extremo")}</span></div><div><b>${tr("1.4", "1,4")} mm</b><span>${tr("Minimum modeled belt-to-screw clearance", "Separación mínima en CAD entre correa y tornillo")}</span></div></div>
${v3ModuleSection(lang)}
${v2Budget(lang, catalog)}
<section id="fasteners" class="section"><div class="section-head"><h2>${tr("One hex key for the M3 screws", "Una llave para los tornillos M3")}</h2><p>${tr("Both M3 × 8 screws take a 2 mm hex key. The head shape follows the surface the screw bears against.", "Los dos M3 × 8 se aprietan con una llave Allen de 2 mm. La forma de la cabeza depende de la superficie donde apoya.")}</p></div><div class="fastener-layout"><figure><a href="/assets/v2/visor/herrajes.webp"><img loading="lazy" src="/assets/v2/visor/herrajes.webp" width="1575" height="762" alt="${tr("Section drawing of the countersunk plastic joint and the button-head screw recessed in the steel rail.", "Secciones del avellanado en el plástico y del tornillo de botón dentro del riel de acero.")}"></a></figure><dl class="fasteners"><div><dt>16</dt><dd><strong>${tr("Countersunk M3 × 8", "M3 × 8 avellanados")}</strong><span>#7213 · ${tr("Printed joints and the front of motor B", "Uniones impresas y los dos puntos delanteros del motor B")}</span></dd></div><div><dt>58</dt><dd><strong>${tr("Button-head M3 × 8", "M3 × 8 de botón")}</strong><span>#7219 · ${tr("Rails, carriages, motors and mounts", "Rieles, patines, motores y soportes")}</span></dd></div><div><dt>54</dt><dd><strong>${tr("Square M3 nuts", "Tuercas cuadradas M3")}</strong><span>${tr("Slide sideways into printed pockets", "Entran por el costado de la pieza impresa")}</span></dd></div></dl></div><p class="spec-note">${tr("The display keeps four M2.5 screws. The idler shafts, camera and switch retain their own fittings.", "La pantalla conserva cuatro tornillos M2,5. Los ejes de las poleas, la cámara y el interruptor conservan sus fijaciones propias.")}</p></section>
<section id="print" class="section closing">
  <div>
    <h2>${tr("Print the complete V2", "Imprimir la V2 completa")}</h2>
    <p>${tr("The Bambu Studio project groups all 17 parts on nine plates for the X2D with a 0.4 mm nozzle. The R02 rear shell on plate 3 supports each motor bed along both sides. If you already printed the phone bed and front shell, continue at plate 3.", "El proyecto de Bambu Studio reúne las 17 piezas en nueve placas para la X2D con boquilla de 0,4 mm. La carcasa trasera R02 de la placa 3 sostiene cada base de motor por ambos lados. Si ya imprimiste la cama del teléfono y el frente, seguí en la placa 3.")}</p>
    <p>${tr("All nine plates were sliced in Bambu Studio. The estimate is 1.07 kg of PETG and 55 h 45 min. The CAD check found no interference between the toolhead and fixed parts at 63 sampled positions. Printed fit, belt tension and cable clearance still need to be checked on an assembled V2.", "Se laminaron las nueve placas en Bambu Studio, con un estimado de 1,07 kg de PETG y 55 h 45 min. En CAD se revisaron 63 posiciones del cabezal frente a las piezas fijas sin detectar interferencias. El encaje de las piezas, la tensión de las correas y el paso de los cables quedan por comprobar en una V2 armada.")}</p>
    <p><a href="#plate-3-repair">${tr("Repair the original rear shell", "Reparar la carcasa trasera original")}</a></p>
  </div>
  <div class="actions">${link("/downloads/ft412-v2-completa.3mf", tr("Download Bambu project", "Descargar proyecto Bambu"), false, true)}${link("https://github.com/ealfaro29/livinginacat-world/tree/main/hardware/ft412-v2/Fabricacion/02-Proyecto-completo-R01", tr("View all nine plates", "Ver las nueve placas"), true)}${link(mechanical, tr("Reference STEP (ZIP)", "STEP de referencia (ZIP)"), true, true)}${link("/downloads/ft412-v2-tanda-01.zip", tr("First batch (ZIP)", "Primera tanda (ZIP)"), true, true)}${link(viewer + "?vista=herrajes", tr("See each joint", "Ver cada unión"), true)}</div>
</section>
<section id="plate-3-repair" class="section closing"><div><h2>${tr("Already printed plate 3?", "¿Ya imprimiste la placa 3?")}</h2><p>${tr("If the two motor plates came away with the supports, keep the shell and one original plate. Print the carrier and the new right-hand plate together. The left motor sits lower. The two countersinks on the right plate face the front of the machine.", "Si las dos plaquitas de los motores se soltaron al quitar los soportes, aprovechá la carcasa y una plaquita original. Imprimí juntas las dos piezas de reparación. La original queda a la izquierda, más baja. En la nueva, a la derecha, los dos huecos avellanados miran al frente.")}</p><p>${tr("Bambu Studio estimates 59 g of PETG and 3 h 38 min. The carrier fits over the two original rear idler posts.", "El laminador estima 59 g de PETG y 3 h 38 min. El soporte encaja sobre los dos postes originales de las poleas traseras.")}</p></div><div class="actions">${link("/downloads/ft412-v2-rescate-placa-3.3mf", tr("Download repair plate", "Descargar placa de reparación"), false, true)}${link("/downloads/ft412-v2-montaje-rescate.png", tr("See how it fits", "Ver cómo se monta"), true)}${link("https://github.com/ealfaro29/livinginacat-world/blob/main/hardware/ft412-v2/Fabricacion/02-Proyecto-completo-R01/Rescate.md", tr("Assembly and fasteners", "Montaje y tornillos"), true)}</div></section></div>`;
}
