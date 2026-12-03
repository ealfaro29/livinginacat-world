import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";
import { taskControls } from "./site/ui/task-controls.js";
import { readinessDisplay } from "./site/ui/readiness.js";
const pollSource = (await readFile(new URL("./site/ui/visible-poll.js", import.meta.url), "utf8")).replaceAll("export ", "");
import { homePage, tasksPage } from "../edge/views.mjs";

const importControls = 'import { taskControls } from "./task-controls.js";';
const settle = () => new Promise(resolve => setImmediate(resolve));
async function page(name, lang = "es", startIdle = false) {
  const source = (await readFile(new URL("./site/ui/" + name + ".js", import.meta.url), "utf8")).replace(importControls, "").replace('import { readinessDisplay } from "./readiness.js";', "").replace('import { conservativePoll } from "./visible-poll.js?v=conservative-1";', "");
  class Element {
    value = ""; textContent = ""; children = []; dataset = {}; events = {}; classList = {toggle() {}};
    addEventListener(type, fn) { this.events[type] = fn; }
    fire(type, event = {}) { return this.events[type]?.(event); }
    replaceChildren(...nodes) { this.children = nodes; }
    append(...nodes) { this.children.push(...nodes); }
    setAttribute() {}
    querySelectorAll() { return []; }
  }
  const nodes = new Map();
  const el = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  const document = { documentElement: {lang}, hidden: false, getElementById: el, querySelectorAll: () => [],
    addEventListener() {}, createElement: () => new Element() };
  const queued = {id: 18, state: "queued", title: "Pending task"};
  const machine = {
    current: {id: 7, title: "First task", control: "running"}, action: "tap", last: null, queue: [queued], ready: true,
    hardware: {arm: true, camera: true, bridge: true},
  };
  if (startIdle === "paused") machine.current.control = "paused";
  else if (startIdle) {
    machine.current = null;
    machine.action = null;
    queued.run_at = Math.floor(Date.now()/1000)+3600;
  }
  const api = {offline: false, conflict: "", delay: null};
  const reads = [], writes = [];
  let poll;
  async function fetch(path, options = {}) {
    if (api.offline) throw Error("device_offline");
    if (options.method !== "POST") {
      if (path === "/api/media") return Response.json({media: []});
      reads.push(path);
      if (api.delay) { const old = api.delay; api.delay = null; return old; }
      return Response.json(machine);
    }
    assert.equal(path, "/entity/api/tasks");
    const body = JSON.parse(options.body);
    writes.push(body);
    if (api.conflict) return Response.json({error: api.conflict}, {status: 409});
    assert.equal(body.id, machine.current.id);
    machine.current.control = {pause: "pausing", resume: "running", stop: "stopping"}[body.action];
    return Response.json(machine);
  }
  vm.runInNewContext(pollSource + "\n" + source, {AbortController,document, taskControls, readinessDisplay, fetch, crypto, Intl, window: {addEventListener() {}},
    sessionStorage: {getItem: () => null, setItem() {}},
    clearTimeout() {}, setTimeout: fn => {poll = fn;}});
  await settle();
  return {machine, api, reads, writes, el, poll: () => poll(), hasTimer: () => typeof poll === "function"};
}

test("both pages include visible controls for the current task in Spanish and English", () => {
  for (const [lang, label, stop] of [["es", "Pausar tarea", "Detener tarea"], ["en", "Pause task", "Stop task"]]) {
    const dashboard = homePage(lang), queue = tasksPage(lang);
    for (const html of [dashboard, queue]) {
      assert.match(html, /id="current-task-controls"/);
      assert.ok(html.includes('id="task-pause" class="small" type="button" disabled>' + label));
      assert.ok(html.includes('id="task-stop" class="small stop-task" type="button" disabled>' + stop));
    }
    assert.ok(dashboard.indexOf('id="current-task-controls"') < dashboard.indexOf('class="operator-tools"'));
    assert.ok(queue.indexOf('id="current-task-controls"') < queue.indexOf('id="composer"'));
  }
});

