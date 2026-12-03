import { cleanReview, mediaReview, preparedShortcuts, searchShortcuts } from "./phone-actions.mjs";
import { mediaLimit } from "./media.mjs";

const copy = {
  es: {
    title: "Acceso a Alfonsito", user: "Usuario", password: "Contraseña", enter: "Entrar",
    wrong: "Revisá el usuario y la contraseña.", rate: "Esperá un minuto antes de volver a intentar.",
    retry: "Volvé a ingresar con este formulario.",
    unavailable: "El acceso no está disponible en este momento.", logout: "Cerrar sesión", switch: "English",
    status: "Conectando…", offline: "Sin conexión", hardware: "Conexiones", arm: "Brazo MKS", camera: "Cámara",
    phone: "iPhone", connect: "Conectar", cameraOptions: "Opciones de cámara", setup: "Calibrar", panel: "Tarea y cola",
    pulse: "Abrir Pulso", next: "El panel volverá a comprobar la conexión automáticamente.",
    phoneHelp: "Abrí el enlace del iPhone en Safari y dejá la página visible en Alfonsito. Podés usar Wi-Fi o datos móviles.",
    groupConnect: "Conectar equipo", pair: "Vincular iPhone", pairHelp: "Escaneá el QR con el iPhone de la máquina y agregá Alfonsito a Inicio. Abrí el ícono y escribí acá el código que aparece.", code: "Código del iPhone",
    phoneLink: "Enlace para el iPhone", shortcuts: "Atajos del iPhone", retryPhone: "Volver a conectar", offlinePhone: "Alfonsito está sin conexión. Encendé la Raspberry y volvé a conectar.",
  },
  en: {
    title: "Sign in to Alfonsito", user: "Username", password: "Password", enter: "Sign in",
    wrong: "Check your username and password.", rate: "Wait a minute before trying again.",
    retry: "Please sign in again using this form.",
    unavailable: "Sign-in is currently unavailable.", logout: "Sign out", switch: "Español",
    status: "Connecting…", offline: "Offline", hardware: "Connections", arm: "MKS arm", camera: "Camera",
    phone: "iPhone", connect: "Connect", cameraOptions: "Camera settings", setup: "Calibrate", panel: "Task and queue",
    pulse: "Open Pulse", next: "The dashboard will check the connection again automatically.",
    phoneHelp: "Open the iPhone link in Safari and leave the page visible on Alfonsito. Wi-Fi and mobile data both work.",
    groupConnect: "Connect equipment", pair: "Pair iPhone", pairHelp: "Scan the QR with the mounted iPhone and add Alfonsito to its Home Screen. Open the icon and enter the code it shows.", code: "iPhone code",
    phoneLink: "iPhone link", shortcuts: "iPhone shortcuts", retryPhone: "Reconnect", offlinePhone: "Alfonsito is offline. Power on the Raspberry Pi, then reconnect.",
  },
};
export const phoneHead = `<link rel="manifest" href="/ui/iphone.webmanifest"><link rel="apple-touch-icon" sizes="180x180" href="/ui/alfonsito-180.png">
  <meta name="apple-mobile-web-app-title" content="Alfonsito"><meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="mobile-web-app-capable" content="yes"><meta name="theme-color" content="#10130f">`;
export const bridgeActionLinks = `<span class="bridge-actions-entry">
  <a class="bridge-link" lang="es" href="/iphone/acciones?lang=es">Acciones</a>
  <a class="bridge-link" lang="en" href="/iphone/acciones?lang=en">Actions</a></span>
  <script defer src="/ui/iphone-username.js"></script>`;
const phonePages = new Set(["/iphone", "/bridge", "/iphone/limpiar", "/iphone/fotos", "/iphone/acciones", "/atajos", "/jugar"]);

function phoneNavigation(lang, installing) {
  const es = lang === "es";
  return `<aside class="phone-return">
    ${installing ? `<p id="install-return" role="status">${es ? "Tras usar Archivos o Atajos, volvé al ícono Alfonsito en Inicio." : "After using Files or Shortcuts, return to the Alfonsito icon on the Home Screen."}</p>` : ""}
    <nav aria-label="${es ? "Navegación de Alfonsito" : "Alfonsito navigation"}">
      <a href="/iphone/acciones?lang=${lang}">${es ? "Volver a Acciones" : "Back to Actions"}</a>
      <a href="/iphone?lang=${lang}">${es ? "Inicio de Alfonsito" : "Alfonsito home"}</a>
    </nav></aside>`;
}

