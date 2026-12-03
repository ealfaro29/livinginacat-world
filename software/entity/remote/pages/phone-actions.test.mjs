import { phoneActionsPage } from "../edge/views.mjs";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = await readFile(new URL("./site/ui/phone-actions.js", import.meta.url), "utf8");
async function board(lang) {
  const html = phoneActionsPage(lang);
  const tiles = [...html.matchAll(/<a [^>]*data-task-kind[^>]*>/gs)].map(([tag]) => {
    const dataset = Object.fromEntries([...tag.matchAll(/data-([\w-]+)="([^"]*)"/g)].map(([,key,value]) => [
      key.replace(/-([a-z])/g, (_,letter) => letter.toUpperCase()), value,
    ]));
    const status = {};
    return {attrs:{},dataset,status,querySelector:() => status,
      setAttribute(key,value){this.attrs[key]=value;}, removeAttribute(key){delete this.attrs[key];}};
  });
  const listHTML = html.match(/<div class="phone-action-list">([\s\S]*?)<\/div>/)[1];
  const order = [...listHTML.matchAll(/<a [^>]*>/gs)].map(([tag]) => {
    const kind = tag.match(/data-task-kind="([^"]+)"/)?.[1];
    return kind ? tiles.find(tile => tile.dataset.taskKind === kind) : {link:tag};
  });
  const list = {
    get firstElementChild(){return order[0];},
    prepend(node){this.insertBefore(node,order[0]);},
    insertBefore(node,before){
      if (node === before) return;
      order.splice(order.indexOf(node),1);
      if (before === null) order.push(node); else order.splice(order.indexOf(before),0,node);
    },
  };
  for (const tile of tiles) {
    tile.parentElement = list;
    Object.defineProperty(tile,"nextElementSibling",{get(){return order[order.indexOf(tile)+1] || null;}});
  }
  const link = tiles.find(tile => tile.dataset.taskKind === "safari");
  const instagram = tiles.find(tile => tile.dataset.taskKind === "instagram_profile");
  const status = link.status;
  const handlers = {}, requests = [], timers = new Map(), redirects = [];
  let next = 1;
  const addEventListener = (key, fn) => { handlers[key] = fn; };
  const document = {hidden:false,documentElement:{lang},addEventListener,
    querySelectorAll:() => tiles};
  function fetch(path, options) {
    return new Promise(resolve => requests.push({path,options,resolve}));
  }
  const window = {addEventListener,scrollY:640,scrollTo(x,y){this.scrollY=y;}};
  vm.runInNewContext(source, {document,window,fetch,AbortController,URLSearchParams,
    location:{replace:value => redirects.push(value)},setTimeout(fn,delay){timers.set(next,{fn,delay});return next++;},
    clearTimeout:id => timers.delete(id)});
  async function respond(request, value, code = 200) {
    request.resolve(Response.json(value, {status:code}));
    await new Promise(resolve => setImmediate(resolve));
  }
  return {link,instagram,status,tiles,order,window,handlers,requests,redirects,document,respond,poll(){[...timers.values()].find(t => t.delay === 1500).fn();}};
}

test("the mounted action board only reads the task and uses ID-scoped links until launch", async () => {
  for (const [lang,ready,manual] of [["es","URL preparada","Ingresar URL a mano"],["en","URL ready","Enter URL manually"]]) {
    const b = await board(lang);
    const url = "https://example.org/private?value=123";
    await b.respond(b.requests[0], {action:{id:85,kind:"safari",url}});
    assert.equal(b.status.textContent, ready);
    assert.equal(b.link.attrs.href, "/iphone/acciones/safari?task=85&lang=" + lang);
    assert.deepEqual(b.redirects, []);
    b.poll();
    await b.respond(b.requests[1], {action:null});
    assert.equal(b.status.textContent, manual);
    assert.equal(b.link.attrs.href, "shortcuts://run-shortcut?name=Entity%20Safari");
    b.poll();
    await b.respond(b.requests[2], {}, 503);
    assert.equal(b.link.attrs["aria-disabled"], "true");
    assert.equal(b.link.attrs.href, undefined);
    assert.ok(b.requests.every(r => r.path === "/entity/api/phone/action" && r.options.cache === "no-store" && !r.options.method));
  }
});

test("returning from Shortcuts replaces an obsolete response and removes a stale URL on expiry", async () => {
  const b = await board("en");
  b.document.hidden = true;
  b.handlers.visibilitychange();
  assert.equal(b.requests[0].options.signal.aborted, true);
  b.document.hidden = false;
  b.handlers.visibilitychange();
  b.handlers.pageshow();
  assert.equal(b.requests.length, 2);
  await b.respond(b.requests[1], {action:{id:92,kind:"safari",url:"https://example.org/next"}});
  await b.respond(b.requests[0], {action:null});
  assert.equal(b.link.attrs.href, "/iphone/acciones/safari?task=92&lang=en");
  b.poll();
  await b.respond(b.requests[2], {}, 401);
  assert.equal(b.link.attrs.href, undefined);
  assert.deepEqual(b.redirects, ["/iphone?lang=en"]);
});

