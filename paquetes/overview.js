import { matchesShipmentStage, matchingArticles, shipmentArticles } from "./articles.js?v=3";

const statusLabels = {
  pending: "pending",
  miami: "miamiItems",
  costa_rica: "costaRicaItems",
  dispatched: "dispatchedItems",
  delivered: "deliveredItems",
};
const filterLabels = { all: "all", ...statusLabels, waiting: "waiting" };

const service = "https://livinginacat-admin.sentient-proposal-comments.workers.dev/api/package-overview";
const $ = (id) => document.getElementById(id);
const copy = {
  es: {
    title: "Seguimiento de artículos", private: "Acceso privado", password: "Contraseña",
    enter: "Entrar", entering: "Abriendo…", lock: "Cerrar sesión", groups: "Consolidados",
    articles: "Artículos", refresh: "Actualizar", search: "Buscar artículo, guía o consolidado",
    filterLabel: "Filtrar artículos por estado de envío",
    passwordError: "La contraseña no coincide.", rate: "Esperá un minuto antes de volver a intentar.",
    unavailable: "El seguimiento no está disponible en este momento.", expired: "La sesión venció. Ingresá de nuevo.",
    checked: "Última actualización", all: "Todos", pending: "Pendientes", waiting: "Sin guía",
    miamiItems: "Recibidos en Miami", costaRicaItems: "Listos para enviar",
    dispatchedItems: "Enviados", deliveredItems: "Entregados",
    costaRicaContext: "En Costa Rica",
    statusNote: "Un artículo puede aparecer en varios estados si llega en distintos envíos.",
    transit: "Rumbo a Miami", amazon_delivered: "Entregado por Amazon", miami: "Recibido en Miami",
    costa_rica: "Listo para enviar · Costa Rica", dispatched: "Enviado por Speedy", delivered: "Entregado por Speedy",
    speedyReceived: "Ingreso confirmado por Speedy",
    open: "Con cupo", full: "Lleno", closed: "Sin cupo", assigned: "asignados", intake: "con ingreso confirmado",
    consolidate: "Consolidado", individual: "Envío individual", unassigned: "Sin consolidar", prealert: "Prealerta registrada",
    eta: "Llegada estimada a Miami", prealertedDate: "Prealerta registrada",
    prealertArrivalDate: "Llegada prevista a Miami (prealerta)",
    amazonDeliveredDate: "Entrega de Amazon en Miami", speedyReceivedDate: "Recepción confirmada por Speedy",
    costaRicaDate: "Confirmado en Costa Rica", dispatchedDate: "Despacho confirmado",
    deliveredDate: "Entrega final confirmada",
    item: "artículo", items: "artículos", unit: "unidad", units: "unidades",
    shipment: "envío", shipments: "envíos", of: "de", noPhoto: "Foto sin confirmar",
    noResults: "No hay artículos que coincidan con estos filtros.", guideCopy: "Copiar guía", copied: "Guía copiada",
  },
  en: {
    title: "Item tracker", private: "Private access", password: "Password",
    enter: "Open tracker", entering: "Opening…", lock: "Sign out", groups: "Consolidations",
    articles: "Items", refresh: "Refresh", search: "Search item, tracking number or consolidation",
    filterLabel: "Filter items by shipment status",
    passwordError: "That password is incorrect.", rate: "Wait one minute before trying again.",
    unavailable: "Package tracking is unavailable right now.", expired: "Your session expired. Sign in again.",
    checked: "Last updated", all: "All", pending: "Pending", waiting: "Awaiting tracking",
    miamiItems: "Received in Miami", costaRicaItems: "Ready for delivery",
    dispatchedItems: "Shipped", deliveredItems: "Delivered",
    costaRicaContext: "In Costa Rica",
    statusNote: "An item can appear in multiple statuses when it arrives in separate shipments.",
    transit: "In transit to Miami", amazon_delivered: "Delivered by Amazon", miami: "Received in Miami",
    costa_rica: "Ready for delivery · Costa Rica", dispatched: "Shipped by Speedy", delivered: "Delivered by Speedy",
    speedyReceived: "Intake confirmed by Speedy",
    open: "Space available", full: "Full", closed: "No space", assigned: "assigned", intake: "with confirmed intake",
    consolidate: "Consolidation", individual: "Individual shipment", unassigned: "Unassigned", prealert: "Pre-alert on file",
    eta: "Estimated Miami arrival", prealertedDate: "Pre-alert registered",
    prealertArrivalDate: "Estimated Miami arrival (pre-alert)",
    amazonDeliveredDate: "Amazon delivery in Miami", speedyReceivedDate: "Speedy receipt confirmed",
    costaRicaDate: "Confirmed in Costa Rica", dispatchedDate: "Dispatch confirmed",
    deliveredDate: "Final delivery confirmed",
    item: "item", items: "items", unit: "unit", units: "units",
    shipment: "shipment", shipments: "shipments", of: "of", noPhoto: "Photo unavailable",
    noResults: "No items match these filters.", guideCopy: "Copy tracking number", copied: "Tracking number copied",
  },
};
let language = new URL(location.href).searchParams.get("lang") === "en" ? "en" : "es";
let token = null;
let snapshot = null;
let articles = [];
let filter = "all";
let groupFilter = null;
let refreshing = false;
const t = (key) => copy[language][key];
const locale = () => language === "es" ? "es-CR" : "en-US";
const displayTitle = (item) => (language === "es" && item.localTitle) || item.title;
const pluralize = (number, singular, plural) => `${number} ${t(number === 1 ? singular : plural)}`;