function shell(lang, content, signedIn, next = "/", script = signedIn ? "/ui/portal.js" : "", pairNext = "", taskId = "") {
  const t = copy[lang];
  const other = lang === "es" ? "en" : "es";
  const phone = phonePages.has(next) && (signedIn || script === "/ui/iphone-pair.js");
  const navigation = phone && signedIn;
  const home = phone ? "/iphone" : "/";
  const languageLink = phone ? next + "?lang=" + other + (pairNext ? "&amp;next=" + encodeURIComponent(pairNext) : "") + (taskId ? "&amp;task=" + taskId : "") : "/?lang=" + other + "&amp;next=" + encodeURIComponent(next);
  return `<!doctype html><html lang="${lang}"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="color-scheme" content="dark">
    ${phone ? phoneHead : ""}
    <title>Alfonsito · Entity by Sentient</title><link rel="icon" href="/ui/sentient.svg">
    <link rel="stylesheet" href="/ui/portal.css${navigation ? "?v=phone-navigation" : ""}">${script ? `<script type="module" src="${script}"></script>` : ""}
    </head><body${navigation ? ' class="has-phone-return"' : ""}><header><a class="brand" href="${home}?lang=${lang}" aria-label="${phone ? (lang === "es" ? "Inicio de Alfonsito" : "Alfonsito home") : (lang === "es" ? "Inicio de Entity" : "Entity dashboard")}"><img src="/ui/sentient.svg" alt=""><strong>Entity</strong><span>by Sentient</span></a>
    <nav><a hreflang="${other}" href="${languageLink}">${t.switch}</a>
    ${signedIn ? `<form method="post" action="/auth/logout?lang=${lang}"><button class="text" type="submit">${t.logout}</button></form>` : ""}</nav></header>
    ${content}${navigation ? phoneNavigation(lang, next === "/atajos") : ""}</body></html>`;
}
function trainingNotice(lang, visible = false) {
  const es = lang === "es";
  return `<section id="training-notice" class="training-notice" aria-labelledby="training-title"${visible ? "" : " hidden"}>
    <img src="/ui/alfonsito-training.webp" width="1600" height="1200" loading="lazy" alt="">
    <div role="status"><h2 id="training-title">${es ? "Alfonsito está entrenando" : "Alfonsito is training"}</h2>
      <p>${es ? "Por ahora, no se puede usar." : "It’s temporarily unavailable."}</p></div></section>`;
}

export function loginPage(lang, next = "/", message = "", training = false) {
  const t = copy[lang];
  return shell(lang, `<main class="login"><a class="back-link" href="https://livinginacat.world/${lang === "es" ? "es/" : ""}">← ${lang === "es" ? "Volver al proyecto" : "Back to project"}</a><img class="login-mark" src="/ui/sentient.svg" alt="">
    <h1>${t.title}</h1>${training ? trainingNotice(lang, true) : ""}<form method="post" action="/auth/login?lang=${lang}&amp;next=${encodeURIComponent(next)}">
    <label>${t.user}<input name="username" autocomplete="username" autocapitalize="none" spellcheck="false" required maxlength="64"></label>
    <label>${t.password}<input name="password" type="password" autocomplete="current-password" required maxlength="256"></label>
    ${message ? `<p class="notice" role="alert">${t[message]}</p>` : ""}
    <button class="primary" type="submit">${t.enter}<span aria-hidden="true">→</span></button></form>
    ${phonePages.has(next) ? `<a class="back-link" href="/iphone?lang=${lang}&amp;next=${encodeURIComponent(next)}">${lang === "es" ? "Vincular este iPhone" : "Pair this iPhone"}</a>` : ""}</main>`, false, next);
}
function captureFeed(lang, offline) {
  const es = lang === "es";
  return `<section class="capture-feed" id="capture-feed" data-limit="0" aria-labelledby="captures-title">
    <div class="captures-heading"><h1 id="captures-title">${es ? "Capturas de Alfonsito" : "Alfonsito’s snapshots"}</h1>
      <a class="settings-jump" href="#operator-settings">${es ? "Ir a ajustes" : "Go to settings"} ↓</a></div>
    ${trainingNotice(lang, offline)}
    <label class="capture-order" for="capture-order">${es ? "Orden" : "Order"}
      <select id="capture-order"><option value="newest" selected>${es ? "Más recientes primero" : "Newest first"}</option>
      <option value="oldest">${es ? "Más antiguas primero" : "Oldest first"}</option></select></label>
    <p id="captures-status" role="status">${es ? "Cargando capturas…" : "Loading snapshots…"}</p>
    <ol class="captures-list" id="captures-list"></ol>
    <button type="button" class="small" id="captures-older" hidden>${es ? "Cargar capturas anteriores" : "Load older snapshots"}</button>
    <script type="module" src="/ui/capture-feed.js"></script></section>`;
}

function cameraSettings(lang, cameraPage) {
  const es = lang === "es";
  return `<details id="camera-settings" data-camera-settings ${cameraPage ? "open" : ""}><summary>${copy[lang].cameraOptions}</summary>
    <div class="camera-preferences"><h3 id="image-title">${es ? "Ajustes de imagen" : "Image settings"}</h3>
      <p class="camera-meta" id="device-meta"></p><p id="setting-help" class="camera-help"></p>
      <fieldset id="controls" data-camera-controls disabled aria-labelledby="image-title"></fieldset>
      <p id="control-status" class="control-status" role="status"></p>
      <button type="button" class="small" id="cam-connect" hidden>${es ? "Conectar cámara" : "Connect camera"}</button>
      <section id="optics" class="optics" hidden><h3>${es ? "Enfoque y exposición" : "Focus and exposure"}</h3>
        <p class="camera-help">${es ? "Entity ajusta estos valores durante la calibración." : "Entity adjusts these values during calibration."}</p>
        <dl id="optics-values"></dl></section>
      ${cameraPage ? `<div class="calibration-photo"><button type="button" class="small" id="calibration-capture" data-capture-framing>${es ? "Tomar foto de encuadre" : "Take framing photo"}</button>
        <p class="control-status" id="calibration-status" role="status"></p>
        <div class="camera-picture" id="picture"><img id="calibration-photo" alt="${es ? "Foto de encuadre de la cámara de Alfonsito" : "Framing photo from Alfonsito’s camera"}" hidden></div>
        <label class="grid-switch" id="grid-label" hidden><input type="checkbox" id="grid">${es ? "Cuadrícula" : "Grid"}</label></div>`
        : `<a class="settings-link" href="/camara?lang=${lang}#camera-settings">${es ? "Foto de encuadre" : "Framing photo"} →</a>`}
    </div></details><script type="module" src="/ui/camera.js"></script>`;
}

