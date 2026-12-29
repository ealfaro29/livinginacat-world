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
const monthAndDay = new RegExp(`^(${months.join("|")}) (\\d{1,2})(?:,? (\\d{4}))?$`, "i");
const localDay = (timeZone) => new Intl.DateTimeFormat("en-CA", {
  timeZone, year: "numeric", month: "2-digit", day: "2-digit",
});
const miamiDay = localDay("America/New_York");
const costaRicaDay = localDay("America/Costa_Rica");
const dayString = (date) => date.toISOString().slice(0, 10);

function calendarDay(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && dayString(date) === value ? value : null;
}

function dayOfObservation(instant, format = costaRicaDay) {
  if (typeof instant !== "string") return null;
  if (calendarDay(instant)) return instant;
  if (!calendarDay(instant.slice(0, 10)) || !/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(instant)) return null;
  const date = new Date(instant);
  if (!Number.isFinite(date.getTime())) return null;
  const { year, month, day } = Object.fromEntries(format.formatToParts(date).map(({ type, value }) => [type, value]));
  return `${year}-${month}-${day}`;
}

function labeledDay(label, observedDay, past = false) {
  if (!label || !observedDay) return null;
  const observed = new Date(`${observedDay}T00:00:00Z`);
  const lower = label.toLowerCase();
  const weekday = weekdays.findIndex((name) => name.toLowerCase() === lower);
  const relative = ["yesterday", "today", "tomorrow"].indexOf(lower);
  if (weekday >= 0 || relative >= 0) {
    const offset = relative >= 0 ? relative - 1 : (past
      ? -((observed.getUTCDay() - weekday + 7) % 7)
      : (weekday - observed.getUTCDay() + 7) % 7);
    if (past && offset > 0) return null;
    observed.setUTCDate(observed.getUTCDate() + offset);
    return dayString(observed);
  }

  const explicit = label.match(monthAndDay);
  if (!explicit) return null;
  const [, name, date, explicitYear] = explicit;
  const month = months.findIndex((value) => value.toLowerCase() === name.toLowerCase());
  let year = Number(explicitYear) || observed.getUTCFullYear();
  const sameYear = `${year}-${String(month + 1).padStart(2, "0")}-${date.padStart(2, "0")}`;
  if (past && !explicitYear && sameYear > observedDay) year--;
  if (!past && !explicitYear && month < observed.getUTCMonth()) year++;
  const answer = calendarDay(`${year}${sameYear.slice(4)}`);
  return past && answer > observedDay ? null : answer;
}

function estimatedWindow(row) {
  const observed = dayOfObservation(row.checkedAt, miamiDay);
  const label = row.amazonStatusText?.match(/^(?:Now expected|(?:Now )?Arriving)(?:\s+(?:by|between))?\s+(.+)$/i)?.[1];
  const [start, end] = label?.trim().split(/\s+(?:[-–—]|to|and)\s+/i) ?? [];
  const estimate = labeledDay(start, observed);
  const estimateEnd = end && labeledDay(end, estimate);
  if (estimate && (!end || (estimateEnd && estimateEnd >= estimate)))
    return { estimate, estimateEnd: estimateEnd > estimate ? estimateEnd : null };
  return { estimate: calendarDay(row.speedy?.prealert?.expectedArrivalDate), estimateEnd: null };
}

function amazonDeliveryDay(row) {
  if (row.amazonStage !== "delivered_by_amazon") return null;
  const recorded = calendarDay(row.amazonDeliveryDate);
  if (recorded) return recorded;
  const observed = dayOfObservation(row.checkedAt, miamiDay);
  for (const text of [row.amazonStatusText, row.amazonStatusObservedText]) {
    const label = text?.match(/^Delivered(?:\s+on)?\s+(.+)$/i)?.[1]?.trim();
    const date = labeledDay(label, observed, true);
    if (date) return date;
  }
  return null;
}

function earliestObservedDay(...timestamps) {
  return timestamps.map((value) => dayOfObservation(value)).filter(Boolean).sort()[0] ?? null;
}

function shipmentDates(row, individual) {
  const speedy = row.speedy || {};
  const prealert = speedy.prealert;
  const status = speedy.receiptStatusText?.trim().toLowerCase();
  const firstSeen = speedy.receiptStatusFirstSeenAt || {};
  const dates = {
    prealerted: speedy.exactPrealertCount === 1
      ? dayOfObservation(row.prealertCreatedAt ?? (prealert?.verifiedAt && prealert.saveAttemptedAt))
      : null,
    prealertArrival: individual && speedy.exactPrealertCount === 1 && prealert?.arrivalDateConfirmedInListAt
      ? calendarDay(prealert.expectedArrivalDate) : null,
    amazonDelivered: amazonDeliveryDay(row),
    speedyReceived: speedy.receipt === "speedy_received" ? dayOfObservation(speedy.receiptConfirmedAt) : null,
    costaRica: earliestObservedDay(firstSeen.costa_rica, speedy.costaRicaStatusEvidence?.checkedAt,
      speedy.costaRicaLookup?.exactCount === 1 ? speedy.costaRicaLookup.checkedAt : null,
      status === "en costa rica" || status === "costa rica" ? speedy.receiptStatusCheckedAt : null),
    dispatched: earliestObservedDay(firstSeen.dispatched, status === "enviado" ? speedy.receiptStatusCheckedAt : null),
    delivered: earliestObservedDay(firstSeen.delivered, speedy.finalDeliveryVerifiedAt,
      status === "entregado" ? speedy.receiptStatusCheckedAt : null),
  };
  return Object.fromEntries(Object.entries(dates).filter(([, value]) => value));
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
  const routineCheckedAt = review.status === "completed" ? review.checkedAt :
    [review.amazonCheckedAt, review.speedyCheckedAt, review.lastCompletedReview].filter(Boolean).sort().at(-1) ??
      review.checkedAt;
  const checkedAt = [routineCheckedAt, review.lastManualSpeedyReview?.checkedAt].filter(Boolean).sort().at(-1);
  const catalogItems = new Map(catalog.groups.flatMap((group) => group.items.map((item) => [item.id, item])));
  const policy = state.consolidationPolicy;
  const groups = [state.group, state.additionalGroup, ...Object.values(policy.additionalGroups)].filter(Boolean);
  const confirmedIds = new Set(groups.map((group) => String(group.reference)));
  const individualTrackings = new Set(policy.individualTrackings);
  const rows = [...state.packages];
  const tracked = new Set(rows.map((row) => row.tracking));
  for (const group of groups) {
    for (const [tracking, record] of Object.entries(group.externalMembers ?? {})) {
      if (!individualTrackings.has(tracking) || tracked.has(tracking) || !record.item) continue;
      rows.push({
        tracking, carrier: record.carrier, checkedAt: record.checkedAt ?? record.itemCheckedAt,
        speedy: record, itemsObserved: [{ title: record.item, quantity: record.quantity ?? null }],
      });
      tracked.add(tracking);
    }
  }
  const packages = rows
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
      const individual = individualTrackings.has(row.tracking);
      return {
        tracking: row.tracking, carrier: row.carrier, stage: currentStage, individual,
        groupId: !individual && row.speedy?.groupMembershipVerified && confirmedIds.has(groupId) ? groupId : null,
        ...(["waiting", "transit"].includes(currentStage)
          ? estimatedWindow(row)
          : { estimate: null, estimateEnd: null }),
        dates: shipmentDates(row, individual),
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
