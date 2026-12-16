import fs from "node:fs/promises";
import path from "node:path";

const read = async (filename) => JSON.parse(await fs.readFile(filename, "utf8"));

function stage(row) {
  const status = row.speedy?.receiptStatusText?.trim().toLowerCase();
  if (status === "entregado") return "delivered";
  if (status === "enviado") return "dispatched";
  if (status === "costa rica" || status === "en costa rica") return "costa_rica";
  if (row.speedy?.receipt === "speedy_received") return "miami";
  if (row.amazonStage === "delivered_by_amazon") return "amazon_delivered";
  return row.tracking ? "transit" : "waiting";
}

const weekdays = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const months = ["January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December"];
const dayString = (date) => date.toISOString().slice(0, 10);
function estimatedDate(row) {
  if (!row.checkedAt || !row.amazonStatusText) return row.speedy?.prealert?.expectedArrivalDate ?? null;
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date(row.checkedAt));
  const local = Object.fromEntries(parts.map(({ type, value }) => [type, Number(value)]));
  const observed = new Date(Date.UTC(local.year, local.month - 1, local.day));
  const estimate = row.amazonStatusText.match(/^(?:Now expected|Arriving)(?:\s+by)?\s+(.+)$/i)?.[1]?.trim();
  if (!estimate) return row.speedy?.prealert?.expectedArrivalDate ?? null;
  let offset = -1;
  if (/^today\b/i.test(estimate)) offset = 0;
  if (/^tomorrow\b/i.test(estimate)) offset = 1;
  const weekday = weekdays.findIndex((name) => new RegExp(`^${name}\\b`, "i").test(estimate));
  if (weekday >= 0) offset = (weekday - observed.getUTCDay() + 7) % 7;
  if (offset >= 0) {
    observed.setUTCDate(observed.getUTCDate() + offset);
    return dayString(observed);
  }
  const exact = estimate.match(new RegExp(`^(${months.join("|")}) (\\d{1,2})$`, "i"));
  if (exact) {
    const month = months.findIndex((name) => name.toLowerCase() === exact[1].toLowerCase());
    const date = new Date(Date.UTC(local.year + Number(month < local.month - 1), month, Number(exact[2])));
    if (date.getUTCMonth() === month) return dayString(date);
  }
  return row.speedy?.prealert?.expectedArrivalDate ?? null;
}

export async function entityPackageOverview(privateDir, catalogPath) {
  const [state, catalog, photos] = await Promise.all([
    read(path.join(privateDir, "entity-v2-amazon-speedy-state.json")),
    read(catalogPath),
    read(path.join(privateDir, "entity-v2-package-photos.json")).catch((error) => {
      if (error.code !== "ENOENT") throw error;
      return { imagesByAsin: {} };
    }),
  ]);
  const review = state.lastReview;
  const checkedAt = review.status === "completed" ? review.checkedAt :
    [review.amazonCheckedAt, review.speedyCheckedAt, review.lastCompletedReview].filter(Boolean).sort().at(-1) ??
      review.checkedAt;
  const catalogItems = new Map(catalog.groups.flatMap((group) => group.items.map((item) => [item.id, item])));
  const groups = [state.group, state.additionalGroup, ...Object.values(state.consolidationPolicy.additionalGroups)]
    .filter(Boolean);
  const confirmedIds = new Set(groups.map((group) => String(group.reference)));
  const packages = state.packages
    .filter((row) => row.tracking || row.amazonOrderActive || row.nextAction !== "closed")
    .map((row) => {
      const prealert = row.speedy?.prealert;
      const declared = new Map((prealert?.items || []).map((item) => [item.asin, item.description]));
      const observed = row.itemsObserved || Object.entries(row.quantitiesObserved || {})
        .map(([asin, quantity]) => ({ asin, quantity, title: catalogItems.get(asin)?.en || row.label }));
      const items = (observed.length ? observed : [{ title: row.label, quantity: null }]).map((item) => ({
        asin: item.asin || null,
        title: item.title,
        localTitle: declared.get(item.asin) || catalogItems.get(item.asin)?.es || "",
        quantity: item.quantity,
        image: item.image || photos.imagesByAsin[item.asin] || null,
      }));
      const groupId = String(row.speedy?.groupId ?? "");
      const currentStage = stage(row);
      return {
        tracking: row.tracking, carrier: row.carrier, stage: currentStage,
        groupId: row.speedy?.groupMembershipVerified && confirmedIds.has(groupId) ? groupId : null,
        estimate: ["waiting", "transit"].includes(currentStage) ? estimatedDate(row) : null,
        checkedAt: row.speedy?.receiptStatusCheckedAt ?? row.checkedAt ?? checkedAt,
        prealert: row.speedy?.exactPrealertCount === 1,
        items,
      };
    });
  return {
    checkedAt,
    packages,
    groups: groups.map((group) => ({
      id: String(group.reference), maximum: group.maximumPackages, assigned: group.verifiedMembers.length,
      received: packages.filter((parcel) => parcel.groupId === String(group.reference) &&
        ["miami", "costa_rica", "dispatched", "delivered"].includes(parcel.stage)).length,
      assignable: group.assignableVerified === true,
    })).reverse(),
  };
}