function taskReadiness(lang, offline = false) {
  const es = lang === "es";
  const message = offline ? (es ? "No se pudo consultar el estado de Alfonsito." : "Could not reach Alfonsito to check readiness.")
    : (es ? "Comprobando si el equipo está listo…" : "Checking equipment readiness…");
  return `<div class="task-readiness" id="task-readiness" data-reason="${offline ? "offline" : "checking"}">
    <p id="task-connection" role="status">${message}</p>
    <a id="readiness-setup" href="/setup-hardware?lang=${lang}" hidden></a></div>`;
}

function currentTaskControls(lang, heading = "h3") {
  const es = lang === "es";
  return `<section id="current-task-controls" class="current-task-controls" aria-labelledby="task-control-heading">
    <${heading} id="task-control-heading">${es ? "Tarea actual" : "Current task"}</${heading}>
    <p id="task-control-title" hidden></p><p id="task-control-state" role="status">${es ? "Consultando estado…" : "Checking status…"}</p>
    <p id="task-control-action" hidden></p>
    <div class="task-control-buttons"><button id="task-pause" class="small" type="button" disabled>${es ? "Pausar tarea" : "Pause task"}</button>
      <button id="task-stop" class="small stop-task" type="button" disabled>${es ? "Detener tarea" : "Stop task"}</button></div>
    <p id="task-control-feedback" role="status"></p></section>`;
}

function operatorPage(lang, offline, cameraPage) {
  const t = copy[lang];
  const es = lang === "es";
  const q = "?lang=" + lang;
  const row = (id, title, button = "") => `<div class="device"><b>${title}</b><span id="${id}-state">—</span>${button ? `<button id="${id}-btn" class="small" disabled>${button}</button>` : ""}</div>`;
  return shell(lang, `<main class="operator-workspace">${captureFeed(lang, offline)}
    <aside id="operator-settings" class="operator-settings" tabindex="-1" aria-labelledby="settings-title">
      <div class="settings-heading"><h2 id="settings-title">${es ? "Ajustes" : "Settings"}</h2><span id="connection" class="pill" role="status">${offline ? t.offline : t.status}</span></div>
      <p id="offline-note" ${offline ? "" : "hidden"}>${t.next}</p>
      ${taskReadiness(lang, offline)}
      ${currentTaskControls(lang)}
      <div class="operator-tools"><a class="tool" href="/tareas${q}">${t.panel}</a>
        <a class="tool" href="/medios${q}">${es ? "Enviar a Fotos" : "Send to Photos"}</a>
        <a class="tool device-link" href="/setup-hardware${q}&amp;calibrate=1">${t.setup}</a>
        <a class="tool device-link" href="/control${q}">${t.pulse}</a></div>
      <section class="devices" aria-labelledby="hardware-title"><h3 id="hardware-title">${t.hardware}</h3>
        ${row("arm", t.arm, t.connect)}${row("camera", t.camera, t.connect)}${row("phone", t.phone)}
        <button type="button" class="primary" id="connect-all" disabled>${t.groupConnect}</button>
        <p><a href="/referencia${q}">${es ? "Referencia de arranque" : "Startup reference"}</a></p>
        <p id="feedback" class="notice" role="status" hidden></p><p id="phone-help" hidden>${t.phoneHelp}</p></section>
      ${cameraSettings(lang, cameraPage)}
      <details class="pair-box"><summary>${t.pair}</summary><div class="pair-layout"><img width="148" height="148" src="/ui/iphone-qr.png" loading="lazy" alt="QR · Alfonsito"><form id="pair-form"><label>${t.pairHelp}
        <input id="pair-code" type="text" inputmode="numeric" autocomplete="off" aria-label="${t.code}" maxlength="12" placeholder="0000 0000" required></label>
        <button class="small" type="submit">${t.pair}</button><span id="pair-result" role="status"></span></form></div></details>
      <p class="phone-links"><a href="/iphone${q}" target="_blank" rel="noopener">${t.phoneLink}</a><a href="/atajos${q}">${t.shortcuts}</a></p>
      <a class="back-link" href="https://livinginacat.world/${es ? "es/" : ""}">← ${es ? "Volver al proyecto" : "Back to project"}</a>
    </aside></main>`, true, cameraPage ? "/camara" : "/", "/ui/portal.js");
}
export function homePage(lang, offline = false) {
  return operatorPage(lang, offline, false);
}

