import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { Miniflare, convertV4MiniflareOptions } from "miniflare";
import { digest, passwordHash } from "../backend/worker.mjs";
import { entityPackageOverview } from "../backend/package-overview-data.mjs";
import { matchingArticles, shipmentArticles } from "../public/paquetes/articles.js";

test("article cards retain the individual shipments for split and mixed orders", () => {
  const part = { asin: "B012345678", title: "Linear rail", localTitle: "Guía lineal", quantity: 1 };
  const distinctPart = { ...part, asin: "B012345679" };
  const shipments = [
    { tracking: "TEST11", groupId: "11", stage: "transit", items: [part, distinctPart] },
    { tracking: "TEST12", groupId: "12", stage: "miami", items: [
      { ...part, quantity: 2, image: "/photo" }, part,
    ] },
    { tracking: null, groupId: null, stage: "waiting", items: [
      { title: part.title, quantity: null },
    ] },
  ];
  const articles = shipmentArticles(shipments);
  assert.equal(articles.length, 3);
  const [rail, variant, unidentified] = articles;
  assert.equal(rail.image, "/photo");
  assert.equal(rail.quantity, 4);
  assert.deepEqual(rail.shipments.map(({ parcel, quantity }) => [parcel.tracking, quantity]),
    [["TEST11", 1], ["TEST12", 3]]);
  assert.equal(variant.shipments[0].parcel.tracking, "TEST11");
  assert.equal(unidentified.quantity, null);

  const find = (options) => matchingArticles(articles, { filter: "all", search: "", locale: "es-CR", ...options });
  const [received] = find({ search: "guia lineal", groupId: "12", filter: "received" });
  assert.equal(received.shipments.length, 2);
  assert.deepEqual(received.visibleShipments.map(({ parcel }) => parcel.tracking), ["TEST12"]);
  assert.deepEqual(find({ search: "TEST11" }).map(({ asin }) => asin), [part.asin, distinctPart.asin]);
  assert.equal(find({ search: "TEST11", groupId: "12" }).length, 0);
  assert.equal(find({ groupId: "12", filter: "pending" }).length, 0);
  assert.equal(find({ filter: "waiting" }).length, 1);
});

test("article filters separate Miami intake, readiness in Costa Rica and final delivery", () => {
  const item = { asin: "B012345678", title: "Linear rail", quantity: 1 };
  const shipments = [
    { tracking: "TEST-AMAZON", groupId: "11", stage: "amazon_delivered", items: [item] },
    { tracking: "TEST-MIAMI", groupId: "11", stage: "miami", items: [item] },
    { tracking: "TEST-READY", groupId: "11", stage: "costa_rica", items: [item] },
    { tracking: "TEST-SENT", groupId: "11", stage: "dispatched", items: [item] },
    { tracking: "TEST-DELIVERED", groupId: "12", stage: "delivered", items: [item] },
  ];
  const articles = shipmentArticles(shipments);
  const visibleGuides = (filter, groupId) =>
    matchingArticles(articles, { filter, groupId, search: "", locale: "es-CR" })
      .flatMap(({ visibleShipments }) => visibleShipments.map(({ parcel }) => parcel.tracking));

  assert.equal(articles.length, 1);
  assert.deepEqual(visibleGuides("pending"), ["TEST-AMAZON"]);
  assert.deepEqual(visibleGuides("miami"), ["TEST-MIAMI"]);
  assert.deepEqual(visibleGuides("costa_rica", "11"), ["TEST-READY"]);
  assert.deepEqual(visibleGuides("dispatched", "11"), ["TEST-SENT"]);
  assert.deepEqual(visibleGuides("delivered"), ["TEST-DELIVERED"]);
  assert.deepEqual(visibleGuides("delivered", "11"), []);
});

