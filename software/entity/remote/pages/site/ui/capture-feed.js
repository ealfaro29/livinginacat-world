const list = document.getElementById("captures-list");
const status = document.getElementById("captures-status");
const es = document.documentElement.lang === "es";
const t = (spanish, english) => es ? spanish : english;
const order = document.getElementById("capture-order");
const olderButton = document.getElementById("captures-older");
const dates = new Intl.DateTimeFormat(es ? "es" : "en", { dateStyle: "short", timeStyle: "medium" });
const actions = {
  peek: t("Observar pantalla", "Observe screen"), screenshot: t("Captura del iPhone", "iPhone screenshot"),
  tap: t("Toque", "Tap"), double_tap: t("Toque doble", "Double tap"), long_press: t("Pulsación larga", "Long press"),
  swipe: t("Deslizar", "Swipe"), home_screen: t("Ir a Inicio", "Go to Home"),
  entity_tap_home_shortcut: t("Tocar el atajo guardado", "Tap saved shortcut"), entity_open_profile_shortcuts: t("Abrir Clipboard y ProfileGram", "Open Clipboard and ProfileGram"), entity_home_fast: t("Volver a Inicio y verificar", "Return to Home and verify"), entity_open_photos_fast: t("Abrir Fotos", "Open Photos"),
  entity_replay_profilegram: t("Abrir perfil de Instagram con gestos guardados", "Open Instagram profile with saved gestures"),
  entity_replay_instagram_post: t("Abrir Nueva publicación en Instagram", "Open New post in Instagram"),
  go_back: t("Volver", "Go back"), force_quit: t("Cerrar aplicación", "Close app"),
  unlock_phone: t("Desbloquear", "Unlock"), send_to_clipboard: t("Copiar al portapapeles", "Copy to clipboard"),
  sequence: t("Secuencia", "Sequence"),
};
const cards = new Map();
let serverTime = 0;
let clockAnchor = 0;
let available = false;
let leaving = false;
let request;
let head = [];
let past = new Map();
let nextBefore = null;
let loadingOlder = false;

function element(tag, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  return node;
}
function text(node, value) {
  if (node.textContent !== value) node.textContent = value;
}
function duration(seconds) {
  const value = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(value / 3600);
  const minutes = Math.floor(value % 3600 / 60);
  return [hours && hours + " h", (hours || minutes) && minutes + " min", value % 60 + " s"].filter(Boolean).join(" ");
}
function updateDuration(card) {
  const { entry, elapsed } = card;
  if (entry.kind !== "idle") return;
  const end = entry.ended_at ?? (serverTime + (available ? (performance.now() - clockAnchor) / 1000 : 0));
  text(elapsed, t("Duración", "Duration") + " · " + duration(end - entry.started_at));
}
function createCard() {
  const row = element("li", "capture-card");
  const picture = element("div", "capture-picture");
  const placeholder = element("span", "capture-placeholder");
  const open = element("a");
  open.target = "_blank";
  open.rel = "noopener";
  open.hidden = true;
  const image = element("img");
  image.loading = "lazy";
  image.decoding = "async";
  image.alt = t("Abrir captura completa", "Open full snapshot");
  open.append(image);
  picture.append(placeholder, open);
  const caption = element("div", "capture-caption");
  const label = element("strong", "capture-title");
  const actionLabel = element("span", "capture-action");
  const time = element("time");
  const elapsed = element("span", "capture-duration");
  caption.append(label, actionLabel, time, elapsed);
  row.append(picture, caption);
  const card = { row, open, image, placeholder, label, actionLabel, time, elapsed, url: "", retryAfter: 0 };
  image.addEventListener("error", () => {
    open.hidden = true;
    placeholder.hidden = false;
    text(placeholder, t("Imagen no disponible", "Image unavailable"));
    card.retryAfter = performance.now() + 15000;
  });
  return card;
}
function renderCard(card, entry) {
  card.entry = entry;
  card.row.dataset.kind = entry.kind;
  const idle = entry.kind === "idle";
  const action = Object.hasOwn(actions, entry.action) ? actions[entry.action] : (entry.action || "").replaceAll("_", " ");
  text(card.label, idle ? (entry.ended_at == null ? t("En reposo", "Idle") : t("Reposo finalizado", "Idle period ended"))
    : (entry.task_title || action || t("Acción", "Action")));
  text(card.actionLabel, !idle && entry.task_title && action ? t("Acción · ", "Action · ") + action : "");
  card.actionLabel.hidden = !card.actionLabel.textContent;
  const timestamp = entry.captured_at ?? entry.started_at;
  card.time.dateTime = new Date(timestamp * 1000).toISOString();
  text(card.time, dates.format(timestamp * 1000));
  card.elapsed.hidden = !idle;
  updateDuration(card);

  // Only load same-origin JPEGs published for this entry. Updating an idle
  // duration or repeating an identical feed response never reloads the image.
  const path = "/entity/api/camera/feed/" + entry.id + ".jpg";
  const url = entry.image_url === path ? path + "?at=" + encodeURIComponent(entry.captured_at ?? "") : "";
  const retry = card.retryAfter && performance.now() >= card.retryAfter;
  if (url === card.url && !retry && url) return;
  card.retryAfter = 0;
  card.url = url;
  card.open.hidden = !url;
  card.placeholder.hidden = Boolean(url);
  if (url) {
    card.open.href = url;
    card.image.src = url;
  } else {
    card.image.removeAttribute("src");
    card.open.removeAttribute("href");
    text(card.placeholder, entry.ended_at == null ? t("Esperando captura…", "Waiting for snapshot…") : t("Sin imagen", "No image"));
  }
}

