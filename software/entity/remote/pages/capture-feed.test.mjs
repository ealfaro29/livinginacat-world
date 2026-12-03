import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import vm from "node:vm";
import test from "node:test";
import { cameraPage, homePage } from "../edge/views.mjs";

const source = await readFile(new URL("./site/ui/capture-feed.js", import.meta.url), "utf8");
const base = 1760000000;
const idle = { id: "a".repeat(32), kind: "idle", started_at: base, ended_at: null, captured_at: null,
  image_url: null, task_title: "", action: "" };
const action = { ...idle, id: "b".repeat(32), kind: "action", started_at: base + 70, captured_at: base + 71,
  task_title: "Prueba", action: "tap" };
action.image_url = "/entity/api/camera/feed/" + action.id + ".jpg";

async function openFeed(entries, lang = "es") {
  class Element {
    children = [];
    dataset = {};
    hidden = false;
    textContent = "";
    events = {};
    loads = 0;
    addEventListener(type, callback) { this.events[type] = callback; }
    append(...nodes) { for (const node of nodes) this.insertBefore(node, null); }
    insertBefore(node, before) {
      node.remove();
      const index = before ? this.children.indexOf(before) : this.children.length;
      this.children.splice(index, 0, node);
      node.parent = this;
    }
    remove() {
      if (this.parent) this.parent.children.splice(this.parent.children.indexOf(this), 1);
      this.parent = null;
    }
    removeAttribute(name) { delete this[name]; }
    set src(value) { this.url = value; this.loads++; }
  }
  const list = new Element(), status = new Element(), order = new Element(), older = new Element();
  order.value = "newest";
  const nodes = {"capture-order": order, "captures-list": list, "captures-status": status, "captures-older": older};
  const visibility = {}, lifecycle = {};
  const document = { documentElement: {lang}, hidden: false, getElementById: id => nodes[id],
    createElement: () => new Element(), addEventListener: (k,v) => { visibility[k] = v; } };
  const clock = { ms: 0, now: base + 60 };
  const intervals = new Map(), requests = [];
  const api = { entries, status: 200, next_before: null, previousPage: [] };
  vm.runInNewContext(source, { document, window: {addEventListener:(k,v)=>{ lifecycle[k]=v; }}, Intl, AbortController,
    performance: {now: () => clock.ms}, setTimeout, clearTimeout,
    setInterval: (fn, ms) => { intervals.set(ms, fn); return ms; },
    clearInterval: ms => intervals.delete(ms),
    fetch: async path => {
      requests.push(path);
      const previous = path.includes("?before=");
      return Response.json({ entries: previous ? api.previousPage : api.entries, now: clock.now,
        next_before: previous ? null : api.next_before }, {status: api.status});
    },
  });
  await new Promise(resolve => setImmediate(resolve));
  return { api, list, status, order, older, requests, clock, document, intervals, visibility, lifecycle, tick: intervals.get(1000), refresh: lifecycle["entity:refresh-captures"] };
}

test("dashboard and camera history use the shared feed in both languages", () => {
  for (const lang of ["en", "es"]) {
    for (const page of [homePage(lang), cameraPage(lang)]) {
      assert.ok(page.includes('src="/ui/capture-feed.js"'));
      assert.ok(page.includes('id="capture-order"'));
      assert.ok(page.indexOf('id="capture-feed"') < page.indexOf('id="operator-settings"'));
      assert.doesNotMatch(page, /view-camera|refresh-frame|live-image/);
    }
  }
});

test("camera feed clears background timers and resumes exactly once", async () => {
  const p = await openFeed([]);
  assert.equal(p.requests.length, 1);
  assert.equal(p.intervals.size, 1);
  assert.equal(p.intervals.has(5000), false);
  await p.refresh();
  assert.equal(p.requests.length, 2);
  p.document.hidden = true;
  p.visibility.visibilitychange();
  p.lifecycle.online();
  assert.equal(p.intervals.size, 0);
  assert.equal(p.requests.length, 2);
  p.document.hidden = false;
  p.visibility.visibilitychange();
  p.lifecycle.pageshow();
  assert.equal(p.intervals.size, 1);
  assert.equal(p.requests.length, 3);
  p.lifecycle.pagehide();
  assert.equal(p.intervals.size, 0);
});

