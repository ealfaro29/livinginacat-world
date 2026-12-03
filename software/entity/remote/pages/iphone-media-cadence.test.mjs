import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import test from "node:test";
import {runInNewContext} from "node:vm";

const code = await readFile(new URL("./site/ui/iphone-media.js", import.meta.url), "utf8");
const settle = () => new Promise(resolve=>setImmediate(resolve));
const waiting={name:"Sample.png",state:"waiting",shortcut:"shortcuts://run-shortcut?name=Example"};
async function mount() {
  class Element {
    children=[]; handlers={}; hidden=false;
    addEventListener(k,v){this.handlers[k]=v;}
    append(...elements){this.children.push(...elements);}
    appendChild(element){this.children.push(element);}
    setAttribute(){}
    removeAttribute(k){delete this[k];}
  }
  const slot=new Element(), bridge=new Element(), events={}, windowEvents={}, timers=new Map(), requests=[];
  let media=null, next;
  const document={hidden:false,documentElement:{lang:"es"},getElementById:k=>k==="phone-media-slot"?slot:bridge,
    createElement:()=>new Element(),addEventListener(k,v){events[k]=v;}};
  runInNewContext(code,{document,AbortController,window:{addEventListener(k,v){windowEvents[k]=v;}},
    fetch(path,{signal}) { requests.push({path,signal}); if(next){const promise=next;next=null;return promise;}return Promise.resolve(Response.json({media})); },
    setTimeout(fn,delay){const id=Symbol();timers.set(id,{fn,delay});return id;},clearTimeout(id){timers.delete(id);},
  });
  await settle();
  const panel=slot.children[0], save=panel.children[1];
  return {panel,save,slot,requests,change:v=>media=v,delay:()=>[...timers.values()].map(x=>x.delay),
    poll:async()=>{const [id,t]=[...timers][0];timers.delete(id);await t.fn();await settle();},
    show:async(hidden)=>{document.hidden=hidden;events.visibilitychange();await settle();},
    nav:async(k)=>{windowEvents[k]();await settle();},
    hold:()=>{let finish;next=new Promise(resolve=>finish=resolve);return finish;}
  };
}
test("Fotos checks infrequently when empty and retains quick refresh and shortcut when active",async()=>{
  const p=await mount();
  assert.deepEqual(p.delay(),[30000]);
  p.change(waiting);
  await p.poll();
  assert.deepEqual(p.delay(),[5000]);
  assert.equal(p.panel.hidden,false);
  assert.equal(p.save.href,waiting.shortcut);
  p.save.handlers.click();
  assert.deepEqual(p.delay(),[500]);
  p.change({...waiting,state:"importing"});
  await p.poll();
  assert.equal(p.save.hidden,true);
  assert.deepEqual(p.delay(),[5000]);
  p.change(null);
  await p.poll();
  assert.equal(p.panel.hidden,true);
  assert.deepEqual(p.delay(),[30000]);
});
test("Fotos aborts requests when hidden and ignores an outdated response after resume",async()=>{
  const p=await mount();
  const complete=p.hold();
  const old=p.poll();
  await settle();
  const signal=p.requests.at(-1).signal;
  await p.show(true);
  assert.ok(signal.aborted);
  assert.deepEqual(p.delay(),[]);
  await p.nav("online");
  assert.deepEqual(p.delay(),[]);
  p.change(waiting);
  await p.show(false);
  assert.deepEqual(p.delay(),[5000]);
  complete(Response.json({media:null}));
  await old;
  assert.equal(p.panel.hidden,false);
  assert.equal(p.save.href,waiting.shortcut);
  await p.nav("pagehide");
  assert.deepEqual(p.delay(),[]);
  await p.nav("pageshow");
  assert.deepEqual(p.delay(),[5000]);
});