for (const name of ["portal", "tasks"]) {
  test(name + " controls target the displayed task through pause, resume and stop without changing the queue", async () => {
    const p = await page(name), pause = p.el("task-pause"), stop = p.el("task-stop");
    const state = p.el("task-control-state");
    assert.deepEqual(p.reads, [name === "portal" ? "/entity/state" : "/entity/api/tasks"]);
    assert.equal(p.el("task-control-title").textContent, "First task");
    assert.equal(pause.disabled, false); assert.equal(stop.disabled, false);
    await Promise.all([pause.fire("click"), pause.fire("click")]);
    assert.deepEqual(p.writes, [{id: 7, action: "pause"}]);
    assert.match(state.textContent, /gesto en curso para pausar/);
    assert.equal(pause.disabled, true); assert.equal(stop.disabled, false);
    p.machine.current.control = "paused"; p.machine.action = null; await p.poll();
    assert.equal(pause.textContent, "Reanudar tarea");
    await pause.fire("click");
    assert.equal(pause.textContent, "Pausar tarea");
    p.machine.action = "swipe"; await stop.fire("click");
    assert.deepEqual(p.writes.slice(1), [{id: 7, action: "resume"}, {id: 7, action: "stop"}]);
    assert.match(state.textContent, /gesto en curso para detener/);
    assert.equal(pause.disabled, true); assert.equal(stop.disabled, true);
    p.machine.last = {...p.machine.current, state: "cancelled", result: "@operator_stopped"};
    p.machine.current = null; p.machine.action = null; await p.poll();
    assert.equal(state.textContent, "Alfonsito está en reposo.");
    assert.equal(stop.disabled, true); assert.equal(p.machine.queue[0].id, 18);
    if (name === "tasks") assert.equal(p.el("last-task").children[0].children[1].textContent, "Detenida por el operador");
  });

  test(name + " ignores stale presses, recovers 409 and disables controls for old or offline installations", async () => {
    const p = await page(name, "en"), pause = p.el("task-pause"), stop = p.el("task-stop");
    pause.fire("pointerdown");
    p.machine.current = {id: 8, title: "New task", control: "running"}; await p.poll();
    await pause.fire("click");
    assert.deepEqual(p.writes, []); assert.match(p.el("task-control-feedback").textContent, /task changed/);
    p.api.conflict = "task_changed";
    p.machine.current = {id: 9, title: "Latest task", control: "running"};
    await stop.fire("click");
    assert.deepEqual(p.writes, [{id:8, action:"stop"}]);
    assert.equal(p.el("task-control-title").textContent, "Latest task");
    assert.match(p.el("task-control-feedback").textContent, /task changed/);
    delete p.machine.current.control; await p.poll();
    assert.equal(pause.disabled, true); assert.equal(stop.disabled, true);
    assert.match(p.el("task-control-state").textContent, /unavailable/);
    p.api.offline = true; await p.poll(); await stop.fire("click");
    assert.equal(p.writes.length, 1); assert.equal(p.el("task-control-state").textContent, "Offline");
  });

  test(name + " discards a poll started before the control mutation", async () => {
    const p = await page(name);
    let release; const stale = Response.json(structuredClone(p.machine));
    p.api.delay = new Promise(resolve => { release = resolve; });
    const polling = p.poll();
    await p.el("task-pause").fire("click");
    release(stale); await polling;
    assert.equal(p.el("task-pause").disabled, true);
    assert.match(p.el("task-control-state").textContent, /para pausar/);
  });
}

test("dashboard and queue polls update readiness even when the active task and queue are unchanged", async () => {
  for (const name of ["portal","tasks"]) {
    const p = await page(name, "en");
    p.machine.readiness = {ready:false,reason:"reference_unconfirmed"};
    await p.poll();
    assert.match(p.el("task-connection").textContent, /reference position/);
    assert.equal(p.el("readiness-setup").hidden,false);
    p.machine.readiness = {ready:true,reason:"ready"}; await p.poll();
    assert.equal(p.el("task-connection").textContent, "Ready for tasks");
    assert.equal(p.el("readiness-setup").hidden,true);
    p.api.offline = true; await p.poll();
    assert.equal(p.el("task-readiness").dataset.reason, "offline");
  }
});