test("only the active tile is prepared and the gallery returns to manual shortcuts when it clears", async () => {
  for (const [lang,ready,manual] of [["es","Perfil preparado","Ingresar usuario a mano"],["en","Profile ready","Enter username manually"]]) {
    const b = await board(lang);
    await b.respond(b.requests[0], {action:{id:85,kind:"instagram_profile",username:"secret_handle"}});
    assert.equal(b.instagram.attrs.href, "/iphone/acciones/instagram?task=85&lang=" + lang);
    assert.equal(b.instagram.dataset.state, "ready");
    assert.equal(b.instagram.status.textContent, ready);
    assert.equal(b.link.attrs.href, undefined);
    assert.equal(b.link.dataset.state, "reserved");
    assert.equal(b.link.attrs["aria-disabled"], "true");
    assert.deepEqual(b.redirects, []);
    b.poll();
    await b.respond(b.requests[1], {action:{id:86,kind:"safari",url:"https://example.org"}});
    assert.equal(b.instagram.attrs.href, undefined);
    assert.equal(b.instagram.dataset.state, "reserved");
    assert.equal(b.link.dataset.state, "ready");
    b.poll();
    await b.respond(b.requests[2], {action:null});
    assert.equal(b.instagram.attrs.href, "shortcuts://run-shortcut?name=Entity%20Instagram");
    assert.equal(b.instagram.status.textContent, manual);
    assert.equal(b.link.dataset.state, "manual");
    b.poll();
    await b.respond(b.requests[3], {action:{id:85,kind:"unknown"}});
    assert.equal(b.instagram.attrs.href, undefined);
    assert.equal(b.link.attrs.href, undefined);
  }
});

test("the running search moves first for touch and keyboard; manual order returns afterwards", async () => {
  for (const lang of ["es","en"]) {
    const b = await board(lang);
    const initial = [...b.order];
    for (const [i,app] of ["X","Instagram","YouTube"].entries()) {
      const slug = app.toLowerCase();
      if (i) b.poll();
      await b.respond(b.requests.at(-1), {action:{id:92,kind:slug+"_search",query:"Privado ✨"}});
      const tile = b.order[0];
      assert.equal(tile.dataset.taskKind,slug+"_search");
      assert.equal(tile.attrs.href,"/iphone/acciones/"+slug+"-search?task=92&lang="+lang);
      assert.equal(tile.status.textContent,app + (lang === "es" ? " preparado" : " ready"));
      assert.equal(b.tiles.filter(el => el.dataset.state === "ready").length,1);
      assert.equal(b.window.scrollY,0);
      b.window.scrollY=300;
    }
    b.poll();
    await b.respond(b.requests.at(-1),{action:null});
    assert.deepEqual(b.order,initial);
    for (const app of ["X","Instagram","YouTube"]) {
      const tile = b.tiles.find(el => el.dataset.taskKind === app.toLowerCase()+"_search");
      assert.equal(tile.status.textContent,lang === "es" ? "Buscar desde portapapeles" : "Search from clipboard");
      assert.equal(tile.attrs.href,"shortcuts://run-shortcut?name=Entity%20"+app+"%20Search");
    }
  }
});

test("manual and task-aware photo controls share stable tiles and an ID-scoped review",async()=>{
  for(const lang of ["es","en"]){
    const b=await board(lang);
    for(const [i,kind,path,label] of [[0,"publish_media","fotos",lang==="es"?"Imagen preparada":"Image ready"],[1,"clean_photos","limpiar",lang==="es"?"Limpieza preparada":"Cleanup ready"]]){
      if(i)b.poll();
      await b.respond(b.requests.at(-1),{action:{id:93,kind,...(kind==="publish_media"?{media_id:"test_media_99"}:{})}});
      const tile=b.order[0];
      assert.equal(tile.dataset.taskKind,kind);
      assert.equal(tile.status.textContent,label);
      assert.equal(tile.attrs.href,"/iphone/"+path+"?task=93&lang="+lang);
      assert.equal(b.tiles.filter(t=>t.dataset.state==="ready").length,1);
    }
    b.poll();
    await b.respond(b.requests.at(-1),{action:null});
    for (const path of ["fotos","limpiar"]) {
      const tile = b.tiles.find(t=>t.dataset.manualPath==="/iphone/"+path);
      assert.equal(tile.attrs.href,"/iphone/"+path+"?lang="+lang);
    }
  }
});
