const bridge = document.getElementById("bridge-layer");
if (bridge) {
  const slot = document.getElementById("phone-media-slot");
  const panel = document.createElement("div");
  panel.id = "phone-media";
  panel.hidden = true;
  const save = document.createElement("a");
  save.hidden = true;
  const name = document.createElement("span");
  const status = document.createElement("span");
  status.setAttribute("role", "status");
  const setup = document.createElement("a");
  setup.className = "media-setup";
  panel.append(name, save, status, setup);
  (slot || bridge).appendChild(panel);
  panel.addEventListener("click", event => event.stopPropagation());
  const IDLE_DELAY = 30000;
  const ACTIVE_DELAY = 5000;
  let timer, request, leaving = false, hasMedia = false;
  const visible = () => !document.hidden && !leaving;
  function suspend() {
    clearTimeout(timer);
    timer = undefined;
    const previous = request;
    request = undefined;
    previous?.abort();
    panel.hidden = true;
    if (slot) slot.hidden = true;
  }
  async function refreshMedia() {
    if (!visible() || request) return;
    clearTimeout(timer);
    timer = undefined;
    const controller = new AbortController();
    request = controller;
    try {
      const response = await fetch("/api/media/phone", { cache: "no-store", signal: controller.signal });
      if (!response.ok) throw new Error();
      const { media } = await response.json();
      if (controller.signal.aborted || !visible()) return;
      hasMedia = Boolean(media);
      panel.hidden = !hasMedia;
      if (slot) slot.hidden = !hasMedia;
      if (!media) return;
      const es = document.documentElement.lang !== "en";
      name.textContent = media.name;
      save.textContent = es ? "Guardar en Fotos" : "Save to Photos";
      setup.textContent = es ? "Configurar el atajo" : "Set up shortcut";
      setup.href = "/atajos?lang=" + (es ? "es" : "en") + "#entity-media";
      save.hidden = media.state !== "waiting" || !media.shortcut?.startsWith("shortcuts://run-shortcut?");
      if (save.hidden) {
        save.removeAttribute("href");
      } else {
        save.href = media.shortcut;
      }
      status.textContent = save.hidden ? es ? "Importación iniciada" : "Import started" : "";
    } catch {
      if (request === controller) {
        hasMedia = false;
        panel.hidden = true;
        if (slot) slot.hidden = true;
      }
    } finally {
      if (request === controller) {
        request = undefined;
        if (visible()) timer = setTimeout(refreshMedia, hasMedia ? ACTIVE_DELAY : IDLE_DELAY);
      }
    }
  }

  document.addEventListener("visibilitychange", () => visible() ? refreshMedia() : suspend());
  window.addEventListener("pagehide", () => { leaving = true; suspend(); });
  window.addEventListener("pageshow", () => { leaving = false; refreshMedia(); });
  window.addEventListener("focus", refreshMedia);
  window.addEventListener("online", refreshMedia);
  save.addEventListener("click", () => {
    // Safari may return from the native shortcut without navigating this page.
    if (visible() && !request) {
      clearTimeout(timer);
      timer = setTimeout(refreshMedia, 500);
    }
  });
  refreshMedia();
}
