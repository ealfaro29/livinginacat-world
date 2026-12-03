const es = document.documentElement.lang === "es";
for (const card of document.querySelectorAll(".shortcut-card")) {
  const credential = card.querySelector("[data-credential]");
  if (!credential) continue;
  const status = card.querySelector(".copy-status");
  const field = card.querySelector(".copy-fallback");
  async function copy(value) {
    try {
      await navigator.clipboard.writeText(value);
      field.hidden = true;
      field.value = "";
      status.textContent = es ? "Copiado." : "Copied.";
    } catch {
      field.value = value;
      field.hidden = false;
      field.focus();
      field.select();
      status.textContent = es ? "Tocá el valor seleccionado y elegí Copiar." : "Tap the selected value and choose Copy.";
    }
  }
  card.querySelector("[data-copy-url]").addEventListener("click", () => copy(card.querySelector("label input").value));
  credential.addEventListener("click", async () => {
    credential.disabled = true;
    try {
      const response = await fetch("/atajos/autorizacion/" + credential.dataset.credential, { method: "POST", cache: "no-store" });
      if (response.status === 401) { location.replace("/?next=%2Fatajos&lang=" + (es ? "es" : "en")); return; }
      if (!response.ok) throw new Error();
      await copy(await response.text());
    } catch {
      status.textContent = es ? "Volvé a intentar la copia." : "Please try copying again.";
    } finally { credential.disabled = false; }
  });
}

const installStatus = document.getElementById("install-return");
const languageLink = document.querySelector("a[hreflang]");
function keepCard(id) {
  if (!id) return;
  const hash = "#" + id;
  if (location.hash !== hash) history.replaceState(history.state, "", hash);
  if (languageLink) languageLink.hash = hash;
}
if (languageLink) languageLink.hash = location.hash;
for (const link of document.querySelectorAll('.shortcut-card a[target="_blank"]')) {
  link.addEventListener("click", () => {
    keepCard(link.closest(".shortcut-card").id);
    installStatus.textContent = es
      ? "Al volver de la vista previa o de Atajos, elegí Acciones o Inicio de Alfonsito."
      : "When you return from the preview or Shortcuts, choose Actions or Alfonsito home.";
  });
}

// Load the file before offering the share button. iOS requires an active user
// gesture for share(); awaiting a download inside that gesture can consume it.
async function offerFileShare(link) {
  try {
    const response = await fetch(link.href, {cache:"no-cache"});
    if (!response.ok || response.headers.get("content-type")?.includes("text/html")) return;
    const blob = await response.blob();
    if (!blob.size) return;
    const file = new File([blob], link.download, {type:"application/octet-stream"});
    const data = {files:[file]};
    if (!navigator.canShare(data)) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "small share-shortcut";
    button.textContent = es ? "Compartir archivo…" : "Share file…";
    link.after(button);
    button.addEventListener("click", async () => {
      keepCard(link.closest(".shortcut-card").id);
      button.disabled = true;
      installStatus.textContent = es ? "Para guardarlo en el iPhone, elegí «Guardar en Archivos»." : "To save it on the iPhone, choose “Save to Files.”";
      try {
        await navigator.share(data);
      } catch (error) {
        installStatus.textContent = error.name === "AbortError"
          ? (es ? "Seguís en Alfonsito. Podés volver a Acciones." : "You’re still in Alfonsito. You can return to Actions.")
          : (es ? "Usá Descargar para abrir el archivo aparte." : "Choose Download to open the file separately.");
      } finally { button.disabled = false; }
    });
  } catch { /* The direct download remains available offline or without file sharing. */ }
}
if ((navigator.standalone || matchMedia("(display-mode: standalone)").matches) && navigator.canShare && navigator.share) {
  for (const link of document.querySelectorAll("a[download]")) offerFileShare(link);
}