function element(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content) node.textContent = content;
  return node;
}

function photo(item) {
  const image = element("img");
  image.src = item.image;
  image.alt = "";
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
  articles = [];
  groupFilter = null;
  filter = "all";
  for (const id of ["articles", "groups", "metrics"]) $(id).replaceChildren();
  $("search").value = "";
  $("metric-note").hidden = true;
  $("overview").hidden = true;
  $("lock").hidden = true;
  $("login").hidden = false;
  showMessage("login-message", reason);
  $("password").focus();
}

function renderMetrics() {
  const statusCounts = Object.entries(statusLabels).map(([status, label]) => ({
    status, label,
    count: articles.filter(({ shipments }) =>
      shipments.some(({ parcel }) => matchesShipmentStage(parcel.stage, status))).length,
  }));
  const counts = [{ status: "all", label: "articles", count: articles.length }, ...statusCounts];
  $("metrics").replaceChildren(...counts.map(({ status, label, count }) => {
    const card = element("div", `metric ${status}`);
    card.append(element("strong", "", String(count)), element("span", "", t(label)));
    if (status === "costa_rica") card.append(element("small", "", t("costaRicaContext")));
    return card;
  }));
  $("metric-note").hidden = statusCounts.reduce((total, { count }) => total + count, 0) <= articles.length;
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

function guideButton(tracking) {
  const guide = element("button", "copy-guide", tracking);
  guide.type = "button";
  guide.setAttribute("aria-label", `${t("guideCopy")} ${tracking}`);
  guide.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(tracking);
      guide.textContent = t("copied");
      setTimeout(() => { guide.textContent = tracking; }, 1400);
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(guide);
      selection.removeAllRanges();
      selection.addRange(range);
    }
  });
  return guide;
}

function shipmentDates(parcel) {
  const entries = Object.entries(parcel.dates || {})
    .filter(([key, date]) => date && t(`${key}Date`))
    .sort(([, first], [, second]) => first.localeCompare(second))
    .map(([key, date]) => [`${key}Date`, date]);
  if (parcel.estimate && (parcel.estimate !== parcel.dates?.prealertArrival || parcel.estimateEnd))
    entries.push(["eta", parcel.estimate, parcel.estimateEnd]);
  if (!entries.length) return null;

  const list = element("dl", "shipment-dates");
  const dateElement = (date) => {
    const time = element("time", "", prettyDate(date));
    time.dateTime = date;
    return time;
  };
  for (const [label, date, end] of entries) {
    const line = element("div");
    const value = element("dd");
    value.append(dateElement(date));
    if (end && end !== date) value.append(" – ", dateElement(end));
    line.append(element("dt", "", t(label)), value);
    list.append(line);
  }
  return list;
}

