const service = "https://livinginacat-admin.sentient-proposal-comments.workers.dev/api/package-overview";
const $ = (id) => document.getElementById(id);
const copy = {
  es: {
    title: "Seguimiento de paquetes", private: "Acceso privado", password: "Contraseña",
    enter: "Entrar", entering: "Abriendo…", lock: "Cerrar sesión", groups: "Consolidados",
    packages: "Paquetes", refresh: "Actualizar", search: "Buscar artículo o guía", filterLabel: "Filtrar paquetes",
    passwordError: "La contraseña no coincide.", rate: "Esperá un minuto antes de volver a intentar.",
    unavailable: "El seguimiento no está disponible en este momento.", expired: "La sesión venció. Ingresá de nuevo.",
    checked: "Verificado el", all: "Todos", pending: "Pendientes", received: "En Speedy", waiting: "Sin guía",
    transit: "Rumbo a Miami", amazon_delivered: "Entregado por Amazon", miami: "Recibido en Miami",
    costa_rica: "En Costa Rica", delivered: "Entregado", speedyReceived: "Recibido por Speedy",
    open: "Con cupo", full: "Lleno", closed: "Sin cupo", assigned: "asignados", intake: "recibidos",
    consolidate: "Consolidado", unassigned: "Sin consolidar", prealert: "Prealerta registrada",
    eta: "Llegada estimada", contents: "Ver contenido", combined: "Paquete con varios artículos",
    item: "artículo", items: "artículos", packagesLower: "paquetes", packageLower: "paquete", noPhoto: "Foto sin confirmar",
    noResults: "No hay paquetes que coincidan con estos filtros.", guideCopy: "Copiar guía", copied: "Guía copiada",
  },
  en: {
    title: "Package tracker", private: "Private access", password: "Password",
    enter: "Open tracker", entering: "Opening…", lock: "Sign out", groups: "Consolidations",
    packages: "Packages", refresh: "Refresh", search: "Search item or tracking number", filterLabel: "Filter packages",
    passwordError: "That password is incorrect.", rate: "Wait one minute before trying again.",
    unavailable: "Package tracking is unavailable right now.", expired: "Your session expired. Sign in again.",
    checked: "Verified", all: "All", pending: "Pending", received: "At Speedy", waiting: "Awaiting tracking",
    transit: "In transit to Miami", amazon_delivered: "Delivered by Amazon", miami: "Received in Miami",
    costa_rica: "In Costa Rica", delivered: "Delivered", speedyReceived: "Received by Speedy",
    open: "Space available", full: "Full", closed: "No space", assigned: "assigned", intake: "received",
    consolidate: "Consolidation", unassigned: "Unassigned", prealert: "Pre-alert on file",
    eta: "Estimated arrival", contents: "View contents", combined: "Multi-item package",
    item: "item", items: "items", packagesLower: "packages", packageLower: "package", noPhoto: "Photo unavailable",
    noResults: "No packages match these filters.", guideCopy: "Copy tracking number", copied: "Tracking number copied",
  },
};
let language = new URL(location.href).searchParams.get("lang") === "en" ? "en" : "es";
let token = null;
let snapshot = null;
let filter = "all";
let groupFilter = null;
let refreshing = false;
const receivedStages = new Set(["miami", "costa_rica", "delivered"]);
const stageOrder = ["amazon_delivered", "transit", "waiting", "miami", "costa_rica", "delivered"];
const t = (key) => copy[language][key];
const locale = () => language === "es" ? "es-CR" : "en-US";
const displayTitle = (item) => (language === "es" && item.localTitle) || item.title;
const simplify = (value) => value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
const pluralize = (number, singular, plural) => `${number} ${t(number === 1 ? singular : plural)}`;

function element(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content) node.textContent = content;
  return node;
}

function photo(item, className = "") {
  const image = element("img", className);
  image.src = item.image;
  image.alt = displayTitle(item);
  image.loading = "lazy";
  image.decoding = "async";
  image.referrerPolicy = "no-referrer";
  image.addEventListener("error", () => {
    image.replaceWith(element("span", "placeholder", t("noPhoto")));
  }, { once: true });
  return image;
}

function prettyDate(date, time = false) {
  return new Intl.DateTimeFormat(locale(), {
    timeZone: "America/Costa_Rica", dateStyle: "medium", ...(time && { timeStyle: "short" }),
  }).format(new Date(time ? date : `${date}T12:00:00Z`));
}

function showMessage(id, key) {
  const node = $(id);
  node.dataset.message = key || "";
  node.textContent = key ? t(key) : "";
  node.hidden = !key;
}