test("the package snapshot uses Speedy's current status for a previously received guide", async (t) => {
  const directory = await mkdtemp(path.join(tmpdir(), "package-overview-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const checkedAt = "2026-12-06T08:00:00.000Z";
  const receiptStatusCheckedAt = "2026-12-08T12:00:00.000Z";
  const statusByGuide = {
    TESTMIAMI: "Recibido", TESTCR: "Costa Rica", TESTENCR: " En Costa Rica ",
    TESTSENT: " Enviado ", TESTDELIVERED: "Entregado",
  };
  const tracker = {
    lastReview: { status: "completed", checkedAt },
    group: { reference: "11", verifiedMembers: Object.keys(statusByGuide), maximumPackages: 10 },
    consolidationPolicy: { additionalGroups: {} },
    packages: Object.entries(statusByGuide).map(([tracking, receiptStatusText]) => ({
      tracking, checkedAt, nextAction: "closed", label: "Test item",
      speedy: { receipt: "speedy_received", groupId: "11", groupMembershipVerified: true,
        receiptStatusText, receiptStatusCheckedAt },
    })),
  };
  const catalog = path.join(directory, "catalog.json");
  await Promise.all([
    writeFile(catalog, JSON.stringify({ groups: [] })),
    writeFile(path.join(directory, "entity-v2-amazon-speedy-state.json"), JSON.stringify(tracker)),
  ]);

  const snapshot = await entityPackageOverview(directory, catalog);
  assert.deepEqual(snapshot.packages.map(({ stage }) => stage), ["miami", "costa_rica", "costa_rica", "dispatched", "delivered"]);
  assert.ok(snapshot.packages.every((parcel) => parcel.checkedAt === receiptStatusCheckedAt));
  assert.equal(snapshot.groups[0].received, 5);
  assert.equal(snapshot.checkedAt, checkedAt);
});

test("package overview rejects public reads and keeps its session separate from owner access", async (t) => {
  const password = "package-test-fixture";
  const salt = "a".repeat(64);
  const key = "b".repeat(64);
  const ingest = "ingestion-test-fixture";
  const site = "https://livinginacat.world";
  const mf = new Miniflare(convertV4MiniflareOptions({
    modules: ["worker", "model"].map((name) => ({ type: "ESModule", path: path.resolve(`backend/${name}.mjs`) })),
    compatibilityDate: "2026-10-26",
    d1Databases: ["DB"],
    bindings: {
      PACKAGE_OVERVIEW_AUTH: JSON.stringify({ salt, hash: await passwordHash(password, salt), key }),
      INGEST_TOKEN_HASH: await digest(ingest),
    },
    ratelimits: { LOGIN_RATE: { simple: { limit: 40, period: 60 }, namespace_id: "63840" } },
  }));
  t.after(() => mf.dispose());
  const db = await mf.getD1Database("DB");
  const schema = await readFile("backend/migrations/0004_entity_package_overview.sql", "utf8");
  await db.prepare(schema).run();
  const request = (route, { method = "GET", bearer, origin, body } = {}) =>
    mf.dispatchFetch(`https://admin.test${route}`, {
      method,
      headers: {
        ...(origin && { Origin: origin }),
        ...(bearer && { Authorization: `Bearer ${bearer}` }),
        ...(body && { "Content-Type": "application/json" }),
      },
      ...(body && { body: JSON.stringify(body) }),
    });
  const login = "/api/package-overview/session";
  const data = "/api/package-overview/data";
  const load = "/api/ingest/package-overview";
  const fixture = {
    checkedAt: "2026-12-06T08:00:00.000Z",
    groups: [{ id: "11", assigned: 1, maximum: 10, received: 1, assignable: true }],
    packages: [{
      tracking: "TEST123", groupId: "11", stage: "dispatched", prealert: true,
      items: [
        { asin: "B012345678", title: "Test item", quantity: 1, image: "https://m.media-amazon.com/images/I/test+photo.jpg" },
        { title: "Legacy item", quantity: null },
      ],
    }],
  };
  const publish = (body, bearer = ingest) => request(load, { method: "POST", body, bearer });
  assert.equal((await request(data)).status, 403);
  const gated = await request(data, { origin: site });
  assert.equal(gated.status, 401);
  assert.equal(gated.headers.get("Access-Control-Allow-Origin"), site);
  assert.equal(gated.headers.get("Cache-Control"), "no-store");
  assert.equal((await request(login, {
    method: "POST", origin: "https://example.test", body: { password },
  })).status, 403);
  assert.equal((await request(login, {
    method: "POST", origin: site, body: { password: "incorrect" },
  })).status, 401);
  const preflight = await request(data, { origin: site, method: "OPTIONS" });
  assert.equal(preflight.status, 204);
  assert.match(preflight.headers.get("Access-Control-Allow-Headers"), /Authorization/i);
  assert.equal((await publish(fixture, "")).status, 401);
  assert.equal((await publish(fixture)).status, 200);
  assert.equal((await publish({ ...fixture, packages: [...fixture.packages, ...fixture.packages] })).status, 400);
  const stale = await publish({ ...fixture, checkedAt: "2026-12-05T08:00:00Z", packages: [] });
  assert.equal((await stale.json()).updated, false);
  const response = await request(login, { method: "POST", origin: site, body: { password } });
  assert.equal(response.status, 200);
  const { token } = await response.json();
  const authorized = await request(data, { origin: site, bearer: token });
  assert.equal(authorized.status, 200);
  const [parcel] = (await authorized.json()).packages;
  assert.equal(parcel.tracking, "TEST123");
  assert.equal(parcel.stage, "dispatched");
  assert.equal(parcel.items[0].asin, fixture.packages[0].items[0].asin);
  assert.equal(parcel.items[0].image, fixture.packages[0].items[0].image);
  assert.equal(parcel.items[1].asin, null);
  assert.equal((await request(data, { origin: site, bearer: token.replace(/.$/, (c) => c === "a" ? "b" : "a") })).status, 401);
  assert.equal((await request("/api/snapshot", { bearer: token })).status, 401);
  assert.equal((await publish(fixture, token)).status, 401);
});