export function referencePage(lang) {
  const es = lang === "es";
  return shell(lang, `<main class="home"><a class="back-link" href="/?lang=${lang}">← ${es ? "Volver al inicio" : "Back to dashboard"}</a>
    <h1>${es ? "Referencia de arranque" : "Startup reference"}</h1>
    <p id="reference-state" role="status">${es ? "Consultando la máquina…" : "Checking the machine…"}</p>
    <p id="reference-error" class="notice" role="alert" hidden></p>
    <section id="reference-manual" hidden>
      <h2>${es ? "Colocación manual" : "Manual placement"}</h2>
      <p>${es ? "Mirando la máquina desde el frente y con la punta levantada, llevá el carro suavemente al tope del fondo a la izquierda. Soltalo antes de confirmar." : "Face the front of the machine. With the stylus raised, gently move the carriage to the rear-left mechanical stop. Release it before confirming."}</p>
      <button class="primary" id="reference-confirm" type="button" disabled>${es ? "Carro en el tope · verificar" : "Carriage at stop · verify"}</button>
    </section>
    <p id="reference-measure" hidden></p><a id="reference-setup" href="/setup-hardware?lang=${lang}" hidden>${es ? "Abrir configuración" : "Open setup"}</a>
  </main>`, true, "/referencia", "/ui/reference.js");
}

export function tasksPage(lang) {
  const es = lang === "es";
  return shell(lang, `<main class="tasks-page"><a class="back-link" href="/?lang=${lang}">← ${es ? "Volver al inicio" : "Back to dashboard"}</a>
    <h1>${es ? "Tareas y cola" : "Tasks and queue"}</h1>
    ${trainingNotice(lang)}
    ${taskReadiness(lang)}
    ${currentTaskControls(lang, "h2")}
    <form id="composer"><label for="instructions">${es ? "¿Qué querés que haga Alfonsito?" : "What should Alfonsito do?"}</label>
      <textarea id="instructions" maxlength="2000" rows="3" required placeholder="${es ? "Abrí la calculadora y multiplicá 89 por 90." : "Open Calculator and multiply 89 by 90."}"></textarea>
      <label for="publication-media">${es ? "Imagen para publicar en Instagram (opcional)" : "Instagram post image (optional)"}</label>
      <select id="publication-media"><option value="">${es ? "Sin imagen adjunta" : "No image attached"}</option></select>
      <small><a href="/medios?lang=${lang}">${es ? "Subir una imagen a Entity Media" : "Upload an image to Entity Media"}</a></small>
      <div class="queue-timing"><label>${es ? "Cuándo" : "When"}<select id="timing"><option value="now">${es ? "Cuando le toque" : "Next available turn"}</option><option value="later">${es ? "Programar para después" : "Schedule for later"}</option></select></label>
      <label id="schedule-field" hidden>${es ? "Fecha y hora" : "Date and time"}<input id="scheduled" type="datetime-local"><small id="zone"></small></label></div>
      <button id="submit-task" class="primary" type="submit" disabled>${es ? "Agregar a la cola" : "Add to queue"}</button>
      <span id="task-feedback" role="status"></span></form>
    <section class="queue-section"><h2>${es ? "Pendientes" : "Waiting"}</h2><ol id="waiting-tasks"></ol><p id="empty-queue">${es ? "La cola está vacía." : "The queue is empty."}</p></section>
    <section class="queue-section" id="last-section" hidden><h2>${es ? "Último resultado" : "Last result"}</h2><div id="last-task"></div></section>
    <a class="back-link" href="/entity/?lang=${lang}">${es ? "Ver pantalla MKS" : "View MKS display"} →</a>
    </main>`, true, "/tareas", "/ui/tasks.js");
}

export function cameraPage(lang) {
  return operatorPage(lang, false, true);
}

export function mediaPage(lang) {
  const es = lang === "es";
  return shell(lang, `<main class="tasks-page media-page">
    <a class="back-link" href="/?lang=${lang}">← ${es ? "Volver al inicio" : "Back to dashboard"}</a>
    <h1>${es ? "Enviar a Fotos" : "Send to Photos"}</h1>
    <form id="media-upload" data-limit="${mediaLimit}">
      <label for="media-file">${es ? "Imagen o video" : "Image or video"}</label>
      <input id="media-file" type="file" accept=".jpg,.jpeg,.png,.mp4,.mov" aria-describedby="media-formats" required>
      <p id="media-formats" class="queue-meta">JPEG, PNG, MP4, MOV · ${mediaLimit / 1_000_000} MB</p>
      <button class="primary" type="submit">${es ? "Enviar a Alfonsito" : "Send to Alfonsito"}</button>
      <p id="media-feedback" role="status"></p>
    </form>
    <section class="queue-section" aria-labelledby="media-title">
      <h2 id="media-title">${es ? "Envíos recientes" : "Recent transfers"}</h2>
      <p id="media-state" class="queue-meta" role="status"></p><ol id="media-list"></ol>
    </section>
    <a class="back-link" href="/atajos?lang=${lang}#entity-media">${es ? "Configurar el atajo del iPhone" : "Set up the iPhone shortcut"} →</a>
  </main>`, true, "/medios", "/ui/media.js");
}

function escapeHtml(value) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

