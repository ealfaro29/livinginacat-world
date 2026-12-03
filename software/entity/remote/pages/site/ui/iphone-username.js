// Offer a native plain-text copy only for the current task on the mounted iPhone.
(() => {
  const anchor = document.getElementById("clipboard-card");
  if (!anchor) return;
  const panel = document.createElement("section");
  panel.id = "phone-username";
  panel.hidden = true;
  const name = document.createElement("p");
  name.className = "profile-name";
  const copy = document.createElement("button");
  copy.type = "button";
  copy.className = "bridge-link";
  copy.disabled = true;
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  panel.append(name, copy, status);
  anchor.before(panel);

  const endpoint = "/iphone/portapapeles/usuario";
  let task = null;
  let receipt = "";
  let busy = false;
  let generation = 0;
  const IDLE_DELAY = 25000;
  const ACTIVE_DELAY = 2500;
  let request, timer, leaving = false;
  let method = typeof ClipboardItem === "function" && navigator.clipboard?.write ? "item" : "text";
  const visible = () => !document.hidden && !leaving && document.body.classList.contains("mode-bridge");
  const same = (a, b) => a && b && a.task_id === b.task_id && a.username === b.username;
  function parse(value) {
    return value && Number.isSafeInteger(value.task_id) && value.task_id > 0 &&
      typeof value.username === "string" && /^[A-Za-z0-9_](?:[A-Za-z0-9_.]{0,28}[A-Za-z0-9_])?$/.test(value.username) ? value : null;
  }
  async function read(signal) {
    const response = await fetch(endpoint, {cache:"no-store", credentials:"same-origin", signal});
    return response.status === 200 ? parse(await response.json()) : null;
  }
  function update() {
    const es = document.documentElement.lang === "es";
    name.textContent = task?.username || "";
    copy.textContent = es ? "Copiar usuario" : "Copy username";
    status.textContent = receipt === "copied" ? (es ? "Usuario copiado" : "Username copied")
      : receipt === "retry" ? (es ? "Tocá otra vez para copiar" : "Tap again to copy") : "";
    panel.hidden = !task || !visible();
    copy.disabled = panel.hidden || busy;
  }
  function setTask(next) {
    if (!same(task, next)) receipt = "";
    task = next;
    update();
  }
  function suspend() {
    clearTimeout(timer);
    timer = undefined;
    const previous = request;
    request = undefined;
    previous?.abort();
    generation++;
    setTask(null);
  }
  async function refresh() {
    if (!visible()) { suspend(); return; }
    if (busy || request) return;
    clearTimeout(timer);
    timer = undefined;
    const controller = new AbortController();
    request = controller;
    const token = generation;
    try {
      const next = await read(controller.signal);
      if (request === controller && generation === token && visible()) setTask(next);
    } catch {
      if (request === controller && generation === token) setTask(null);
    } finally {
      if (request === controller) {
        request = undefined;
        if (visible()) timer = setTimeout(refresh, task ? ACTIVE_DELAY : IDLE_DELAY);
      }
    }
  }
  function legacyCopy(value) {
    const text = document.createElement("textarea");
    text.value = value;
    text.readOnly = true;
    text.style.cssText = "position:fixed;left:0;top:0;opacity:0;font-size:16px";
    document.body.appendChild(text);
    try {
      text.focus();
      text.select();
      text.setSelectionRange(0, value.length);
      if (!document.execCommand("copy")) throw Error("copy");
    } finally {
      text.remove();
    }
  }
  panel.addEventListener("click", event => event.stopPropagation());
  copy.addEventListener("click", async event => {
    event.stopPropagation(); // The bridge also listens for copy gestures on the body.
    if (busy || !task || !visible()) return;
    const selected = task;
    const token = ++generation;
    busy = true;
    receipt = "";
    update();
    let validated = false;
    function check(latest) {
      if (generation !== token || !visible()) throw Error("hidden");
      if (!same(latest, selected)) {
        setTask(latest);
        throw Error("changed");
      }
      validated = true;
      return selected.username;
    }
    try {
      if (method === "item") {
        // Safari requires write() in the original tap. Resolve the item only after
        // the server confirms this exact task and handle are still current.
        const plain = read().then(latest => new Blob([check(latest)], {type:"text/plain"}));
        plain.catch(() => {}); // A constructor refusal may discard the item promise.
        await navigator.clipboard.write([new ClipboardItem({"text/plain":plain})]);
      } else {
        // Older WebKit cannot promise a ClipboardItem. Revalidate synchronously
        // on this explicit tap so writeText / execCommand retain user activation.
        const request = new XMLHttpRequest();
        request.open("GET", endpoint, false);
        request.setRequestHeader("Cache-Control", "no-cache");
        request.send();
        const value = check(request.status === 200 ? parse(JSON.parse(request.responseText)) : null);
        if (method === "text" && navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(value);
        } else {
          legacyCopy(value);
        }
      }
      if (generation === token && same(task, selected) && visible()) receipt = "copied";
    } catch {
      if (generation === token && same(task, selected)) {
        if (method === "item") method = "text";
        else if (method === "text" && validated) method = "command";
        receipt = "retry";
      }
    } finally {
      busy = false;
      update();
      if (visible()) void refresh();
    }
  });
  document.addEventListener("visibilitychange", () => visible() ? refresh() : suspend());
  const watch = new MutationObserver(changes => {
    update();
    if (changes.some(change => change.target === document.body &&
        change.oldValue !== document.body.className)) void refresh();
  });
  watch.observe(document.documentElement, {attributes:true, attributeFilter:["lang"]});
  watch.observe(document.body, {attributes:true, attributeFilter:["class"], attributeOldValue:true});
  window.addEventListener("pagehide", () => { leaving = true; suspend(); });
  window.addEventListener("pageshow", () => { leaving = false; refresh(); });
  window.addEventListener("focus", refresh);
  window.addEventListener("online", refresh);
  void refresh();
})();
