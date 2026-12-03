import assert from "node:assert/strict";
import { createHash, createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import test from "node:test";
import worker from "./worker.mjs";

const base = "https://entity.livinginacat.world";
const owner = "a".repeat(64);
const phone = "b".repeat(64);
const digest = value => createHash("sha256").update(value).digest("hex");

function fixture(t) {
  const db = new DatabaseSync(":memory:");
  t.after(() => db.close());
  db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf8"));
  // Existing deployments run the additive migration. It is safe to rerun.
  db.exec(readFileSync(new URL("./migrations/0003_media.sql", import.meta.url), "utf8"));
  const session = db.prepare("INSERT INTO sessions VALUES (?,?,?)");
  const now = Math.floor(Date.now() / 1000);
  session.run(digest(owner), now + 1000, "operator");
  session.run(digest(phone), now + 1000, "phone");
  const files = new Map();
  const env = {
    SHORTCUT_KEY: "local-media-test-only",
    SESSIONS: {
      prepare(sql) {
        return {
          bind(...values) {
            const statement = db.prepare(sql);
            return {
              first: async () => statement.get(...values),
              run: async () => statement.run(...values),
              all: async () => ({ results: statement.all(...values) }),
            };
          },
        };
      },
      batch(statements) {
        return Promise.all(statements.map(statement => statement.run()));
      },
    },
    ALFONSITO: { fetch: async () => new Response("<html><head></head><body></body></html>", {
      headers: { "Content-Type": "text/html" },
    }) },
    MEDIA: {
      async put(key, stream, options) {
        const data = Buffer.from(await new Response(stream).arrayBuffer());
        assert.deepEqual(options.onlyIf, { etagDoesNotMatch: "*" });
        if (digest(data) !== options.sha256) throw new Error("checksum");
        if (files.has(key)) return null;
        const record = {
          data, uploaded: new Date(), size: data.length,
          customMetadata: options.customMetadata, httpMetadata: options.httpMetadata,
        };
        files.set(key, record);
        return record;
      },
      async head(key) { return files.get(key) || null; },
      async get(key) {
        const record = files.get(key);
        return record ? { ...record, body: new Response(record.data).body } : null;
      },
    },
  };
  const fetch = (path, init = {}) => worker.fetch(new Request(base + path, init), env);
  const headers = (token, more = {}) => ({ Cookie: "__Host-entity_session=" + token, Origin: base, ...more });
  function upload(id, file, { mime = "image/png", name = "Publicación.png", token = owner, extra = {} } = {}) {
    return fetch("/api/media/" + id, {
      method: "POST", body: file,
      headers: headers(token, {
        "Content-Type": mime, "Content-Length": String(file.length),
        "X-Media-Name": encodeURIComponent(name), "X-Media-Sha256": digest(file),
        ...extra,
      }),
    });
  }
  const list = (who = owner) => fetch("/api/media", { headers: headers(who) });
  const inbox = () => fetch("/api/media/phone", { headers: headers(phone) });
  const action = (id, verb) => fetch("/api/media/" + id + "/" + verb, {
    method: "POST", headers: headers(owner),
  });
  const run = (verb, ticket, extra = {}) => fetch("/api/bridge/media/" + verb, {
    method: "POST", headers: { Authorization: "Bearer " + ticket, ...extra },
  });
  return { db, files, env, fetch, headers, upload, list, inbox, action, run };
}

function ticket(item) {
  const shortcut = new URL(item.shortcut);
  assert.equal(shortcut.protocol, "shortcuts:");
  assert.equal(shortcut.hostname, "run-shortcut");
  assert.equal(shortcut.searchParams.get("name"), "Entity Media");
  assert.equal(shortcut.searchParams.get("input"), "text");
  return shortcut.searchParams.get("text");
}

test("an operator uploads PNG and MP4 bytes and each trip requires an import and a Photos receipt", async t => {
  const f = fixture(t);
  const png = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const mp4 = Buffer.from("video payload");
  const first = "instagram_png";
  const second = "instagram_mp4";
  assert.equal((await f.upload(first, png)).status, 200);
  assert.equal((await f.upload(first, png)).status, 200);
  assert.equal((await f.upload(first, Buffer.from("wrong"))).status, 409);
  assert.equal((await f.upload(second, mp4, { mime: "video/mp4", name: "Reel.mp4" })).status, 200);
  const pending = (await (await f.inbox()).json()).media;
  assert.equal(pending.id, first);
  assert.equal(pending.name, "Publicación.png");
  assert.equal((await f.fetch("/iphone/fotos")).status, 303);
  for (const [who, lang, label] of [[phone, "es", "Guardar en Fotos"], [owner, "en", "Save to Photos"]]) {
    const direct = await f.fetch("/iphone/fotos?lang=" + lang, { headers: f.headers(who) });
    assert.equal(direct.status, 200);
    assert.equal(direct.headers.get("cache-control"), "private, no-store");
    const html = await direct.text();
    assert.ok(html.includes(label));
    assert.ok(html.includes(pending.name));
    assert.match(html, /shortcuts:\/\/run-shortcut\?name=Entity%20Media&amp;input=text/);
    const bridge = await f.fetch("/iphone", { headers: f.headers(who) });
    assert.match(await bridge.text(), /iphone-media\.js/);
  }
  const grant = ticket(pending);
  assert.equal((await f.run("saved", grant)).status, 409);
  const race = await Promise.all([f.run("import", grant), f.run("import", grant)]);
  assert.deepEqual(race.map(response => response.status).sort(), [200, 409]);
  const received = race.find(response => response.ok);
  assert.equal(received.headers.get("content-type"), "image/png");
  assert.equal(received.headers.get("cache-control"), "private, no-store");
  assert.deepEqual(Buffer.from(await received.arrayBuffer()), png);
  const importing = (await (await f.inbox()).json()).media;
  assert.equal(importing.state, "importing");
  assert.equal(importing.shortcut, undefined);
  assert.equal((await f.run("saved", grant)).status, 200);
  assert.equal((await f.run("saved", grant)).status, 200);
  assert.equal((await f.run("import", grant)).status, 409);
  const next = (await (await f.inbox()).json()).media;
  assert.equal(next.id, second);
  const video = await f.run("import", ticket(next));
  assert.match(video.headers.get("content-disposition"), /alfonsito\.mp4/);
  assert.deepEqual(Buffer.from(await video.arrayBuffer()), mp4);
  // The operator can clear the queue if iOS saved the video but lost its receipt.
  assert.equal((await f.action(second, "confirm")).status, 200);
  assert.equal((await (await f.inbox()).json()).media, null);
  assert.deepEqual((await (await f.list()).json()).media.map(item => item.state), ["saved", "saved"]);
});

test("media grants are scoped, expiring, and invalidated by an intentional retry", async t => {
  const f = fixture(t);
  const id = "bound_media";
  const png = Buffer.from("upload");
  assert.equal((await f.list(phone)).status, 403);
  assert.equal((await f.fetch("/api/media/phone", { headers: f.headers(owner) })).status, 200);
  assert.equal((await f.fetch("/api/media/phone")).status, 401);
  assert.equal((await f.upload(id, png, { token: phone })).status, 403);
  assert.equal((await f.upload(id, png, { mime: "text/html" })).status, 415);
  assert.equal((await f.upload(id, png, { extra: { "Content-Length": "90000001" } })).status, 413);
  assert.equal((await f.upload(id, png, { extra: { "X-Media-Sha256": "0".repeat(64) } })).status, 422);
  assert.equal((await f.upload(id, png)).status, 200);
  const grant = ticket((await (await f.inbox()).json()).media);
  for (const [language, instruction] of [["es-CR", "Guardar en Fotos"], ["en-US", "Save to Photos"]]) {
    const direct = await f.fetch("/api/bridge/media/import", {
      method: "POST", headers: { Authorization: "Bearer", "Accept-Language": language },
    });
    assert.equal(direct.status, 401);
    const problem = await direct.json();
    assert.equal(problem.error, "media_ticket_required");
    assert.ok(problem.message.includes(instruction));
  }
  const expired = id + ".0.1";
  const signature = createHmac("sha256", f.env.SHORTCUT_KEY).update("entity-media-v1:" + expired).digest("hex");
  assert.equal((await f.run("import", expired + "." + signature)).status, 401);
  assert.equal((await f.run("import", grant, { Origin: "https://example.com" })).status, 403);
  assert.equal((await f.run("import", grant.replace(id, "other_asset"))).status, 401);
  assert.equal((await f.fetch("/api/bridge/media/import", { method: "POST", headers: f.headers(phone) })).status, 401);
  assert.equal((await f.action(id, "confirm")).status, 409);
  await (await f.run("import", grant)).arrayBuffer();
  assert.equal((await f.action(id, "retry")).status, 200);
  assert.equal((await f.run("saved", grant)).status, 409);
  assert.equal((await f.run("import", grant)).status, 409);
  const replacement = ticket((await (await f.inbox()).json()).media);
  assert.notEqual(replacement, grant);
  assert.equal((await f.action(id, "remove")).status, 200);
  assert.equal((await f.run("import", replacement)).status, 409);
  assert.equal((await (await f.list()).json()).media.length, 0);
});

test("a task review can launch only the same still-active image or confirmed cleanup", async t => {
  const f=fixture(t);
  const fone = f.headers(phone);
  const first="older_image", second="task_attached";
  await f.upload(first,Buffer.from("older"),{name:"Wrong photo.png"});
  await f.upload(second,Buffer.from("private"),{name:"Exact photo.png"});
  let active = {id:73,kind:"publish_media",media_id:second};
  f.env.ALFONSITO.fetch = async (dest, options) => {
    assert.equal(new URL(dest).pathname,"/entity/api/phone/action");
    assert.equal(options.method,"GET");
    return Response.json({action:active});
  };
  const specific="/iphone/fotos?lang=en&task=73";
  const get = path => f.fetch(path,{headers:fone});
  const post = (path,additional={}) => f.fetch(path,{method:"POST",headers:{...fone,...additional}});
  const media=await get(specific);
  assert.equal(media.status,200);
  const html=await media.text();
  assert.match(html,/Exact photo.png/);
  assert.doesNotMatch(html,/Wrong photo|shortcuts:\/\//);
  assert.ok(html.includes('action="/iphone/fotos?lang=en&amp;task=73&amp;media=task_attached"'));
  assert.ok(html.includes('hreflang="es" href="/iphone/fotos?lang=es&amp;task=73"'));
  const tap=specific+"&media="+second;
  assert.equal((await post(specific+"&media="+first)).status,409);
  assert.equal((await post(tap,{Origin:"https://foreign.example"})).status,403);
  const launch=await post(tap);
  assert.equal(launch.status,303);
  assert.ok(ticket({shortcut:launch.headers.get("Location")}).startsWith(second+"."));
  active={...active,media_id:first};
  assert.equal((await post(tap)).status,409);
  active=null;
  assert.equal((await get(specific)).status,409);
  assert.equal((await post(tap)).status,409);
  assert.equal(new URL((await f.fetch(specific)).headers.get("location"),base).searchParams.get("next"),"/iphone/acciones");

  const cleanup="/iphone/limpiar?lang=es&task=73";
  active={id:73,kind:"clean_photos"};
  const review=await get(cleanup+"&confirm=1");
  assert.equal(review.status,200);
  assert.equal(review.headers.get("location"),null);
  const instructions=await review.text();
  assert.match(instructions,/Entity Clean Photos elimina todas las fotos y todos los videos/);
  assert.doesNotMatch(instructions,/shortcuts:\/\/run-shortcut|<script/i);
  assert.ok(instructions.includes('method="post" action="/iphone/limpiar?lang=es&amp;task=73"'));
  const foreign=await post(cleanup,{Origin:"https://foreign.example"});
  assert.equal(foreign.status,403);
  assert.equal(foreign.headers.get("location"),null);
  for(const other of [null,{id:74,kind:"clean_photos"},{id:73,kind:"publish_media",media_id:second}]){
    active=other;
    const stale=await post(cleanup);
    assert.equal(stale.status,409);
    assert.equal(stale.headers.get("location"),null);
  }
  active={id:73,kind:"clean_photos"};
  const cleanLaunch=await post(cleanup);
  assert.equal(cleanLaunch.status,303);
  assert.equal(cleanLaunch.headers.get("Location"),"shortcuts://run-shortcut?name=Entity%20Clean%20Photos");
});

test("a bound post reads only its own uploaded image and a native save receipt", async t => {
  const f = fixture(t);
  const id = "insta_photo_23";
  const otherId = "insta_photo_45";
  const data = Buffer.from("bound image");
  await f.upload(id, data);
  await f.upload(otherId, Buffer.from("other image"));
  let binding;
  f.env.ALFONSITO.fetch = async (_url, options) => {
    binding = JSON.parse(options.body).publication;
    return Response.json({queue: []});
  };
  const enqueue = fields => f.fetch("/entity/api/tasks", {
    method: "POST", headers: f.headers(owner, {"Content-Type":"application/json"}),
    body: JSON.stringify({action:"add", instructions:"Post this image on Instagram", request_id:"request01", ...fields}),
  });
  assert.equal((await enqueue({publication:{id}})).status, 400);
  assert.equal((await enqueue({media_id:"missing01"})).status, 409);
  assert.equal((await enqueue({media_id:id})).status, 200);
  assert.equal(binding.id, id);
  assert.equal(binding.waiting, true);
  const ref = (which, kind, token=binding.token) =>
    f.fetch("/api/bridge/publication/" + which + "/" + kind, {headers:{Authorization:"Bearer " + token}});
  assert.equal((await ref(otherId, "image")).status, 403);
  assert.equal((await ref(id, "state", "0".repeat(64))).status, 403);
  assert.equal(await (await ref(id, "image")).text(), data.toString());
  const state = async () => (await (await ref(id, "state")).json()).state;
  assert.equal(await state(), "waiting");
  const grant = ticket((await (await f.inbox()).json()).media);
  await f.run("import", grant);
  assert.equal(await state(), "importing");
  await f.action(id, "confirm");
  assert.equal(await state(), "unconfirmed");
  await f.run("saved", grant);
  assert.equal(await state(), "saved");
  assert.equal((await enqueue({media_id:id})).status, 200);
  assert.equal(binding.waiting, false);
});