async function api(path, options) {
  const result = await fetch(`${service}/${path}`, {
    credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer", ...options,
  });
  const body = await result.json().catch(() => ({}));
  if (!result.ok) {
    const codes = { password: "passwordError", rate: "rate", session: "expired" };
    throw new Error(codes[body.error] || "unavailable");
  }
  return body;
}

function lock(reason) {
  token = null;
  snapshot = null;
  groupFilter = null;
  filter = "all";
  for (const id of ["packages", "groups", "metrics"]) $(id).replaceChildren();
  $("search").value = "";
  $("overview").hidden = true;
  $("lock").hidden = true;
  $("login").hidden = false;
  showMessage("login-message", reason);
  $("password").focus();
}

function renderMetrics() {
  const received = snapshot.packages.filter((parcel) => receivedStages.has(parcel.stage)).length;
  const metrics = [
    [snapshot.packages.length - received, "pending"],
    [received, "received"],
    [snapshot.packages.filter((parcel) => parcel.stage === "waiting").length, "waiting"],
  ];
  $("metrics").replaceChildren(...metrics.map(([count, label]) => {
    const card = element("div", "metric");
    card.append(element("strong", "", String(count)), element("span", "", t(label)));
    return card;
  }));
}

function renderGroups() {
  $("groups").replaceChildren(...snapshot.groups.map((group) => {
    const card = element("button", "group");
    card.type = "button";
    card.setAttribute("aria-pressed", String(groupFilter === group.id));
    const header = element("div", "group-head");
    header.append(element("span", "group-id", `#${group.id}`), element("span", "group-state",
      t(group.assignable ? "open" : group.assigned >= group.maximum ? "full" : "closed")));
    const slots = element("div", "slotbar");
    slots.setAttribute("aria-hidden", "true");
    for (let index = 0; index < group.maximum; index++) {
      const state = index < group.received ? "slot received" : index < group.assigned ? "slot assigned" : "slot";
      slots.append(element("span", state));
    }
    card.append(header, slots,
      element("div", "group-meta", `${group.assigned}/${group.maximum} ${t("assigned")} · ${group.received} ${t("intake")}`));
    card.addEventListener("click", () => {
      groupFilter = groupFilter === group.id ? null : group.id;
      filter = "all";
      renderFilters();
      const target = [...$("groups").children].find((child) => child.querySelector(".group-id").textContent === `#${group.id}`);
      target?.focus({ preventScroll: true });
    });
    return card;
  }));
}

function packageCard(parcel) {
  const card = element("article", "card");
  const pictures = parcel.items.filter((item) => item.image);
  const gallery = element("div", pictures.length > 1 ? "photos multi" : "photos");
  if (!pictures.length) gallery.append(element("span", "placeholder", t("noPhoto")));
  gallery.append(...pictures.slice(0, 4).map((item) => photo(item)));
  if (parcel.items.length > 1)
    gallery.append(element("span", "photo-count", pluralize(parcel.items.length, "item", "items")));

  const body = element("div", "card-body");
  const header = element("div", "card-head");
  header.append(element("span", `badge ${parcel.stage}`, t(parcel.stage)),
    element("span", "consolidation", parcel.groupId ? `#${parcel.groupId}` : t("unassigned")));
  if (parcel.groupId)
    header.lastChild.setAttribute("aria-label", `${t("consolidate")} ${parcel.groupId}`);
  const headline = parcel.items.length === 1 ? displayTitle(parcel.items[0]) : t("combined");
  const heading = element("h3", parcel.items.length === 1 ? "single" : "", headline);
  heading.title = headline;
  const meta = element("ul", "card-meta");
  if (parcel.estimate) meta.append(element("li", "", `${t("eta")} · ${prettyDate(parcel.estimate)}`));
  if (parcel.carrier) meta.append(element("li", "", parcel.carrier));
  if (parcel.prealert) meta.append(element("li", "", t("prealert")));
  if (parcel.tracking) {
    const guide = element("button", "copy-guide", parcel.tracking);
    guide.type = "button";
    guide.setAttribute("aria-label", `${t("guideCopy")} ${parcel.tracking}`);
    guide.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(parcel.tracking);
        guide.textContent = t("copied");
        setTimeout(() => { guide.textContent = parcel.tracking; }, 1400);
      } catch {
        const selection = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(guide);
        selection.removeAllRanges();
        selection.addRange(range);
      }
    });
    const line = element("li");
    line.append(guide);
    meta.append(line);
  }
  body.append(header, heading, meta);
  const details = element("details");
  details.append(element("summary", "", t("contents")));
  const list = element("ul", "item-list");
  for (const item of parcel.items) {
    const line = element("li", "item-row");
    const label = element("div", "", displayTitle(item));
    if (item.quantity) label.append(element("small", "", `× ${item.quantity}`));
    line.append(item.image ? photo(item, "item-photo") : element("span"), label);
    list.append(line);
  }
  details.append(list);
  body.append(details);
  card.append(gallery, body);
  return card;
}

