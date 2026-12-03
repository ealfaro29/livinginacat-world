import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import worker from "./worker.mjs";
import pages from "../pages/site/_worker.js";

const base = "https://entity.livinginacat.world";
const cookie = "__Host-entity_session=" + "a".repeat(64);
const read = "/entity/api/phone/action";
const launch = "/iphone/acciones/safari?task=85";
const instagramLaunch = "/iphone/acciones/instagram?task=85";
const target = "https://example.org/Mi%20página?q=a+b&x=%26#mañana";

function fixture(scope = "phone") {
  const f = { action: {id:85,kind:"safari",url:target}, calls:[] };
  const env = {
    RELAY_KEY: "test-relay",
    SESSIONS: {prepare: () => ({bind: () => ({first: () => ({scope})})})},
    ALFONSITO: {async fetch(url, options) {
      const path = new URL(url).pathname;
      f.calls.push(path);
      assert.equal(options.headers.Cookie, undefined);
      if (path === read) return Response.json({action:f.action}, {status:f.upstreamStatus || 200});
      if (path === "/iphone" || path === "/jugar") return new Response(await readFile(
        new URL("../../src/entity/static/setup/bridge.html", import.meta.url), "utf8"
      ), {headers:{"Content-Type":"text/html"}});
      throw new Error("unexpected path");
    }},
  };
  f.get = (path, headers = {Cookie:cookie}) => worker.fetch(new Request(base + path, {headers}), env);
  return f;
}

test("phone and operator can open the private action board and install the shortcut in either language", async () => {
  for (const scope of ["phone","operator"]) {
    const f = fixture(scope);
    for (const [lang,title,button,setup] of [["es","Acciones","Abrir URL en Safari","Descargar Entity Safari"],["en","Actions","Open URL in Safari","Download Entity Safari"]]) {
      const result = await f.get("/iphone/acciones?lang=" + lang);
      assert.equal(result.status, 200);
      assert.equal(result.headers.get("cache-control"), "private, no-store");
      const html = await result.text();
      assert.ok(html.includes("<h1>" + title + "</h1>"));
      assert.ok(html.includes(button));
      assert.ok(html.includes('id="phone-open-copied-link" href="shortcuts://run-shortcut?name=Entity%20Safari&amp;input=clipboard">'+(lang==="es"?"Abrir enlace copiado":"Open copied link")+"</a>"));
      assert.ok(html.includes(lang === "es" ? "Abrir perfil de Instagram" : "Open Instagram profile"));
      assert.ok(html.includes("phone-actions.js"));
      for (const item of ["Entity%20Screenshot","Entity%20Clipboard",'data-manual-path="/iphone/fotos"',"/atajos?lang=" + lang]) assert.ok(html.includes(item));
      assert.ok(!html.includes(target));
      const settings = await (await f.get("/atajos?lang=" + lang)).text();
      assert.ok(settings.includes('id="entity-instagram"'));
      assert.ok(settings.includes('href="/ui/entity-instagram.shortcut" download="Entity Instagram.shortcut"'));
      assert.ok(settings.includes(lang === "es" ? "Descargar Entity Instagram" : "Download Entity Instagram"));
      assert.ok(settings.includes('id="entity-safari"'));
      assert.ok(settings.includes('href="/ui/entity-safari.shortcut?v=https-default"'));
      assert.ok(settings.includes(setup));
    }
    assert.deepEqual(f.calls, []);
    assert.equal((await f.get("/iphone/acciones", {})).status, 303);
    assert.equal((await f.get(read, {})).status, 401);
    assert.equal((await f.get(launch, {})).status, 401);
    assert.equal((await f.get(instagramLaunch, {})).status, 401);
    assert.equal((await f.get("/entity/api/tasks", {Cookie:cookie})).status, scope === "phone" ? 403 : 503);
    assert.deepEqual((await (await f.get(read)).json()).action, f.action);
  }
});

