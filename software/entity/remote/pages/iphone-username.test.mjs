import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {runInNewContext} from "node:vm";
import test from "node:test";
import {bridgeActionLinks} from "../edge/views.mjs";
import pages from "./site/_worker.js";

const filename = new URL("./site/ui/iphone-username.js", import.meta.url);
const source = await readFile(filename, "utf8");
const settle = () => new Promise(resolve => setImmediate(resolve));
const profile = {task_id:98, username:"chatgptricks"};

async function phone({lang="en", method="item", initial=profile} = {}) {
  const writes = [], requests = [], timers = new Map(), listeners = {}, windowEvents = {};
  let current = initial, selected, panel, copyResult = true;
  class Element {
    listeners = {};
    children = [];
    addEventListener(key, fn) { this.listeners[key] = fn; }
    append(...children) { this.children.push(...children); }
    setAttribute() {}
    before(node) { panel = node; }
    style = {};
    focus() {}
    select() { selected = this; }
    setSelectionRange() {}
    remove() {}
  }
  const body = {className:"mode-bridge", classList:{contains:() => true}, appendChild() {}};
  const document = {
    body, documentElement:{lang}, hidden:false,
    createElement:() => new Element(), getElementById:() => new Element(),
    addEventListener:(key,fn) => { listeners[key]=fn; },
    execCommand:cmd => { assert.equal(cmd,"copy"); if (copyResult) writes.push(selected.value); return copyResult; },
  };
  const clipboard = {};
  if (method === "item") clipboard.write = async ([item]) => {
    writes.push(await (await item.data["text/plain"]).text());
  };
  if (method === "text") clipboard.writeText = async value => { writes.push(value); };
  function response() {
    const data=current;
    return {status:data?200:204,json:async()=>data};
  }
  class XHR {
    open(method,path,async) { assert.equal(method,"GET"); assert.equal(async,false); requests.push(path); }
    setRequestHeader() {}
    send() { this.status=current?200:204; this.responseText=JSON.stringify(current); }
  }
  runInNewContext(source, {
    document, navigator:{clipboard}, window:{addEventListener(k,f){windowEvents[k]=f;}}, AbortController,
    fetch:async (path,options)=>{ requests.push(path); assert.equal(options.cache,"no-store"); return response(); },
    setTimeout(fn, delay) { const id=Symbol();timers.set(id,{fn,delay});return id; },
    clearTimeout:id=>timers.delete(id), MutationObserver:class { observe(){} },
    ClipboardItem:class { constructor(data){ this.data=data; } }, XMLHttpRequest:XHR, Blob,
  });
  await settle();
  return {
    panel, document, writes, requests,
    get name() {return panel.children[0].textContent;},
    get button() {return panel.children[1];}, get status() {return panel.children[2].textContent;},
    change:next=>{current=next;}, failCopy:()=>{copyResult=false;},
    click:async()=>{await panel.children[1].listeners.click({stopPropagation(){}}); await settle();},
    poll:async()=>{const [id,current]=[...timers][0];timers.delete(id);await current.fn();},
    hide:()=>{document.hidden=true; listeners.visibilitychange();},
    show:async()=>{document.hidden=false; listeners.visibilitychange();await settle();},
    foreground:async(key)=>{windowEvents[key]();await settle();},
    get delays(){return [...timers.values()].map(x=>x.delay);},
  };
}

test("the mounted bridge includes the plain-text script served by Pages", async() => {
  assert.match(bridgeActionLinks, /src="\/ui\/iphone-username\.js"/);
  const url = "https://entity.livinginacat.world/ui/iphone-username.js";
  const reply = await pages.fetch(new Request(url), {ASSETS:{fetch:()=>new Response("asset")}});
  assert.equal(await reply.text(),"asset");
});

test("the camera can distinguish the prepared username, copy button and receipt on a light panel", async() => {
  const css = await readFile(new URL("./site/ui/phone-actions.css", import.meta.url), "utf8");
  const rule = selector => css.split(selector + " {")[1].split("}")[0];
  function luminance(declarations, property) {
    const value = declarations.match(new RegExp("(?:^|[;\\s])" + property + ":\\s*#([0-9a-f]{6})", "i"))[1];
    const rgb = value.match(/../g).map(hex => {
      const s = parseInt(hex, 16) / 255;
      return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
  }
  const panel = rule("#phone-username:not([hidden])");
  const button = rule("#phone-username .bridge-link");
  const receipt = rule('#phone-username [role="status"]');
  const surface = luminance(panel, "background");
  assert.ok(surface > 0.9);
  assert.match(panel, /min-height:/);
  assert.ok((surface + 0.05) / (luminance(panel, "color") + 0.05) >= 7);
  assert.ok((surface + 0.05) / (luminance(receipt, "color") + 0.05) >= 7);
  assert.ok((luminance(button, "background") + 0.05) / (luminance(button, "color") + 0.05) >= 7);
});

for (const [lang, button, receipt] of [["en","Copy username","Username copied"],["es","Copiar usuario","Usuario copiado"]]) {
  for (const method of ["item","text","command"]) {
    test(`${lang} validates the task again and confirms ${method} copy only after success`, async() => {
      const p = await phone({lang,method});
      assert.equal(p.name,profile.username);
      assert.equal(p.button.textContent,button);
      assert.equal(p.status,"");
      await p.click();
      assert.deepEqual(p.writes,[profile.username]);
      assert.equal(p.status,receipt);
      assert.equal(p.button.disabled,false);
      await p.poll();
      assert.equal(p.status,receipt);
      p.change({...profile,task_id:100});
      await p.poll();
      assert.equal(p.status,"");
      assert.ok(p.requests.every(url=>url==="/iphone/portapapeles/usuario"));
    });
  }
}
test("a superseded task with the same username cannot be copied from a stale card",async()=>{
  for(const method of ["item","text","command"]) {
    const p=await phone({method});
    p.change({...profile,task_id:345});
    await p.click();
    assert.deepEqual(p.writes,[]);
    assert.equal(p.status,"");
  }
});
test("hide clears a successful receipt and withdrawing the task disables the control",async()=>{
  const p=await phone();
  await p.click();
  p.hide();
  assert.equal(p.status,"");
  assert.equal(p.panel.hidden,true);
  const other=await phone();
  other.change(null);
  await other.click();
  assert.equal(other.button.disabled,true);
  assert.deepEqual(other.writes,[]);
});
test("failed native fallback and invalid input never display success",async()=>{
  const p=await phone({method:"command"});
  p.failCopy();
  await p.click();
  assert.notEqual(p.status,"Username copied");
  const invalid=await phone({initial:{task_id:1,username:"bad user"}});
  assert.equal(invalid.button.disabled,true);
  await invalid.click();
  assert.deepEqual(invalid.writes,[]);
});

test("inactive usernames poll slowly; active tasks speed up, hide cancels and foreground refreshes", async() => {
  const p=await phone({initial:null});
  assert.deepEqual(p.delays,[25000]);
  p.change(profile);
  await p.poll();
  assert.deepEqual(p.delays,[2500]);
  p.hide();
  assert.deepEqual(p.delays,[]);
  const before=p.requests.length;
  await p.foreground("focus");
  assert.equal(p.requests.length,before);
  await p.show();
  assert.equal(p.requests.length,before+1);
  assert.deepEqual(p.delays,[2500]);
  p.change(null);
  await p.poll();
  assert.deepEqual(p.delays,[25000]);
  await p.foreground("pagehide");
  assert.deepEqual(p.delays,[]);
  await p.foreground("pageshow");
  assert.deepEqual(p.delays,[25000]);
});
