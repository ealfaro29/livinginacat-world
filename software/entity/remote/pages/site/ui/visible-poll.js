// A single foreground read at a time. Pagehide matters for the back-forward cache.
export function visiblePoll(document, window, read, delay) {
  let timer, request, leaving = false;
  async function refresh() {
    if (document.hidden || leaving || request) return;
    clearTimeout(timer);
    timer = undefined;
    const controller = new AbortController();
    request = controller;
    try { await read(controller.signal); }
    finally {
      if (request === controller) {
        request = undefined;
        retime();
      }
    }
  }
  function retime() {
    clearTimeout(timer);
    timer = undefined;
    if (document.hidden || leaving || request) return;
    const next = typeof delay === "function" ? delay() : delay;
    if (Number.isFinite(next)) timer = setTimeout(refresh, next);
  }
  function pause() {
    clearTimeout(timer);
    timer = undefined;
    const outgoing = request;
    request = undefined;
    outgoing?.abort();
  }
  document.addEventListener("visibilitychange", () => document.hidden ? pause() : refresh());
  window.addEventListener("pagehide", () => { leaving = true; pause(); });
  window.addEventListener("pageshow", () => { leaving = false; refresh(); });
  window.addEventListener("online", refresh);
  refresh();
  refresh.retime = retime;
  return refresh;
}

// Frontend wake only: an initial foreground read, then no timers at rest.
// Ongoing tasks keep their live controls while visible; a manual wake is bounded.
export function conservativePoll(document, window, read, {interval, available, active, onWake}) {
  const awakeMs = 30000;
  const host = document.getElementById("current-task-controls");
  const es = document.documentElement.lang === "es";
  let until = 0, button, status;
  if (host) {
    const row = document.createElement("div");
    row.className = "task-control-buttons";
    button = document.createElement("button");
    button.type = "button";
    button.className = "small";
    button.id = "operator-wake";
    button.textContent = es ? "Despertar Alfonsito" : "Wake Alfonsito";
    button.title = es ? "Solo actualiza este panel. No mueve el equipo." : "Only refreshes this panel. Does not move the equipment.";
    status = document.createElement("small");
    status.setAttribute("role", "status");
    status.textContent = es ? "Solo actualiza este panel." : "Only refreshes this panel.";
    row.append(button, status);
    host.append(row);
  }
  const live = () => !document.hidden && available() && (active() || Date.now() < until);
  function show() {
    if (!status) return;
    const message = live()
      ? es ? "Actualizaciones activas." : "Live updates on."
      : es ? "Actualizaciones en pausa." : "Live updates asleep.";
    if (status.textContent !== message) status.textContent = message;
  }
  function sleep() { until = 0; show(); }
  document.addEventListener("visibilitychange", () => { if (document.hidden) sleep(); });
  window.addEventListener("pagehide", sleep);
  const refresh = visiblePoll(document, window, read, () => {
    show();
    if (!live()) return undefined;
    return active() ? interval : Math.max(0, Math.min(interval, until - Date.now()));
  });
  function wake() {
    if (document.hidden) return;
    until = Date.now() + awakeMs;
    return refresh();
  }
  button?.addEventListener("click", () => { onWake?.(); return wake(); });
  window.addEventListener("focus", () => { if (live()) refresh(); });
  wake.retime = refresh.retime;
  return wake;
}
