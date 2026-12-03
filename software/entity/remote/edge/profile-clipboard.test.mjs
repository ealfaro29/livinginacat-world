import assert from "node:assert/strict";
import test from "node:test";
import worker from "./worker.mjs";

const endpoint = "https://entity.livinginacat.world/iphone/portapapeles/usuario";
const cookie = "__Host-entity_session=" + "a".repeat(64);
const tasks = "/entity/api/tasks";
const action = "/entity/api/phone/action";
const current = {id:104, state:"running", control:"running", title:"Abrí @Test.user_09 en Instagram", instructions:null};

function fixture(scope = "phone") {
  const f = {calls:[], current:{...current}, action:{id:104, kind:"instagram_profile", username:"Test.user_09"}};
  const env = {
    RELAY_KEY: "relay",
    SESSIONS: {prepare: () => ({bind: () => ({first: () => scope && {scope}})})},
    ALFONSITO: {async fetch(url, options) {
      const path = new URL(url).pathname;
      f.calls.push(path);
      assert.deepEqual(options.headers, {"X-Entity-Relay":"relay"});
      if (path === f.errorPath) return new Response("Private upstream detail", {status:500});
      if (path === tasks) return Response.json({current:f.current, queue:[current], last:current, secret:"private"});
      if (path === action) return Response.json({action:f.action});
      throw new Error("unexpected path");
    }},
  };
  f.get = (headers = {}, method = "GET") => worker.fetch(new Request(endpoint, {
    method, headers:{Cookie:cookie, ...headers},
  }), env);
  return f;
}

test("profile clipboard serves only the two public fields for an active manual ES or EN request", async () => {
  for (const scope of ["phone", "operator"]) {
    for (const title of ["Abrí @Test.user_09 en Instagram", "Abre el perfil de @Test.user_09 en Instagram.", "Open @Test.user_09 on Instagram!"]) {
      const f = fixture(scope);
      f.current.title = title;
      const res = await f.get();
      assert.equal(res.status, 200);
      assert.equal(res.headers.get("cache-control"), "private, no-store");
      assert.deepEqual(await res.json(), {task_id:104, username:"Test.user_09"});
      assert.deepEqual(f.calls, [tasks]);
    }
  }
});

test("web profiles use the verified argument on the Pi and reject paused, replaced or unrelated actions", async () => {
  const f = fixture();
  f.current.instructions = "Open @Test.user_09 on Instagram and read the bio";
  f.current.title = "Open @wrong_handle on Instagram";
  const res = await f.get();
  assert.deepEqual(await res.json(), {task_id:104, username:"Test.user_09"});
  assert.deepEqual(f.calls, [tasks, action]);
  for (const state of [null, {...f.action, id:105}, {kind:"instagram_search", id:104, query:"private"}]) {
    f.action = state;
    const changed = await f.get();
    assert.equal(changed.status, 204);
    assert.equal(await changed.text(), "");
  }
  f.action = {kind:"instagram_profile", id:104, username:"invalid/private"};
  assert.equal((await f.get()).status, 503);
});

test("an idle, controlled or invalid manual task never returns text from the queue or history", async () => {
  const f = fixture();
  for (const row of [null, {...current,control:"paused"}, {...current,control:"stopping"}, {...current,state:"done"},
    ...["Open @a on Instagram and open @b","Don't open @x on Instagram","Open B on Instagram",
      "Abrí @instagram en YouTube","Open @foo/bar on Instagram","Open @foo on Instagram\n",
      "Open @test. on Instagram","Open @" + "a".repeat(31) + " on Instagram"]
      .map(title => ({...current,title}))]) {
    f.current = row;
    const res = await f.get();
    assert.equal(res.status, 204);
    assert.equal(await res.text(), "");
    assert.equal(res.headers.get("cache-control"), "private, no-store");
  }
  for (const row of [{...current,id:"104"}, {...current,id:0}, {...current,instructions:undefined}]) {
    f.current = row;
    assert.equal((await f.get()).status, 503);
  }
  assert.ok(f.calls.every(path => path === tasks));
});

test("requires a valid session, rejects cross-site requests, and hides upstream failures", async () => {
  for (const [scope,headers,method,status] of [[null,{},"GET",401], ["unknown",{},"GET",403],
    ["phone",{Origin:"https://example.com"},"GET",403], ["operator",{"Sec-Fetch-Site":"cross-site"},"GET",403],
    ["phone",{Origin:new URL(endpoint).origin},"POST",405], ["operator",{},"HEAD",405]]) {
    const f = fixture(scope);
    assert.equal((await f.get(headers,method)).status, status);
    assert.deepEqual(f.calls, []);
  }
  for (const path of [tasks,action]) {
    const f = fixture();
    f.current.instructions = "Private instruction";
    f.errorPath = path;
    const res = await f.get();
    assert.equal(res.status, 503);
    assert.deepEqual(await res.json(), {error:"device_unavailable"});
    assert.equal(res.headers.get("cache-control"), "private, no-store");
  }
});
