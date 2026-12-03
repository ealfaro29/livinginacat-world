import assert from "node:assert/strict";
import test from "node:test";
import vm from "node:vm";
import { readFile } from "node:fs/promises";
import edge from "../edge/worker.mjs";
import { referencePage } from "../edge/views.mjs";
const source = await readFile(new URL("./site/ui/reference.js", import.meta.url), "utf8");

function equipment(lang) {
  const pending = [], timers = new Map(), nodes = new Map();
  const document = {documentElement:{lang}, hidden:false, addEventListener(){}, getElementById(id){
    if (!nodes.has(id)) nodes.set(id, {addEventListener(event,handler){this[event] = handler;}});
    return nodes.get(id);
  }};
  let id = 0;
  vm.runInNewContext(source, {document,location:{replace(){}},AbortController,
    setTimeout(fn,ms){timers.set(++id,{fn,ms});return id;},clearTimeout(i){timers.delete(i);},
    fetch:(url, options) => new Promise(resolve => pending.push({url,options,resolve}))});
  const node = name => nodes.get("reference-" + name);
  return {pending,document,node, poll(){[...timers.values()].find(timer => timer.ms === 1500).fn();},
    async respond(value, status=200){ pending.at(-1).resolve(Response.json(value,{status})); await new Promise(resolve => setImmediate(resolve)); }};
}

test("startup status reads only until the operator confirms the displayed attempt", async () => {
  for (const lang of ["es","en"]) {
    const b = equipment(lang);
    const page = referencePage(lang);
    assert.ok(page.includes(lang === "es" ? "tope del fondo a la izquierda" : "rear-left mechanical stop"));
    assert.match(page,/id="reference-confirm" type="button" disabled/);
    assert.equal(b.pending[0].options.method, undefined);
    await b.respond({state:"needs_reference",attempt:"a1"});
    assert.equal(b.node("manual").hidden,false);
    b.node("confirm").click();
    b.node("confirm").click();
    assert.equal(b.pending.length,2);
    assert.equal(b.pending[1].url,"/entity/api/reference");
    assert.deepEqual(JSON.parse(b.pending[1].options.body), {action:"verify",at_rear_left:true,attempt:"a1"});
    await b.respond({state:"waiting_bridge",seed:"rear_left",attempt:"a1"});
    assert.equal(b.node("manual").hidden,true);
    b.poll();
    await b.respond({state:"checking",attempt:"a1"});
    assert.equal(b.node("confirm").disabled,true);
    b.poll();
    await b.respond({state:"ready",offset_mm:[1.5,0],residual_mm:0.7});
    assert.equal(b.node("measure").hidden,false);
    assert.match(b.node("measure").textContent,/mm/);
    b.poll();
    await b.respond({state:"failed",error:"target_unconfirmed",attempt:"a2"});
    assert.equal(b.node("error").hidden,false);
    assert.equal(b.node("confirm").disabled,false);
    assert.equal(b.node("measure").hidden,true);
    b.poll();
    await b.respond({state:"failed",error:"offset_too_large",attempt:"a3",offset_mm:[-7,3]});
    assert.equal(b.node("measure").hidden,false);
    assert.match(b.node("measure").textContent,/X -7 mm · Y 3 mm/);
    assert.doesNotMatch(b.node("measure").textContent,/Error final|Final error/);
    b.poll();
    await b.respond({state:"failed",error:"reference_residual",attempt:"a4",offset_mm:[1,0],residual_mm:3});
    assert.match(b.node("measure").textContent,/X 1 mm · Y 0 mm/);
    assert.match(b.node("measure").textContent,/3 mm/);
  }
});
test("the phone scope cannot open the operator confirmation or write a reference", async () => {
  const base = "https://entity.livinginacat.world";
  const headers = {Cookie:"__Host-entity_session=" + "a".repeat(64),Origin:base};
  const env = {SESSIONS:{prepare:()=>({bind:()=>({first:()=>({scope:"phone"})})})}};
  for (const [path,method] of [["/referencia","GET"],["/entity/api/reference","GET"],["/entity/api/reference","POST"]]) {
    assert.equal((await edge.fetch(new Request(base+path, {method, headers}), env)).status,403);
  }
});