function shipmentRow({ parcel, quantity }, showQuantity) {
  const row = element("li", "shipment");
  const header = element("div", "shipment-head");
  header.append(element("span", `badge ${parcel.stage}`, t(parcel.stage)));
  if (showQuantity && quantity !== null)
    header.append(element("span", "shipment-quantity", pluralize(quantity, "unit", "units")));
  const consolidation = parcel.groupId
    ? `${t("consolidate")} #${parcel.groupId}` : t(parcel.individual ? "individual" : "unassigned");
  row.append(header, element("span", "consolidation", consolidation));
  if (parcel.tracking) row.append(guideButton(parcel.tracking));
  const details = [parcel.carrier, !parcel.groupId && parcel.prealert ? t("prealert") : ""].filter(Boolean);
  if (details.length) row.append(element("span", "shipment-meta", details.join(" · ")));
  const dates = shipmentDates(parcel);
  if (dates) row.append(dates);
  return row;
}

function articleCard(article) {
  const card = element("article", "card");
  const cover = element("div", "product-photo");
  cover.append(article.image ? photo(article) : element("span", "placeholder", t("noPhoto")));
  if (article.quantity !== null)
    cover.append(element("span", "unit-count", pluralize(article.quantity, "unit", "units")));

  const body = element("div", "card-body");
  body.append(element("h3", "", displayTitle(article)));
  const shipmentCount = article.shipments.length;
  const visibleCount = article.visibleShipments.length;
  if (shipmentCount > 1) {
    const total = pluralize(shipmentCount, "shipment", "shipments");
    const count = visibleCount === shipmentCount ? total : `${visibleCount} ${t("of")} ${total}`;
    body.append(element("p", "shipment-count", count));
  }
  const rows = element("ul", "shipments");
  rows.append(...article.visibleShipments.map((shipment) => shipmentRow(shipment, shipmentCount > 1)));
  body.append(rows);
  card.append(cover, body);
  return card;
}

function renderArticles() {
  const visible = matchingArticles(articles, {
    search: $("search").value, filter, groupId: groupFilter, locale: locale(),
  });
  $("shown").textContent = pluralize(visible.length, "item", "items");
  $("articles").replaceChildren(...(visible.length ? visible.map(articleCard) :
    [element("p", "empty", t("noResults"))]));
}

function renderFilters() {
  $("filters").replaceChildren(...Object.entries(filterLabels).map(([name, label]) => {
    const button = element("button", "tab", t(label));
    button.type = "button";
    button.setAttribute("aria-pressed", String(filter === name));
    button.addEventListener("click", () => {
      filter = name;
      for (const item of $("filters").children) item.setAttribute("aria-pressed", String(item === button));
      renderArticles();
    });
    return button;
  }));
  $("clear-group").hidden = !groupFilter;
  $("clear-group").textContent = groupFilter ? `#${groupFilter} ×` : "";
  renderGroups();
  renderArticles();
}

function render() {
  if (groupFilter !== null && !snapshot.groups.some((group) => group.id === groupFilter)) {
    groupFilter = null;
  }
  articles = shipmentArticles(snapshot.packages);
  $("checked").textContent = `${t("checked")} · ${prettyDate(snapshot.checkedAt, true)} CR`;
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
    const changed = data.checkedAt !== snapshot?.checkedAt || JSON.stringify(data) !== JSON.stringify(snapshot);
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
$("search").addEventListener("input", renderArticles);
$("clear-group").addEventListener("click", () => {
  groupFilter = null;
  renderFilters();
});
setInterval(() => { if (!document.hidden) refresh(); }, 60_000);
setLanguage();
