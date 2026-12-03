const es = document.documentElement.lang === "es";
const lang = es ? "es" : "en";
const form = document.getElementById("media-upload");
const field = document.getElementById("media-file");
const submit = form.querySelector("button");
const feedback = document.getElementById("media-feedback");
const state = document.getElementById("media-state");
const list = document.getElementById("media-list");
const types = new Map([
  ["jpg", "image/jpeg"], ["jpeg", "image/jpeg"], ["png", "image/png"],
  ["mp4", "video/mp4"], ["mov", "video/quicktime"],
]);
const labels = {
  waiting: es ? "Esperando al iPhone" : "Waiting for iPhone",
  importing: es ? "Importación iniciada" : "Import started",
  saved: es ? "Guardado en Fotos" : "Saved to Photos",
};
let draft;
let busy = false;
let polling = false;
let lastView;

async function request(path = "", options) {
  const response = await fetch("/api/media" + path, { cache: "no-store", ...options });
  if (response.status === 401) {
    location.replace("/?next=%2Fmedios&lang=" + lang);
    throw new Error();
  }
  if (!response.ok) throw new Error("HTTP " + response.status);
  return response.json();
}

function render(items) {
  const snapshot = JSON.stringify(items);
  if (snapshot !== lastView) {
    list.replaceChildren(...items.map(item => {
      const row = document.createElement("li");
      row.className = "queue-item";
      const detail = document.createElement("div");
      detail.className = "queue-detail";
      const name = document.createElement("p");
      name.className = "queue-title";
      name.textContent = item.name;
      const status = document.createElement("p");
      status.className = "queue-meta";
      status.textContent = labels[item.state];
      detail.append(name, status);
      row.append(detail);
      if (item.state !== "saved") {
        const actions = document.createElement("div");
        actions.className = "queue-actions";
        if (item.state === "waiting") {
          actions.append(actionButton(item.id, "remove", es ? "Quitar" : "Remove"));
        } else {
          status.textContent = es
            ? "Importación iniciada. Si Atajos ya terminó, revisá Fotos antes de habilitar otro intento o confirmar el guardado."
            : "Import started. If Shortcuts has finished, check Photos before allowing another attempt or confirming the save.";
          actions.append(
            actionButton(item.id, "retry", es ? "Habilitar otro intento" : "Allow another attempt"),
            actionButton(item.id, "confirm", es ? "Confirmar que está en Fotos" : "Confirm it’s in Photos"),
          );
        }
        row.append(actions);
      }
      return row;
    }));
    lastView = snapshot;
  }
  state.textContent = items.length ? "" : es ? "Todavía no hay envíos." : "No transfers yet.";
}

function actionButton(id, operation, label) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "small";
  button.textContent = label;
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await request("/" + encodeURIComponent(id) + "/" + operation, { method: "POST" });
      await refresh();
    } catch {
      feedback.textContent = es ? "El envío cambió o la bandeja está desconectada." : "The transfer changed or the inbox is offline.";
      button.disabled = false;
    }
  });
  return button;
}

async function refresh() {
  if (polling) return;
  polling = true;
  try {
    render((await request()).media);
  } catch {
    state.textContent = es ? "La bandeja de medios no está disponible." : "The media inbox is unavailable.";
  } finally {
    polling = false;
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (busy) return;
  const file = field.files[0];
  const mime = file && types.get(file.name.split(".").pop().toLowerCase());
  if (!file || !file.size || !mime || file.size > Number(form.dataset.limit)) {
    feedback.textContent = es ? "Elegí un archivo válido dentro del límite." : "Select an accepted file within the size limit.";
    return;
  }
  busy = field.disabled = submit.disabled = true;
  feedback.textContent = es ? "Enviando archivo…" : "Sending file…";
  try {
    if (draft?.file !== file) {
      const hash = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
      const sha256 = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
      draft = { file, sha256, id: crypto.randomUUID() };
    }
    await request("/" + draft.id, {
      method: "POST", body: file,
      headers: { "Content-Type": mime, "X-Media-Name": encodeURIComponent(file.name), "X-Media-Sha256": draft.sha256 },
    });
    field.value = "";
    draft = null;
    feedback.textContent = es ? "Archivo listo para guardar en el iPhone." : "File ready to save on iPhone.";
    await refresh();
  } catch {
    feedback.textContent = es ? "El envío no se confirmó. Podés reintentar con el mismo archivo." : "The transfer was not confirmed. You can retry with the same file.";
  } finally {
    busy = field.disabled = submit.disabled = false;
  }
});

refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 5000);