function showEntries() {
  // The API returns newest first, including a stable sequence for equal times.
  const entries = [...head, ...past.values()];
  if (order?.value === "oldest") entries.reverse();
  const keep = new Set(entries.map(entry => entry.id));
  for (const [id, card] of cards) {
    if (!keep.has(id)) { card.row.remove(); cards.delete(id); }
  }
  for (const [index, entry] of entries.entries()) {
    let card = cards.get(entry.id);
    if (!card) { card = createCard(); cards.set(entry.id, card); }
    renderCard(card, entry);
    if (list.children[index] !== card.row) list.insertBefore(card.row, list.children[index] || null);
  }
  if (available) text(status, entries.length ? "" : t("Todavía no hay capturas.", "No snapshots yet."));
  if (olderButton) {
    olderButton.hidden = !nextBefore;
    olderButton.disabled = loadingOlder;
  }
}
const visibleEntries = entries => entries.filter(entry => entry.image_url || (entry.kind === "idle" && entry.ended_at == null));
function render(data) {
  if (!Number.isFinite(data.now) || !Array.isArray(data.entries)) throw new Error("feed");
  available = true;
  serverTime = data.now;
  clockAnchor = performance.now();
  const fresh = visibleEntries(data.entries);
  const ids = new Set(fresh.map(entry => entry.id));
  // Preserve pages the reader opened as new captures shift the first page.
  // After a long disconnect, restart at the contiguous page the Pi returned.
  if (past.size && data.next_before && head.some(entry => ids.has(entry.id))) {
    past = new Map([...head, ...past.values()].filter(entry => !ids.has(entry.id) && entry.image_url).map(entry => [entry.id, entry]));
  } else {
    past.clear();
    nextBefore = data.next_before || null;
  }
  head = fresh;
  showEntries();
}
order?.addEventListener("change", showEntries);
async function loadOlder() {
  if (!nextBefore || loadingOlder) return;
  loadingOlder = true;
  olderButton.disabled = true;
  const cursor = nextBefore;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch("/entity/api/camera/feed?before=" + encodeURIComponent(cursor), {
      cache: "no-store", signal: controller.signal,
    });
    if (controller.signal.aborted || document.hidden || leaving) return;
    if (response.status === 401) {
      location.replace("/?lang=" + (es ? "es" : "en") + "&next=" + encodeURIComponent(location.pathname));
      return;
    }
    if (!response.ok) throw new Error("older");
    const data = await response.json();
    if (cursor !== nextBefore || leaving) return;
    const ids = new Set(head.map(entry => entry.id));
    for (const entry of visibleEntries(data.entries)) {
      if (!ids.has(entry.id)) past.set(entry.id, entry);
    }
    nextBefore = data.next_before || null;
    showEntries();
  } catch {
    text(status, t("No se pudieron cargar las capturas anteriores. Podés volver a intentarlo.", "Couldn’t load older snapshots. You can try again."));
  } finally {
    clearTimeout(timeout);
    loadingOlder = false;
    olderButton.disabled = false;
  }
}
olderButton?.addEventListener("click", loadOlder);
async function refresh() {
  if (document.hidden || leaving || request) return;
  const controller = new AbortController();
  request = controller;
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch("/entity/api/camera/feed", { cache: "no-store", signal: controller.signal });
    if (controller.signal.aborted || document.hidden || leaving) return;
    if (response.status === 401) {
      location.replace("/?lang=" + (es ? "es" : "en") + "&next=" + encodeURIComponent(location.pathname));
      return;
    }
    if (!response.ok) throw new Error("feed");
    const data = await response.json();
    if (!document.hidden && !leaving && !controller.signal.aborted) render(data);
  } catch {
    if (leaving || document.hidden || (controller.signal.aborted && request !== controller)) return;
    available = false;
    text(status, cards.size ? t("Sin conexión. Se muestran las últimas capturas recibidas.", "Offline. Showing the last snapshots received.")
      : t("No se pudo cargar el historial. Podés actualizarlo.", "Couldn’t load the history. You can refresh it."));
  } finally {
    clearTimeout(timeout);
    if (request === controller) request = null;
  }
}
const heading = document.getElementById("captures-title");
if (heading) {
  const update = document.createElement("button");
  update.type = "button";
  update.className = "small";
  update.textContent = t("Actualizar capturas", "Refresh snapshots");
  update.addEventListener("click", refresh);
  heading.after(update);
}
window.addEventListener("entity:refresh-captures", refresh);
let durationTimer;
function suspend() {
  clearInterval(durationTimer); durationTimer = undefined;
  const outgoing = request;
  request = null;
  outgoing?.abort();
}
function resume() {
  if (document.hidden || leaving || durationTimer !== undefined) return;
  durationTimer = setInterval(() => {
    if (document.hidden || leaving || !available) return;
    for (const card of cards.values()) {
      if (card.entry.kind === "idle" && card.entry.ended_at == null) updateDuration(card);
    }
  }, 1000);
  refresh();
}
document.addEventListener("visibilitychange", () => document.hidden ? suspend() : resume());
window.addEventListener("pagehide", () => { leaving = true; suspend(); });
window.addEventListener("pageshow", () => { leaving = false; resume(); });
window.addEventListener("online", refresh);
resume();