export function phoneMediaPage(lang, item, unavailable = false, taskId = "") {
  const es = lang === "es";
  const refresh = "/iphone/fotos?lang=" + lang + (taskId ? "&amp;task=" + taskId : "");
  let content;
  if (unavailable) {
    content = `<p role="status">${es ? "La bandeja de medios no está disponible." : "The media inbox is unavailable."}</p>`;
  } else if (!item) {
    content = `<p role="status">${es ? "No hay archivos pendientes." : "No files are waiting."}</p>`;
  } else {
    const label = es ? "Guardar en Fotos" : "Save to Photos";
    let save = `<p role="status">${es ? "Importación iniciada." : "Import started."}</p>`;
    if (item.shortcut) {
      save = taskId
        ? `<form method="post" action="${refresh}&amp;media=${encodeURIComponent(item.id)}"><button class="primary" type="submit">${label}</button></form>`
        : `<a class="primary" href="${escapeHtml(item.shortcut)}">${label}</a>`;
    }
    content = `<p class="queue-title">${escapeHtml(item.name)}</p>` + save;
  }
  return shell(lang, `<main class="home">
    <a class="back-link" href="/iphone?lang=${lang}">← ${es ? "Volver a Alfonsito" : "Return to Alfonsito"}</a>
    <h1>${es ? "Fotos de Alfonsito" : "Alfonsito Photos"}</h1>
    ${content}
    <p class="phone-links"><a href="${refresh}">${es ? "Actualizar" : "Refresh"}</a>
      <a href="/atajos?lang=${lang}#entity-media">${es ? "Configurar el atajo" : "Set up the shortcut"}</a></p>
  </main>`, true, "/iphone/fotos", "", "", taskId);
}

function iCloudDeletionNote(lang) {
  return lang === "es" ? "Si Fotos en iCloud está activado, la eliminación también se sincroniza con los otros dispositivos de esa cuenta."
    : "If iCloud Photos is on, deletion also syncs to the other devices on that account.";
}

export function cleanPhotosPage(lang, taskId = "") {
  const es = lang === "es";
  const label = es ? "Abrir atajo de limpieza" : "Open cleanup shortcut";
  const open = taskId
    ? `<form method="post" action="/iphone/limpiar?lang=${lang}&amp;task=${taskId}"><button class="tool" type="submit" id="open-clean-shortcut" aria-describedby="clean-scope">${label}</button></form>`
    : `<a class="tool" id="open-clean-shortcut" aria-describedby="clean-scope" href="shortcuts://run-shortcut?name=Entity%20Clean%20Photos">${label}</a>`;
  return shell(lang, `<main class="home clean-photos">
    <h1>${es ? "Limpiar galería" : "Clean gallery"}</h1>
    <p id="clean-scope">${es ? "Entity Clean Photos elimina todas las fotos y todos los videos de la fototeca del iPhone dedicado a Alfonsito." : "Entity Clean Photos deletes all photos and videos from the photo library on Alfonsito’s dedicated iPhone."}</p>
    <p>${iCloudDeletionNote(lang)}</p>
    <p>${es ? "Atajos necesita acceso completo a Fotos. Revisá la confirmación en el iPhone antes de continuar." : "Shortcuts needs full access to Photos. Review the confirmation on the iPhone before continuing."}</p>
    <div class="phone-links"><a class="tool" href="/iphone/acciones?lang=${lang}">${es ? "Cancelar" : "Cancel"}</a>
      ${open}</div>
    <p class="phone-links"><a href="/atajos?lang=${lang}#entity-clean-photos">${es ? "Instalar Entity Clean Photos" : "Install Entity Clean Photos"}</a></p>
  </main>`, true, "/iphone/limpiar", "", "", taskId);
}

export function phoneOfflinePage(lang, path) {
  const t = copy[lang];
  return shell(lang, `<main class="home"><h1>Alfonsito</h1><p>${t.offlinePhone}</p>
    <a class="primary" href="${path}?lang=${lang}">${t.retryPhone}</a></main>`, true, path, "/ui/reconnect.js");
}

function shortcutTile(shortcut, lang) {
  const {title, checking, ready, manual, unavailable} = shortcut[lang];
  const id = "phone-action-" + shortcut.path;
  const stateId = shortcut.kind === "safari" ? "phone-action-state" : id + "-state";
  return `<a class="phone-action task-action" id="${id}" aria-disabled="true" aria-describedby="${stateId}"
      data-task-kind="${shortcut.kind}" data-launch-path="${shortcut.review || "/iphone/acciones/" + shortcut.path}" ${shortcut.review ? `data-manual-path="${shortcut.review}"` : `data-name="${shortcut.name}"`}
      data-ready="${ready}" data-manual="${manual}" data-checking="${checking}" data-unavailable="${unavailable}">
    <span>${title}</span><span id="${stateId}" class="action-state" role="status">${checking}</span></a>`;
}