test("only the active task may pass its exact private URL to the native shortcut after a tap", async () => {
  const f = fixture();
  const result = await f.get(launch);
  assert.equal(result.status, 303);
  assert.equal(result.headers.get("referrer-policy"), "no-referrer");
  const dest = new URL(result.headers.get("location"));
  assert.equal(dest.protocol, "shortcuts:");
  assert.equal(dest.host, "run-shortcut");
  assert.deepEqual(Object.fromEntries(dest.searchParams), {name:"Entity Safari",input:"text",text:target});
  assert.deepEqual(f.calls, [read]);
  assert.equal((await f.get(launch, {Cookie:cookie,"Sec-Fetch-Site":"cross-site"})).status, 403);
  assert.equal((await f.get(launch, {Cookie:cookie,Origin:"https://foreign.example"})).status, 403);
  assert.equal((await f.get("/iphone/acciones/safari?task=NaN")).status, 409);
  assert.deepEqual(f.calls, [read]);
  for (const stale of [null,{...f.action,id:41},{...f.action,kind:"clipboard"}]) {
    f.action = stale;
    const response = await f.get(launch + "&lang=en");
    assert.equal(response.status, 409);
    assert.equal(response.headers.get("location"), null);
    assert.match(await response.text(), /The URL is no longer ready/);
  }
  for (const url of ["shortcuts://run-shortcut", "https://user:pass@example.org", "https://%", "https://example.org/\ud800"]) {
    f.action = {id:85,kind:"safari",url};
    assert.equal((await f.get(launch)).status, 503);
  }
  f.upstreamStatus = 503;
  assert.equal((await f.get(launch)).status, 503);
});

test("the mounted bridge has an Actions entry in its normal toolbar and Pages forwards private routes to the gateway", async () => {
  const phone = fixture();
  const html = await (await phone.get("/iphone")).text();
  const toolbar = html.match(/<header class="bridge-toolbar">([\s\S]*?)<\/header>/)[1];
  for (const lang of ["es","en"]) assert.ok(toolbar.includes('href="/iphone/acciones?lang=' + lang + '"'));
  assert.ok(!(await (await phone.get("/jugar")).text()).includes("bridge-actions-entry"));
  const env = {ASSETS:{fetch:() => new Response("asset")}, OPERATOR:{fetch:() => new Response("gateway")}};
  for (const [path, type] of [["/ui/phone-actions.js","asset"],["/ui/phone-actions.css","asset"],["/ui/entity-safari.shortcut","asset"],["/ui/entity-instagram.shortcut","asset"],[instagramLaunch,"gateway"],[read,"gateway"],[launch,"gateway"],["/iphone/acciones","gateway"]]) {
    const asset = await pages.fetch(new Request(base + path), env);
    assert.equal(await asset.text(), type);
    if (path === "/ui/entity-instagram.shortcut") assert.equal(asset.headers.get("content-disposition"), 'attachment; filename="Entity Instagram.shortcut"');
  }
});

test("Instagram launches the running task’s username and rechecks scope, state and input on every tap", async () => {
  const f = fixture();
  f.action = {id:85,kind:"instagram_profile",username:"Test.user_09"};
  const ready = await f.get(instagramLaunch + "&username=foreign_user");
  assert.equal(ready.status, 303);
  assert.equal(ready.headers.get("cache-control"), "private, no-store");
  assert.equal(ready.headers.get("referrer-policy"), "no-referrer");
  const target = new URL(ready.headers.get("location"));
  assert.equal(target.origin, "null");
  assert.equal(target.protocol, "shortcuts:");
  assert.equal(target.host, "run-shortcut");
  assert.deepEqual(Object.fromEntries(target.searchParams), {name:"Entity Instagram",input:"text",text:"Test.user_09"});
  assert.equal((await f.get(instagramLaunch, {Cookie:cookie,Origin:"https://unrelated.example"})).status, 403);
  assert.equal((await f.get(instagramLaunch, {Cookie:cookie,"Sec-Fetch-Site":"cross-site"})).status, 403);
  assert.deepEqual(f.calls, [read]);
  assert.equal((await f.get(launch)).status, 409);
  for (const value of [null, {id:85,kind:"safari",url:"https://example.com/"}, {id:86,kind:"instagram_profile",username:"new_task"}]) {
    f.action = value;
    const stale = await f.get(instagramLaunch);
    assert.equal(stale.status, 409);
    assert.match(await stale.text(), /El perfil ya no está preparado/);
    assert.equal(stale.headers.get("location"), null);
  }
  for (const username of [undefined,123,"","@user","bad\n","abc&text=evil","name/../other","https://ig.me/","a".repeat(31)]) {
    f.action = {id:85,kind:"instagram_profile",username};
    const invalid = await f.get(instagramLaunch + "&lang=en");
    assert.equal(invalid.status, 503);
    assert.match(await invalid.text(), /Couldn’t check the username/);
    assert.equal(invalid.headers.get("location"), null);
  }
});

