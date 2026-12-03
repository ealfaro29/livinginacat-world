import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const html = await readFile(new URL("../../src/entity/static/setup/bridge.html", import.meta.url), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
function phone(protocol = "https:", viewportHeight = 720, standalone = false) {
  const raf = [], sockets = [], requests = [], timers = new Map(), nodes = new Map(), gone = [];
  const domEvents = {}, winEvents = {};
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {dataset:{},addEventListener(){},setAttribute(){},appendChild(){}});
    return nodes.get(id);
  };
  const body = node("body");
  body.classList = {contains: value => body.className === value};
  const document = {body, documentElement:{}, hidden:false, visibilityState:"visible", getElementById:node,
    querySelector(){return null;}, createElementNS:()=>node("svg-child"), addEventListener:(k,fn)=>{domEvents[k]=fn;}};
  const window = {innerWidth:390,innerHeight:viewportHeight,addEventListener:(k,fn)=>{winEvents[k]=fn;}};
  class WS {
    constructor(url) { Object.assign(this,{url,readyState:0,sent:[]}); sockets.push(this); }
    send(message) { this.sent.push(message); }
    close() { this.readyState=3; }
    open() { this.readyState=1; this.onopen(); }
    frame(payload) { this.onmessage({data:JSON.stringify(payload)}); }
  }
  class XHR {
    open(method,path) { Object.assign(this,{method,path}); }
    setRequestHeader() {}
    send(body) { this.body=body; requests.push(this); }
    abort() { this.aborted=true; }
    response(payload,status=200) { this.status=status; this.responseText=JSON.stringify(payload); this.onload(); }
  }
  vm.runInNewContext(script, {document,window,URLSearchParams,crypto,WebSocket:WS,XMLHttpRequest:XHR,
    navigator:{userAgent:"iPhone",maxTouchPoints:5,standalone},location:{protocol,pathname:protocol==="https:"?"/iphone":"/bridge",host:"entity.livinginacat.world",search:""},
    screen:{width:390,height:844},requestAnimationFrame:fn=>raf.push(fn),fetch:async path=>gone.push(path),
    setTimeout(fn,ms){const id=Symbol();timers.set(id,{fn,ms});return id;},clearTimeout:id=>timers.delete(id),
  });
  function advance(ms) {
    const [id, timer] = [...timers].find(([,entry])=>entry.ms===ms);
    timers.delete(id);timer.fn();
  }
  function visibility(hidden) {
    document.hidden=hidden; document.visibilityState=hidden?"hidden":"visible";domEvents.visibilitychange();
  }
  return {raf,sockets,requests,gone,advance,visibility,winEvents,node,timers,gets:()=>requests.filter(r=>r.method==="GET")};
}
const state={mode:"bridge",text:"Copied sample",has_device_info:true,view_challenge:"a".repeat(24)};
test("remote iPhone acknowledges only the visible painted view; socket loss and retry retire prior frames", () => {
  const p=phone(), first=p.sockets[0];
  assert.equal(first.url, "wss://entity.livinginacat.world/api/bridge/socket");
  first.open();
  assert.match(JSON.parse(first.sent[0]).viewer,/^[a-f0-9]{24}$/);
  first.frame(state);
  assert.equal(p.node("msg-text").textContent,state.text);
  assert.equal(first.sent.length,1);
  p.raf.shift()(); p.raf.shift()();
  assert.equal(first.sent[1],state.view_challenge);
  assert.equal(p.gets().length,0);
  first.frame({...state,view_challenge:"b".repeat(24)});
  p.visibility(true);
  while(p.raf.length) p.raf.shift()();
  assert.equal(first.readyState,3);
  assert.equal(first.sent.length,2);
  assert.equal(p.timers.size,0);
  p.visibility(false);
  const second=p.sockets[1]; second.open();
  assert.notEqual(JSON.parse(second.sent[0]).viewer,JSON.parse(first.sent[0]).viewer);
  second.onerror();
  assert.equal(p.gets().length,1);
  assert.match(p.gets()[0].path,/shown=$/);
  p.gets()[0].response(state);
  p.advance(1000);
  const blocked=p.gets()[1];
  p.visibility(true);
  assert.equal(blocked.aborted,true);
  blocked.response({...state,text:"obsolete"});
  assert.notEqual(p.node("msg-text").textContent,"obsolete");
  p.visibility(false);
  assert.equal(p.sockets.length,3);
});
test("LAN phone keeps HTTP compatibility and a hidden tab stops it", () => {
  const p=phone("http:");
  assert.equal(p.sockets.length,0);
  assert.equal(p.gets().length,1);
  p.gets()[0].response(state);
  p.advance(250);
  assert.equal(p.gets().length,2);
  p.winEvents.pagehide();
  assert.equal(p.gets()[1].aborted,true);
  assert.equal(p.timers.size,0);
});

for (const [name, protocol, viewportHeight, standalone] of [
  ["Safari LAN poll", "http:", 654, false],
  ["installed remote PWA socket", "https:", 797, true],
]) {
  test(name + " reports its current viewport again when Entity restarts", () => {
    const p = phone(protocol, viewportHeight, standalone);
    const socket = p.sockets[0];
    if (socket) socket.open();
    function show(hasDeviceInfo) {
      const payload = {...state, has_device_info:hasDeviceInfo};
      if (socket) {
        socket.frame(payload);
      } else {
        p.gets().at(-1).response(payload);
        p.advance(250);
      }
    }
    const geometry = () => p.requests
      .filter(r => r.method === "POST" && r.path.startsWith("/api/bridge/screen-dimension"))
      .map(r => JSON.parse(r.body));
    const expected = {screen_width:390,screen_height:844,viewport_width:390,viewport_height:viewportHeight};
    assert.deepEqual(geometry(), [expected]);
    show(true);
    assert.equal(geometry().length, 1);
    show(false);
    assert.deepEqual(geometry(), [expected, expected]);
    show(true);
    assert.equal(geometry().length, 2);
  });
}