function renderPackages() {
  const query = simplify($("search").value.trim());
  const packages = snapshot.packages.filter((parcel) => {
    const received = receivedStages.has(parcel.stage);
    return (!groupFilter || parcel.groupId === groupFilter) &&
      (filter === "all" || (filter === "pending" && !received) ||
        (filter === "received" && received) || filter === parcel.stage) &&
      (!query || simplify([
        parcel.tracking, parcel.groupId, parcel.carrier,
        ...parcel.items.flatMap((item) => [item.title, item.localTitle]),
      ].join(" ")).includes(query));
  }).sort((a, b) => stageOrder.indexOf(a.stage) - stageOrder.indexOf(b.stage) ||
    (a.estimate || "9999").localeCompare(b.estimate || "9999"));
  $("shown").textContent = pluralize(packages.length, "packageLower", "packagesLower");
  $("packages").replaceChildren(...(packages.length ? packages.map(packageCard) :
    [element("p", "empty", t("noResults"))]));
}

function renderFilters() {
  $("filters").replaceChildren(...["all", "pending", "received", "waiting"].map((name) => {
    const button = element("button", "tab", t(name));
    button.type = "button";
    button.setAttribute("aria-pressed", String(filter === name));
    button.addEventListener("click", () => {
      filter = name;
      for (const item of $("filters").children) item.setAttribute("aria-pressed", String(item === button));
      renderPackages();
    });
    return button;
  }));
  $("clear-group").hidden = !groupFilter;
  $("clear-group").textContent = groupFilter ? `#${groupFilter} ×` : "";
  renderGroups();
  renderPackages();
}

function render() {
  $("checked").textContent = `${t("checked")} ${prettyDate(snapshot.checkedAt, true)} · CR`;
  renderMetrics();
  renderFilters();
}

function setLanguage() {
  document.documentElement.lang = language;
  document.title = `${t("title")} · Living in a Cat World`;
  for (const node of document.querySelectorAll("[data-copy]")) node.textContent = t(node.dataset.copy);
  for (const id of ["login-message", "dashboard-message"]) showMessage(id, $(id).dataset.message);
  $("language").textContent = language === "es" ? "EN" : "ES";
  $("language").setAttribute("aria-label", language === "es" ? "Switch to English" : "Cambiar a español");
  $("search").placeholder = t("search");
  $("filters").setAttribute("aria-label", t("filterLabel"));
  if (snapshot) render();
}

async function refresh() {
  if (!token || refreshing) return;
  refreshing = true;
  $("reload").disabled = true;
  const currentSession = token;
  try {
    const data = await api("data", { headers: { Authorization: `Bearer ${currentSession}` } });
    if (token !== currentSession) return;
    const changed = data.checkedAt !== snapshot?.checkedAt;
    snapshot = data;
    showMessage("dashboard-message");
    if (changed) render();
  } catch (error) {
    if (token !== currentSession) return;
    if (error.message === "expired") lock("expired");
    else showMessage("dashboard-message", "unavailable");
  } finally {
    refreshing = false;
    $("reload").disabled = false;
  }
}

$("access").addEventListener("submit", async (event) => {
  event.preventDefault();
  if ($("submit").disabled) return;
  showMessage("login-message");
  $("submit").disabled = true;
  $("submit").textContent = t("entering");
  try {
    const response = await api("session", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: $("password").value }),
    });
    const data = await api("data", { headers: { Authorization: `Bearer ${response.token}` } });
    $("password").value = "";
    token = response.token;
    snapshot = data;
    $("login").hidden = true;
    $("overview").hidden = false;
    $("lock").hidden = false;
    render();
  } catch (error) {
    const key = ["passwordError", "rate", "expired"].includes(error.message) ? error.message : "unavailable";
    showMessage("login-message", key);
  } finally {
    $("submit").disabled = false;
    $("submit").textContent = t("enter");
  }
});
$("language").addEventListener("click", () => {
  language = language === "es" ? "en" : "es";
  const url = new URL(location.href);
  url.searchParams.set("lang", language);
  history.replaceState(null, "", url);
  setLanguage();
});
$("lock").addEventListener("click", () => lock());
$("reload").addEventListener("click", refresh);
$("search").addEventListener("input", renderPackages);
$("clear-group").addEventListener("click", () => {
  groupFilter = null;
  renderFilters();
});
setInterval(() => { if (!document.hidden) refresh(); }, 60_000);
setLanguage();
