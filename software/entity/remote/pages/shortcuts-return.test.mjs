import assert from "node:assert/strict";
import test from "node:test";
import {readFile} from "node:fs/promises";
import vm from "node:vm";

const source = await readFile(new URL("./site/ui/shortcuts.js",import.meta.url),"utf8");

async function standalone(sharing = true) {
  const card = {id:"entity-safari"};
  const link = {
    href:"https://example.test/ui/entity-safari.shortcut?v=https-default", download:"Entity Safari.shortcut",
    closest:()=>card, after(element){this.button=element;},
    addEventListener(event,fn){this[event]=fn;},
  };
  const status = {}, langLink = {}, place = {hash:"#entity-media"};
  const document = {
    documentElement:{lang:"es"},getElementById:()=>status,querySelector:()=>langLink,
    querySelectorAll:sel => sel === ".shortcut-card" ? [] : [link],
    createElement:()=>({addEventListener(event,fn){this[event]=fn;}}),
  };
  const shared = [], fetched = [];
  vm.runInNewContext(source,{
    document,location:place,history:{replaceState(_,title,hash){place.hash=hash;}},
    navigator:{standalone:true,canShare:({files})=>sharing && files[0].size>0,
      share({files}){shared.push(files[0]);return Promise.reject(new DOMException("cancel","AbortError"));}},
    Blob,File,fetch:async (url,options)=>{fetched.push({url,...options});return new Response("signed artifact");},
  });
  await new Promise(resolve=>setImmediate(resolve));
  return {link,status,langLink,place,shared,fetched};
}

test("a share cancellation keeps the install card, locale switch, fallback download and return message",async()=>{
  const page = await standalone();
  assert.equal(page.langLink.hash,"#entity-media");
  assert.equal(page.fetched.length,1);
  assert.equal(page.fetched[0].cache,"no-cache");
  const work = page.link.button.click();
  assert.equal(page.shared.length,1,"share called synchronously during the click");
  assert.equal(page.shared[0].name,"Entity Safari.shortcut");
  assert.equal(await page.shared[0].text(),"signed artifact");
  await work;
  assert.equal(page.place.hash,"#entity-safari");
  assert.equal(page.langLink.hash,page.place.hash);
  assert.match(page.status.textContent,/Seguís en Alfonsito/);
  assert.equal(page.link.button.disabled,false);
  page.link.click();
  assert.match(page.status.textContent,/Acciones o Inicio de Alfonsito/);
  assert.equal(page.fetched.length,1);
});

test("a phone that cannot share .shortcut files retains its normal download",async()=>{
  const page=await standalone(false);
  assert.equal(page.link.button,undefined);
  page.link.click();
  assert.equal(page.place.hash,"#entity-safari");
  assert.match(page.status.textContent,/Atajos/);
});