test("three signed search shortcuts preserve private Unicode text and share task/session revalidation", async () => {
  const f = fixture();
  const assets = {ASSETS:{fetch:() => new Response("asset")}, OPERATOR:{fetch:() => new Response("gateway")}};
  for (const app of ["Instagram","YouTube","X"]) {
    const slug = app.toLowerCase();
    const name = "Entity " + app + " Search";
    const asset = "/ui/entity-" + slug + "-search.shortcut";
    const path = "/iphone/acciones/" + slug + "-search?task=85";
    const query = "#música 🐈 & @x /? %25 +tag";
    const action = {id:85,kind:slug+"_search",query};
    f.action = action;
    for (const lang of ["es","en"]) {
      const settings = await (await f.get("/atajos?lang="+lang)).text();
      assert.ok(settings.includes('id="entity-'+slug+'-search"'));
      assert.ok(settings.includes('href="'+asset+'" download="'+name+'.shortcut"'));
      assert.ok(settings.includes((lang === "es" ? "Descargar " : "Download ") + name));
      const html = await (await f.get("/iphone/acciones?lang="+lang)).text();
      assert.ok(html.includes((lang === "es" ? "Buscar en " : "Search ")+app));
      assert.ok(!html.includes(query));
    }
    for (const method of ["GET","HEAD"]) {
      const file=await pages.fetch(new Request(base+asset,{method}),assets);
      assert.equal(file.headers.get("content-disposition"),'attachment; filename="'+name+'.shortcut"');
    }
    assert.equal((await f.get(path, {})).status,401);
    assert.equal((await f.get(path,{Cookie:cookie,"Sec-Fetch-Site":"cross-site"})).status,403);
    for (const q of [query, "  " + query + "  ", "🥑".repeat(200)]) {
      f.action = {...action,query:q};
      const ready = await f.get(path+"&query=foreign-text");
      assert.equal(ready.status,303);
      assert.equal(ready.headers.get("referrer-policy"),"no-referrer");
      const dest = new URL(ready.headers.get("location"));
      assert.equal(dest.protocol,"shortcuts:");
      assert.deepEqual(Object.fromEntries(dest.searchParams),{name,input:"text",text:q.trim()});
    }
    for (const q of ["", "  ", "a\0b", "\tterm", "a\x7fb", "a\x85b", "\ud800", "🥑".repeat(201), null, 12]) {
      f.action = {...action,query:q};
      const invalid = await f.get(path);
      assert.equal(invalid.status,503);
      assert.equal(invalid.headers.get("location"), null);
    }
    f.action = {id:85,kind:slug+"_search",source:"clipboard"};
    const clipboard = await f.get(path+"&source=text&query=malicious");
    assert.equal(clipboard.status,303);
    assert.deepEqual(Object.fromEntries(new URL(clipboard.headers.get("location")).searchParams),{name});
    for (const value of [{...f.action,query:"other"},{...f.action,query:null},{...f.action,source:"other"},{...f.action,source:null},{...f.action,url:"https://example.org"}]) {
      f.action = value;
      const invalid = await f.get(path);
      assert.equal(invalid.status,503);
      assert.equal(invalid.headers.get("location"),null);
    }
    for (const value of [null,{...action,id:1},{...action,kind:"instagram_profile"}]) {
      f.action = value;
      assert.equal((await f.get(path)).status,409);
    }
  }
});
