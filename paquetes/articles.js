export const receivedStages = new Set(["miami", "costa_rica", "dispatched", "delivered"]);

const stageOrder = ["amazon_delivered", "transit", "waiting", "miami", "costa_rica", "dispatched", "delivered"];
const simplify = (value) => value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

function compareShipments(a, b) {
  return stageOrder.indexOf(a.parcel.stage) - stageOrder.indexOf(b.parcel.stage) ||
    (a.parcel.estimate || "9999").localeCompare(b.parcel.estimate || "9999");
}

export function shipmentArticles(packages) {
  const articles = new Map();
  for (const { items, ...parcel } of packages) {
    for (const item of items) {
      // Older snapshots may lack an ASIN. Keep those lines individually identified.
      const key = item.asin || Symbol();
      let article = articles.get(key);
      if (!article) {
        article = { ...item, shipments: [] };
        articles.set(key, article);
      }
      article.image ||= item.image;
      article.localTitle ||= item.localTitle;

      const last = article.shipments.at(-1);
      if (last?.parcel === parcel) {
        last.quantity = last.quantity !== null && item.quantity !== null ? last.quantity + item.quantity : null;
      } else {
        article.shipments.push({ parcel, quantity: item.quantity });
      }
    }
  }
  return [...articles.values()].map((article) => ({
    ...article,
    quantity: article.shipments.every(({ quantity }) => quantity !== null)
      ? article.shipments.reduce((total, { quantity }) => total + quantity, 0) : null,
    shipments: article.shipments.sort(compareShipments),
  }));
}

export function matchesShipmentStage(stage, filter) {
  if (filter === "pending") return !receivedStages.has(stage);
  if (filter === "received") return receivedStages.has(stage);
  return filter === "all" || filter === stage;
}

export function matchingArticles(articles, { search, filter, groupId, locale }) {
  const query = simplify(search.trim());
  return articles.flatMap((article) => {
    const productMatch = !query || simplify([article.title, article.localTitle, article.asin].join(" ")).includes(query);
    const visibleShipments = article.shipments.filter(({ parcel }) => {
      const matchesStage = matchesShipmentStage(parcel.stage, filter);
      const matchesSearch = productMatch ||
        simplify([parcel.tracking, parcel.groupId && `#${parcel.groupId}`, parcel.carrier].join(" ")).includes(query);
      return matchesStage && matchesSearch && (!groupId || parcel.groupId === groupId);
    });
    return visibleShipments.length ? [{ ...article, visibleShipments }] : [];
  }).sort((a, b) => compareShipments(a.visibleShipments[0], b.visibleShipments[0]) ||
    (a.localTitle || a.title).localeCompare(b.localTitle || b.title, locale));
}