test("idle duration runs locally, freezes when the task starts and retains its photo", async () => {
  const entry = {...idle, captured_at: base + 2, image_url: "/entity/api/camera/feed/" + idle.id + ".jpg"};
  const f = await openFeed([entry]);
  const row = f.list.children[0];
  const elapsed = row.children[1].children[3];
  const image = row.children[0].children[1].children[0];
  assert.equal(elapsed.textContent, "Duración · 1 min 0 s");
  f.clock.ms += 2000; f.tick();
  assert.equal(elapsed.textContent, "Duración · 1 min 2 s");
  assert.equal(f.requests.length, 1);
  f.api.entries = [action, {...entry, ended_at: base + 70}];
  f.clock.now = base + 72;
  await f.refresh();
  assert.equal(f.list.children[1], row);
  assert.equal(row.children[1].children[0].textContent, "Reposo finalizado");
  assert.equal(elapsed.textContent, "Duración · 1 min 10 s");
  f.clock.ms += 35000; f.tick(); await f.refresh();
  assert.equal(elapsed.textContent, "Duración · 1 min 10 s");
  assert.equal(image.loads, 1);
  assert.equal(f.list.children[0].children[1].children[0].textContent, "Prueba");
  assert.equal(f.list.children[0].children[1].children[1].textContent, "Acción · Toque");
  assert.ok(f.requests.every(path => path === "/entity/api/camera/feed"));
});

test("the history shows each action photo independently, skips actions without photos and changes chronological direction", async () => {
  const later = {...action, id: "c".repeat(32), captured_at: action.captured_at + 2};
  later.image_url = "/entity/api/camera/feed/" + later.id + ".jpg";
  const f = await openFeed([later, {...action, id: "d", action: "send_to_clipboard", image_url: null}, action]);
  assert.equal(f.list.children.length, 2);
  const [newer, older] = f.list.children;
  for (const card of [newer, older]) {
    assert.equal(card.children[1].children[0].textContent, "Prueba");
    assert.equal(card.children[1].children[1].textContent, "Acción · Toque");
  }
  assert.equal(newer.children[1].children[2].dateTime, new Date(later.captured_at * 1000).toISOString());
  f.order.value = "oldest";
  f.order.events.change();
  assert.equal(f.list.children[0], older);
  assert.equal(f.list.children[1], newer);
  assert.equal(f.requests.length, 1);
});

test("Home and Instagram snapshots keep the task title and identify the action in both languages", async () => {
  for (const [lang, tool, label] of [
    ["es", "entity_home_fast", "Acción · Volver a Inicio y verificar"],
    ["en", "entity_home_fast", "Action · Return to Home and verify"],
    ["es", "entity_replay_profilegram", "Acción · Abrir perfil de Instagram con gestos guardados"],
    ["en", "entity_replay_profilegram", "Action · Open Instagram profile with saved gestures"],
    ["es", "entity_replay_instagram_post", "Acción · Abrir Nueva publicación en Instagram"],
    ["en", "entity_replay_instagram_post", "Action · Open New post in Instagram"],
  ]) {
    const f = await openFeed([{...action, action: tool}], lang);
    const caption = f.list.children[0].children[1];
    assert.equal(caption.children[0].textContent, "Prueba");
    assert.equal(caption.children[1].textContent, label);
  }
});

test("the feed handles the pending idle photo, goes offline and recovers", async () => {
  const f = await openFeed([], "en");
  assert.equal(f.status.textContent, "No snapshots yet.");
  f.api.entries = [idle];
  await f.refresh();
  assert.equal(f.list.children.length, 1);
  const row = f.list.children[0], picture = row.children[0];
  assert.equal(picture.children[0].textContent, "Waiting for snapshot…");
  const captured = {...idle, image_url: "/entity/api/camera/feed/" + idle.id + ".jpg", captured_at: base + 2};
  f.api.entries = [captured];
  await f.refresh();
  assert.equal(row, f.list.children[0]);
  const image = picture.children[1].children[0];
  assert.equal(image.loading, "lazy");
  assert.equal(image.url, captured.image_url + "?at=" + captured.captured_at);
  f.api.status = 503; await f.refresh();
  assert.match(f.status.textContent, /Offline/);
  assert.equal(f.list.children[0], row);
  f.api.status = 200; await f.refresh();
  assert.equal(f.status.textContent, "");
  assert.equal(image.loads, 1);
  f.document.hidden = true;
  const before = f.requests.length;
  await f.refresh();
  assert.equal(f.requests.length, before);
});

test("earlier pages stay visible as new photos arrive during a task", async () => {
  const photo = (n) => {
    const id = n.toString(16).padStart(32, "0");
    return { ...action, id, image_url: "/entity/api/camera/feed/" + id + ".jpg", captured_at: base + n };
  };
  const f = await openFeed([photo(5), photo(4)]);
  f.api.next_before = "page-4";
  f.api.previousPage = [photo(3), photo(2)];
  await f.refresh();
  assert.equal(f.older.hidden, false);
  await f.older.events.click();
  assert.equal(f.list.children.length, 4);
  assert.equal(f.older.hidden, true);
  f.api.entries = [photo(6), photo(5)];
  f.api.next_before = "page-5";
  await f.refresh();
  assert.equal(f.list.children.length, 5);
  assert.equal(f.older.hidden, true);
  assert.equal(f.list.children[4].children[1].children[2].dateTime, new Date((base + 2) * 1000).toISOString());
});