export function phoneActionsPage(lang, error = "", shortcut) {
  const es = lang === "es";
  const other = es ? "en" : "es";
  const base = "/iphone/acciones?lang=";
  const title = es ? "Acciones" : "Actions";
  const shortcuts = preparedShortcuts.map(shortcut => shortcutTile(shortcut, lang)).join("");
  const content = error
    ? `<h1>${shortcut[lang][error]}</h1><a class="phone-action" href="${base}${lang}">${es ? "Volver a Acciones" : "Back to Actions"}</a>`
    : `<h1>${title}</h1><div class="phone-action-list">
      ${shortcuts}
      <a class="phone-action" id="phone-instagram-post" href="/atajos?lang=${lang}#entity-instagram-post">${es ? "Cómo abrir «Nueva publicación»" : "How to open New post"}</a>
      <a class="phone-action" id="phone-open-copied-link" href="shortcuts://run-shortcut?name=Entity%20Safari&amp;input=clipboard">${es ? "Abrir enlace copiado" : "Open copied link"}</a>
      ${shortcutTile(mediaReview, lang)}${shortcutTile(cleanReview, lang)}
      <a class="phone-action" href="shortcuts://run-shortcut?name=Entity%20Screenshot">${es ? "Tomar captura" : "Take screenshot"}</a>
      <a class="phone-action" href="shortcuts://run-shortcut?name=Entity%20Clipboard">${es ? "Copiar al portapapeles" : "Copy to clipboard"}</a>
    </div><a class="phone-setup-link" href="/atajos?lang=${lang}">${es ? "Configurar atajos" : "Set up shortcuts"}</a>`;
  return `<!doctype html><html lang="${lang}"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">${phoneHead}
    <title>${title} · Alfonsito</title><link rel="stylesheet" href="/ui/phone-actions.css?v=3">
    <script defer src="/ui/iphone-ready.js"></script>${error ? "" : '<script defer src="/ui/phone-actions.js?v=4"></script>'}</head>
    <body class="phone-actions"><header><a href="/iphone?lang=${lang}">← Alfonsito</a>
      <a hreflang="${other}" href="${base}${other}">${copy[lang].switch}</a></header><main>${content}</main></body></html>`;
}

