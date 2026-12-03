import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = (await readFile(new URL("./site/ui/visible-poll.js", import.meta.url),"utf8")).replaceAll("export ", "");
test("hiding aborts the foreground read and timers and resuming rejects late state", async () => {
  const docEvents = {}, windowEvents = {}, timers = new Map(), reads = [];
  const document = {hidden:false, addEventListener:(k,v)=>{docEvents[k]=v;}};
  const window = {addEventListener:(k,v)=>{windowEvents[k]=v;}};
  const context = { AbortController, document, window,
    setTimeout(fn) {const id=Symbol();timers.set(id,fn);return id;},
    clearTimeout(id) {timers.delete(id);},
    read(signal) {return new Promise(resolve=>reads.push({signal,resolve}));},
  };
  vm.runInNewContext(source + "\nvisiblePoll(document,window,read,5000)", context);
  assert.equal(reads.length, 1);
  document.hidden = true; docEvents.visibilitychange(); windowEvents.online();
  assert.equal(reads.length, 1);
  assert.equal(reads[0].signal.aborted, true);
  assert.equal(timers.size, 0);
  document.hidden = false; docEvents.visibilitychange(); windowEvents.pageshow();
  assert.equal(reads.length, 2);
  reads[0].resolve(); await new Promise(resolve=>setImmediate(resolve));
  assert.equal(timers.size, 0);
  reads[1].resolve(); await new Promise(resolve=>setImmediate(resolve));
  assert.equal(timers.size, 1);
  windowEvents.pagehide(); windowEvents.online();
  assert.equal(timers.size, 0);
  assert.equal(reads.length, 2);
  windowEvents.pageshow();
  assert.equal(reads.length, 3);
});

const settle = () => new Promise(resolve => setImmediate(resolve));

async function conservativeHarness(lang = "es", initial = "idle") {
  const docEvents = {}, winEvents = {}, timers = new Map(), reads = [], wakeEvents = [];
  let now = 0, mode = initial, online = true, running = false, hold;
  function node() { return {children:[], handlers:{},
    append(...children) { this.children.push(...children); },
    setAttribute() {},
    addEventListener(k,fn) { this.handlers[k] = fn; } }; }
  const host = node();
  const listen = events => (k,fn) => (events[k] ??= []).push(fn);
  const fire = (events,k) => { for (const fn of events[k] ?? []) fn(); };
  const document = {hidden:false, documentElement:{lang}, addEventListener:listen(docEvents),
    getElementById: id => id === "current-task-controls" ? host : null, createElement:node};
  const window = {addEventListener:listen(winEvents)};
  const context = {AbortController,document,window,Date:{now:()=>now}, interval:3000,
    active: () => running, available: () => online, onWake: () => wakeEvents.push(now),
    async read(signal) {
      reads.push(now);
      if (hold) await hold;
      if (signal.aborted) return;
      online = mode !== "offline"; running = mode === "active";
    },
    setTimeout(fn,ms) {const id=Symbol(); timers.set(id,{fn,at:now+ms}); return id;},
    clearTimeout(id) {timers.delete(id);},
  };
  vm.runInNewContext(source + "\nconservativePoll(document,window,read,{interval,active,available,onWake})", context);
  await settle();
  return {reads, button:host.children[0].children[0], status:host.children[0].children[1], wakeEvents, timers,
    mode(value) {mode = value;}, hold(value) {hold=value;},
    async advance(ms) {
      const end = now + ms;
      for (;;) {
        const next = [...timers].sort((a,b) => a[1].at - b[1].at)[0];
        if (!next || next[1].at > end) break;
        timers.delete(next[0]); now = next[1].at; next[1].fn(); await settle();
      }
      now = end;
    },
    async hidden(value) {document.hidden = value; fire(docEvents,"visibilitychange"); await settle();},
    async fire(type) {fire(winEvents,type); await settle();},
  };
}

test("idle screen has no next network request; wake is read-only and expires after 30s", async () => {
  const h = await conservativeHarness();
  assert.equal(h.button.textContent, "Despertar Alfonsito");
  assert.match(h.button.title, /No mueve/);
  assert.equal(h.status.textContent, "Actualizaciones en pausa.");
  await h.advance(300000);
  assert.deepEqual(h.reads,[0]);
  await h.button.handlers.click(); await h.advance(30000);
  assert.deepEqual(h.wakeEvents,[300000]);
  assert.deepEqual(h.reads.slice(1),Array.from({length:11}, (_,i) => 300000 + 3000*i));
  assert.equal(h.timers.size,0);
  await h.fire("focus");
  await h.advance(300000);
  assert.equal(h.reads.length,12);
});

test("actual task keeps controls live; hidden tab aborts and a finished task stops timers", async () => {
  const h = await conservativeHarness("en","active");
  assert.equal(h.button.textContent,"Wake Alfonsito");
  await h.advance(6000);
  assert.deepEqual(h.reads,[0,3000,6000]);
  let release;
  h.hold(new Promise(resolve=>{release=resolve;}));
  await h.advance(3000); await h.hidden(true);
  h.mode("idle"); h.hold(undefined); release(); await settle();
  assert.equal(h.timers.size,0);
  await h.advance(60000); assert.equal(h.reads.length,4);
  await h.hidden(false); assert.equal(h.reads.length,5); assert.equal(h.timers.size,0);
  await h.fire("pagehide"); await h.fire("pageshow");
  assert.equal(h.reads.length,6); assert.equal(h.timers.size,0);
});

test("one offline check does not keep retrying; explicit wake or network return can recover", async () => {
  const h = await conservativeHarness("es","offline");
  await h.button.handlers.click();
  await h.advance(60000);
  assert.equal(h.reads.length,2);
  assert.equal(h.timers.size,0);
  h.mode("idle"); await h.fire("online");
  assert.equal(h.reads.length,3);
  assert.equal(h.timers.size,0);
});