test("settings read controls on open and take a single framing photo only on an explicit click", async () => {
  const source = await readFile(new URL("./site/ui/camera.js", import.meta.url), "utf8");
  const flush = () => new Promise(resolve => setImmediate(resolve));
  for (const [pathname, search] of [["/", ""], ["/camara", ""], ["/camara", "?calibrate=1"]]) {
    const nodes = new Map(), timers = new Map(), requests = [];
    const documentEvents = {}, windowEvents = {};
    class Element {
      open = false;
      events = {};
      hidden = true;
      children = [];
      classes = new Set();
      classList = {
        toggle: (name, on) => on ? this.classes.add(name) : this.classes.delete(name),
        remove: name => this.classes.delete(name),
      };
      addEventListener(event, callback) { this.events[event] = callback; }
      set id(value) { nodes.set(value, this); }
      setAttribute() {}
      removeAttribute(name) { delete this[name]; }
      append(...children) { this.children.push(...children); }
      replaceChildren(...children) { this.children = children; }
      get childElementCount() { return this.children.length; }
    }
    const node = id => {
      if (pathname === "/" && ["calibration-photo", "calibration-capture", "grid"].includes(id)) return null;
      if (!nodes.has(id)) nodes.set(id, new Element());
      return nodes.get(id);
    };
    let brightness = 2, frameFailure = false;
    const document = { documentElement: {lang: "en"}, hidden: false, getElementById: node,
      createElement: () => new Element(), addEventListener: (event, fn) => { documentEvents[event] = fn; } };
    vm.runInNewContext(source, {document, window: {addEventListener: (event, fn) => { windowEvents[event] = fn; }},
      location: {pathname, search}, URL, URLSearchParams, AbortController,
      setTimeout(fn, ms) { const id = Symbol(); timers.set(id, {fn, ms}); return id; },
      clearTimeout: id => timers.delete(id),
      fetch: async (path, options) => {
        requests.push([path, options.method || "GET"]);
        if (path.endsWith("preview")) {
          if (frameFailure) return Response.json({error: "camera_offline"}, {status: 409});
          return new Response("JPEG", {headers: {"Content-Type": "image/jpeg"}});
        }
        if (options.method === "POST") {
          const change = JSON.parse(options.body);
          assert.deepEqual(change, {device: "cam", control: "brightness", previous: 2, value: 3});
          brightness = change.value;
        }
        return Response.json({device: "cam", controls: {brightness: {value: brightness, min: 1, max: 5, step: 1}}});
      },
    });
    const options = "/entity/api/camera/options";
    const photos = () => requests.filter(([path]) => path === "/entity/api/camera/preview").length;
    const settings = node("camera-settings");
    await flush();
    if (!search) {
      assert.deepEqual(requests, []);
      documentEvents.visibilitychange(); windowEvents.pageshow({persisted: true});
      assert.deepEqual(requests, []);
      settings.open = true;
    }
    settings.events.toggle(); await flush();
    assert.deepEqual(requests, [[options, "GET"]]);
    const range = node("setting-brightness");
    range.value = "3"; await range.events.change();
    assert.deepEqual(requests, [[options, "GET"], [options, "POST"]]);
    assert.equal(node("value-brightness").textContent, 3);

    if (pathname === "/camara") {
      const capture = node("calibration-capture"), photo = node("calibration-photo");
      frameFailure = true;
      await capture.events.click();
      assert.equal(photos(), 1);
      assert.equal(node("calibration-status").textContent, "The camera is disconnected.");
      assert.equal(photo.hidden, true);
      assert.equal(timers.size, 0);

      frameFailure = false;
      const reading = capture.events.click();
      await capture.events.click(); await reading;
      assert.equal(photos(), 2);
      assert.match(photo.src, /^blob:/);
      assert.equal(photo.hidden, false);
      assert.equal(node("grid-label").hidden, false);
      node("grid").checked = true; node("grid").events.change();
      assert.ok(node("picture").classes.has("grid"));
    }
    const count = photos();
    document.hidden = true; documentEvents.visibilitychange();
    document.hidden = false; documentEvents.visibilitychange(); await flush();
    windowEvents.pagehide(); windowEvents.pageshow({persisted: true}); await flush();
    settings.open = false; settings.events.toggle();
    const before = requests.length;
    documentEvents.visibilitychange();
    assert.equal(requests.length, before);
    assert.equal(photos(), count);
    assert.equal(timers.size, 0);
  }
});