export function shortcutsPage(lang, scope = "phone") {
  const es = lang === "es";
  const t = copy[lang];
  const title = es ? "Atajos del iPhone" : "iPhone shortcuts";
  const intro = es
    ? "Los atajos de Alfonsito están juntos en la única pantalla de Inicio del iPhone."
    : "Alfonsito’s shortcuts are together on the iPhone’s single Home Screen.";
  const clipboardSetup = es
    ? `<p>Si ya tenés <b>PhysiClaw Clipboard</b>, editá ese mismo atajo y conservá su nombre, su ícono de Inicio y su encabezado <code>Authorization</code>.</p>
      <ol><li><b>Obtener contenido de URL</b> con la URL y el método GET de esta tarjeta.</li>
      <li><b>Obtener texto de la entrada</b>. Elegí el resultado de «Obtener contenido de URL» como entrada.</li>
      <li><b>Copiar al portapapeles</b>. Elegí el texto de la acción anterior.</li></ol>
      <p>Para probarlo con un usuario que Entity haya preparado, tocá <b>Clipboard</b> en Inicio, abrí <b>ProfileGram</b> y tocá <b>Pegar</b> en el campo de usuario. Antes de aceptar, comprobá que el texto coincida exactamente con el de la tarea.</p>`
    : `<p>If you already have <b>PhysiClaw Clipboard</b>, edit that shortcut and keep its name, Home Screen icon, and <code>Authorization</code> header.</p>
      <ol><li><b>Get Contents of URL</b> using the URL and GET method on this card.</li>
      <li><b>Get Text from Input</b>. Set its input to the result of Get Contents of URL.</li>
      <li><b>Copy to Clipboard</b>. Select the text from the previous action.</li></ol>
      <p>To test with a username Entity has prepared, tap <b>Clipboard</b> on Home, open <b>ProfileGram</b>, and tap <b>Paste</b> in the username field. Before confirming, check that the text exactly matches the task.</p>`;
  const rows = [
    ["screenshot", "Entity Screenshot", "PhysiClaw Upload Screenshot", "POST", es ? "<p>Mantené «Tomar captura de pantalla» antes de la solicitud. En «Cuerpo de la solicitud», elegí «Archivo» y seleccioná esa captura.</p>" : "<p>Keep Take Screenshot before the request. Under Request Body, choose File and select that screenshot.</p>"],
    ["clipboard", "Entity Clipboard", "PhysiClaw Clipboard", "GET", clipboardSetup],
  ];
  const cards = rows.map(([kind, name, installedName, method, instructions]) => `<section class="shortcut-card" id="entity-${kind}"><h2>${name}</h2>
    <p><b>${es ? "Método" : "Method"}</b> ${method}</p><label>URL<input value="https://entity.livinginacat.world/api/bridge/${kind}" readonly></label>
    <button type="button" class="small" data-copy-url>${es ? "Copiar URL" : "Copy URL"}</button>
    <p>${es ? "En «Encabezados», agregá" : "Under Headers, add"} <code>Authorization</code>. ${es ? "Pegá como valor la autorización de este atajo." : "Paste this shortcut’s authorization as its value."}</p>
    <button type="button" class="small" data-credential="${kind}">${es ? "Copiar autorización" : "Copy authorization"}</button>
    <input class="copy-fallback" aria-label="${es ? "Valor para copiar" : "Value to copy"}" readonly hidden>
    <p class="copy-status" role="status"></p>${instructions}
    <a target="_blank" rel="noopener noreferrer" href="shortcuts://open-shortcut?name=${encodeURIComponent(name)}">${es ? "Abrir este atajo en Atajos" : "Open this shortcut in Shortcuts"}</a>
    <details><summary>${es ? "Atajo instalado con el nombre anterior" : "Shortcut installed under its previous name"}</summary><a target="_blank" rel="noopener noreferrer" href="shortcuts://open-shortcut?name=${encodeURIComponent(installedName)}">${es ? "Abrir el atajo instalado" : "Open the installed shortcut"}</a></details></section>`).join("");
  const media = `<section class="shortcut-card" id="entity-media"><h2>Entity Media</h2>
    <p>${es ? "Descargá el archivo en el iPhone, abrilo desde Descargas y tocá «Agregar atajo». Para guardar un archivo preparado, abrí Fotos de Alfonsito y tocá «Guardar en Fotos» junto a ese archivo. Ese botón le pasa a Entity Media el permiso temporal de importación." : "Download the file on the iPhone, open it from Downloads, and tap “Add Shortcut.” To save a prepared file, open Alfonsito Photos and tap “Save to Photos” beside that file. This button passes its temporary import ticket to Entity Media."}</p>
    <a class="primary" target="_blank" rel="noopener noreferrer" href="/ui/entity-media.shortcut" download="Entity Media.shortcut">${es ? "Descargar atajo" : "Download shortcut"}</a>
    <details class="media-steps"><summary>${es ? "Configurar a mano" : "Set up manually"}</summary>
    <p>${es ? "Creá un atajo con este nombre exacto y agregá estas acciones en orden." : "Create a shortcut with this exact name and add these actions in order."}</p>
    <ol class="media-steps">
      <li>${es ? "Obtener contenido de URL" : "Get Contents of URL"} <code>https://entity.livinginacat.world/api/bridge/media/import</code></li>
      <li>${es ? "Guardar en álbum de fotos. Usá el contenido de la primera acción." : "Save to Photo Album. Use the contents from the first action."}</li>
      <li>${es ? "Obtener contenido de URL" : "Get Contents of URL"} <code>https://entity.livinginacat.world/api/bridge/media/saved</code></li>
    </ol>
    <p>${es ? "En ambas solicitudes elegí POST. Agregá el encabezado Authorization con Bearer, un espacio y la variable «Entrada del atajo»." : "Set both requests to POST. Add the Authorization header with Bearer, a space, and the Shortcut Input variable."}</p>
    </details>
  </section>`;
  const safari = `<section class="shortcut-card" id="entity-safari"><h2>Entity Safari</h2>
    <p>${es ? "Descargá el archivo en el iPhone, abrilo desde Descargas y tocá «Agregar atajo». Si ya tenés Entity Safari, tocá «Reemplazar» cuando iOS lo ofrezca. Conservá el nombre." : "Download the file on the iPhone, open it from Downloads, and tap “Add Shortcut.” If Entity Safari is already installed, choose “Replace” when iOS offers it. Keep the shortcut name."}</p>
    <a class="primary" target="_blank" rel="noopener noreferrer" href="/ui/entity-safari.shortcut?v=https-default" download="Entity Safari.shortcut">${es ? "Descargar Entity Safari" : "Download Entity Safari"}</a>
    <p>${es ? "En Acciones, tocá «Abrir URL en Safari» cuando veás «URL preparada». También podés tocar «Abrir enlace copiado» para usar directamente el portapapeles. Si hay solo un dominio, el atajo agrega https://." : "In Actions, tap “Open URL in Safari” when you see “URL ready.” You can also tap “Open copied link” to use the clipboard directly. If it contains just a domain, the shortcut adds https://."}</p>
    <a href="/iphone/acciones?lang=${lang}">${es ? "Abrir Acciones" : "Open Actions"}</a></section>`;
  const instagram = `<section class="shortcut-card" id="entity-instagram"><h2>Entity Instagram</h2>
    <p>${es ? "Descargá el archivo en el iPhone, abrilo desde Descargas y tocá «Agregar atajo». Conservá el nombre Entity Instagram." : "Download the file on the iPhone, open it from Downloads, and tap “Add Shortcut.” Keep the name Entity Instagram."}</p>
    <a class="primary" target="_blank" rel="noopener noreferrer" href="/ui/entity-instagram.shortcut" download="Entity Instagram.shortcut">${es ? "Descargar Entity Instagram" : "Download Entity Instagram"}</a>
    <p>${es ? "Si falta el ícono, elegí «Agregar a Inicio» en los detalles del atajo y llamalo «ProfileGram». En Inicio, el ícono rosado ProfileGram está justo a la derecha de SearchGram." : "If the icon is missing, choose “Add to Home Screen” in the shortcut’s details and name it “ProfileGram”. On Home, the pink ProfileGram icon is immediately to the right of SearchGram."}</p>
    <p>${es ? "Para «Abrí @chatgptricks en Instagram», Entity prepara el usuario. El brazo toca Clipboard en Inicio para cargarlo en el portapapeles del iPhone. Luego toca ProfileGram, pega el usuario y verifica el texto antes de confirmar." : "For “Open @chatgptricks on Instagram,” Entity prepares the username. The arm taps Clipboard on Home to load it into the iPhone clipboard. It then taps ProfileGram, pastes the username and checks the text before confirming."}</p>
    <a href="/iphone/acciones?lang=${lang}">${es ? "Abrir Acciones" : "Open Actions"}</a></section>`;
  const instagramPost = `<section class="shortcut-card" id="entity-instagram-post"><h2>${es ? "Nueva publicación en Instagram" : "New post on Instagram"}</h2>
    <p>${es ? "En Inicio del iPhone, mantené presionado el ícono de la app Instagram en el Dock. Si aparece «Nueva publicación» en el menú, tocala." : "On the iPhone Home Screen, touch and hold the Instagram app icon in the Dock. If New post appears in the menu, tap it."}</p>
    <p>${es ? "También podés abrir Instagram y, desde tu perfil, tocar «+» y elegir «Publicación». El ícono rosado ProfileGram abre perfiles." : "You can also open Instagram, tap + on your profile and choose Post. The pink ProfileGram icon opens profiles."}</p>
    <a href="/iphone/acciones?lang=${lang}">${es ? "Abrir Acciones" : "Open Actions"}</a></section>`;
  const clean = `<section class="shortcut-card" id="entity-clean-photos"><h2>Entity Clean Photos</h2>
    <p>${es ? "Este atajo elimina todas las fotos y todos los videos del iPhone dedicado. Instalalo en el iPhone de Alfonsito y conservá el nombre Entity Clean Photos." : "This shortcut deletes all photos and videos on the dedicated iPhone. Install it on Alfonsito’s iPhone and keep the name Entity Clean Photos."}</p>
    <p>${es ? "Atajos necesita acceso completo a Fotos." : "Shortcuts needs full access to Photos."} ${iCloudDeletionNote(lang)}</p>
    <a class="primary" target="_blank" rel="noopener noreferrer" href="/ui/entity-clean-photos.shortcut" download="Entity Clean Photos.shortcut">${es ? "Descargar Entity Clean Photos" : "Download Entity Clean Photos"}</a>
    <p>${es ? "Abrí el archivo desde Descargas y tocá «Agregar atajo». Para usarlo, abrí Acciones y elegí «Limpiar galería». El iPhone te pedirá confirmación." : "Open the file from Downloads and tap “Add Shortcut.” To use it, open Actions and choose “Clean gallery.” The iPhone asks for confirmation."}</p>
    <a href="/iphone/acciones?lang=${lang}">${es ? "Abrir Acciones" : "Open Actions"}</a></section>`;
  const searches = searchShortcuts.map(({name, path, app}) => `<section class="shortcut-card" id="entity-${path}">
    <h3>${es ? "Buscar en " : "Search "}${app}</h3>
    <a class="primary" target="_blank" rel="noopener noreferrer" href="/ui/entity-${path}.shortcut" download="${name}.shortcut">${es ? "Descargar " : "Download "}${name}</a>
  </section>`).join("");
  return shell(lang, `<main class="home shortcut-install">
    ${scope === "operator" ? `<a class="back-link" href="/?lang=${lang}">← ${es ? "Panel del operador" : "Operator dashboard"}</a>` : ""}
    <h1>${title}</h1><p>${intro}</p>
    <details><summary>${es ? "Íconos de Inicio" : "Home Screen icons"}</summary>
      <ul>
        <li>${es ? "Fila superior" : "Top row"} · Clipboard · SS Upload · Entity Media · Clean</li>
        <li>${es ? "Debajo del espacio libre" : "Below the open space"} · SearchGram · ProfileGram · Alfonsito</li>
        <li>${es ? "Fila siguiente" : "Next row"} · SearchX</li>
        <li>${es ? "Fila inferior" : "Bottom row"} · SearchTube · Safari</li>
        <li>Dock · Instagram · WhatsApp · X · ${es ? "Fotos" : "Photos"}</li>
      </ul>
    </details>
    <h2>${es ? "Atajos de búsqueda" : "Search shortcuts"}</h2>
    <p>${es ? "Descargá cada atajo en el iPhone, abrilo desde Descargas y tocá «Agregar atajo». Conservá el nombre original." : "Download each shortcut on the iPhone, open it from Downloads and tap “Add Shortcut.” Keep its original name."}</p>
    <p>${es ? "En la galería, la búsqueda de la tarea aparece primero. Para buscar a mano, copiá el texto en el iPhone y tocá el botón del servicio." : "The task’s search appears first in the gallery. To search manually, copy the text on the iPhone and tap the service’s button."}</p>
    <a href="/iphone/acciones?lang=${lang}">${es ? "Abrir galería" : "Open gallery"}</a>
    ${searches}${safari}${instagram}${instagramPost}${media}${clean}${cards}<a class="primary" href="/iphone/fotos?lang=${lang}">${es ? "Abrir Fotos de Alfonsito" : "Open Alfonsito Photos"}</a></main>`, true, "/atajos", "/ui/shortcuts.js?v=phone-navigation");
}

export function phonePairPage(lang, resume = "/iphone") {
  const es = lang === "es";
  return shell(lang, `<main class="home phone-pair"><h1>Alfonsito</h1>
    <p id="install-hint">${es ? "En Safari, tocá Compartir → Agregar a Inicio. Después abrí Alfonsito desde el nuevo ícono." : "In Safari, tap Share → Add to Home Screen. Then open Alfonsito using its new icon."}</p>
    <h2>${es ? "Vinculá este iPhone" : "Pair this iPhone"}</h2>
    <p>${es ? "Desde otro equipo, iniciá sesión en el panel de Entity, elegí «Vincular iPhone» y escribí este código." : "On another device, sign in to the Entity dashboard, choose “Pair iPhone”, and enter this code."}</p>
    <output id="pair-code" data-next="${resume}" class="pair-code" aria-label="${es ? "Código de vinculación" : "Pairing code"}">—</output>
    <p id="pair-message" role="status"></p><a href="/?lang=${lang}&amp;next=${encodeURIComponent(resume)}">${es ? "O iniciar sesión en este iPhone" : "Or sign in on this iPhone"}</a></main>`, false, "/iphone", "/ui/iphone-pair.js", resume === "/iphone" ? "" : resume);
}