test("the last result distinguishes completed work from an unverified return and retains earlier results", async () => {
  for (const [lang, done, failed, verification, legacy, status] of [
    ["es", "Objetivo cumplido", "Objetivo sin confirmar", "Tarea fallida · No se pudo confirmar el regreso a Inicio.", "Alfonsito no pudo confirmar el resultado.", "Fallida"],
    ["en", "Goal completed", "Goal unconfirmed", "Task failed · The return to the Home Screen could not be verified.", "Alfonsito could not verify the result.", "Failed"],
  ]) {
    const p = await page("tasks", lang);
    p.machine.current = null;
    p.machine.last = {id: 7, title: "Publicación", state: "failed"};
    async function result(code) {
      p.machine.last.result = code;
      await p.poll();
      return p.el("last-task").children[0].children.map(row => row.textContent);
    }
    const original = "Instagram · @cuenta\nPublicación 27";
    assert.deepEqual(await result("@home_unconfirmed_done\n" + original), ["Publicación", done + " · " + original, verification]);
    assert.deepEqual(await result("@home_unconfirmed_failed\n@unconfirmed"), ["Publicación", failed + " · " + legacy, verification]);
    assert.deepEqual(await result("@home_unconfirmed_failed"), ["Publicación", failed, verification]);
    assert.deepEqual(await result("@unconfirmed"), ["Publicación", status + " · " + legacy]);
    assert.deepEqual(await result(original), ["Publicación", status + " · " + original]);
    p.machine.current = {id: 15, title: "Otra tarea", control: "running"};
    p.machine.action = "entity_home_fast";
    await p.poll();
    assert.equal(p.el("task-control-action").textContent, lang === "es" ? "Volver a Inicio y verificar" : "Return to Home and verify");
  }
});

test("saved Instagram gestures show their action in both operator languages", async () => {
  for (const [lang, label] of [["es", "Abrir Nueva publicación en Instagram"], ["en", "Open New post in Instagram"]]) {
    const p = await page("portal", lang);
    p.machine.action = "entity_replay_profilegram";
    await p.poll();
    assert.equal(p.el("task-control-action").textContent, lang === "es" ? "Abrir perfil de Instagram con gestos guardados" : "Open Instagram profile with saved gestures");
    p.machine.action = "entity_replay_instagram_post";
    await p.poll();
    assert.equal(p.el("task-control-action").textContent, label);
  }
});

for (const name of ["portal", "tasks"]) {
  test(name + " stays asleep with only a future scheduled job, leaving that job untouched", async () => {
    const p = await page(name, "en", true);
    assert.deepEqual(p.reads, [name === "portal" ? "/entity/state" : "/entity/api/tasks"]);
    assert.equal(p.hasTimer(), false);
    assert.equal(p.el("task-stop").disabled, true);
    assert.equal(p.el("current-task-controls").children[0].children[0].textContent, "Wake Alfonsito");
    assert.equal(p.machine.queue.length, 1);
    const button = p.el("current-task-controls").children[0].children[0];
    await button.fire("click");
    assert.equal(p.reads.length, 2);
    assert.equal(p.hasTimer(), true);
    assert.deepEqual(p.writes, []);
  });
}

for (const name of ["portal", "tasks"]) {
  test(name + " resumes live reads after a paused task is explicitly resumed from sleep", async () => {
    const p = await page(name, "en", "paused");
    assert.equal(p.hasTimer(), false);
    assert.equal(p.el("task-pause").textContent, "Resume task");
    await p.el("task-pause").fire("click");
    assert.equal(p.machine.current.control, "running");
    assert.equal(p.hasTimer(), true);
    assert.deepEqual(p.writes, [{id:7,action:"resume"}]);
    assert.equal(p.reads.length, 1, "the authenticated mutation snapshot does not require a redundant GET");
  });
}
