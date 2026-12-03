const tiles = [...document.querySelectorAll("[data-task-kind]")];
const lang = document.documentElement.lang;
const reserved = lang === "es" ? "Reservado para la tarea" : "Reserved for task";
let pending, timer, featured, originalNext;

function feature(next) {
  if (next === featured) return;
  if (featured) featured.parentElement.insertBefore(featured, originalNext);
  featured = next;
  if (!next) return;
  originalNext = next.nextElementSibling;
  const list = next.parentElement;
  if (next !== list.firstElementChild) list.prepend(next);
  // On a fresh task bring the heading and target into the same camera frame,
  // including a board restored partway down the list from the iOS app switcher.
  if (window.scrollY > 0) window.scrollTo(0, 0);
}

function display(tile, state, href) {
  if (href) {
    tile.setAttribute("href", href);
    tile.removeAttribute("aria-disabled");
  } else {
    tile.removeAttribute("href");
    tile.setAttribute("aria-disabled", "true");
  }
  tile.dataset.state = state;
  const status = tile.querySelector('[role="status"]');
  const label = state === "reserved" ? reserved : tile.dataset[state];
  if (status.textContent !== label) status.textContent = label;
}

function displayAction(action) {
  if (action === null) {
    feature(null);
    for (const tile of tiles) {
      const href = tile.dataset.manualPath ? tile.dataset.manualPath + "?lang=" + lang : "shortcuts://run-shortcut?name=" + encodeURIComponent(tile.dataset.name);
      display(tile, "manual", href);
    }
    return;
  }
  const active = tiles.find(tile => tile.dataset.taskKind === action?.kind);
  if (!active || !Number.isSafeInteger(action.id) || action.id <= 0) {
    feature(null);
    for (const tile of tiles) display(tile, "unavailable");
    return;
  }
  feature(active);
  const query = new URLSearchParams({task: String(action.id), lang});
  for (const tile of tiles) {
    if (tile === active) display(tile, "ready", tile.dataset.launchPath + "?" + query);
    else display(tile, "reserved");
  }
}

function suspend() {
  clearTimeout(timer);
  pending?.abort();
  pending = null;
  feature(null);
  for (const tile of tiles) display(tile, "checking");
}

async function refresh() {
  if (document.hidden || pending) return;
  clearTimeout(timer);
  const request = new AbortController();
  pending = request;
  const timeout = setTimeout(() => request.abort(), 6000);
  try {
    const response = await fetch("/entity/api/phone/action", { cache: "no-store", signal: request.signal });
    if (pending !== request) return;
    if (response.status === 401) {
      suspend();
      location.replace("/iphone?lang=" + lang);
      return;
    }
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (pending !== request) return;
    displayAction(data.action);
  } catch {
    if (pending === request) {
      for (const tile of tiles) display(tile, "unavailable");
    }
  } finally {
    clearTimeout(timeout);
    if (pending === request) {
      pending = null;
      if (!document.hidden) timer = setTimeout(refresh, 1500);
    }
  }
}

document.addEventListener("visibilitychange", () => document.hidden ? suspend() : refresh());
window.addEventListener("pagehide", suspend);
window.addEventListener("pageshow", refresh);
window.addEventListener("online", refresh);
refresh();
