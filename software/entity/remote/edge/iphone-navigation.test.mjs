import assert from "node:assert/strict";
import test from "node:test";
import pages from "../pages/site/_worker.js";
import worker from "./worker.mjs";

const base = "https://entity.livinginacat.world";
const headers = {Cookie:"__Host-entity_session=" + "c".repeat(64)};
const names = ["Entity Clean Photos","Entity Media","Entity Safari","Entity Instagram","Entity Instagram Search","Entity YouTube Search","Entity X Search"];

test("the retired Instagram Post download opens the localized instructions", async () => {
  for (const [method, lang] of [["GET","es"], ["HEAD","en"]]) {
    const response = await pages.fetch(new Request(base + "/ui/entity-instagram-post.shortcut", {
      method, headers: {"Accept-Language": lang},
    }), {});
    assert.equal(response.status, 302);
    assert.equal(response.headers.get("location"), base + "/atajos?lang=" + lang + "#entity-instagram-post");
    assert.equal(response.headers.get("cache-control"), "no-store");
  }
});
function gateway(scope) {
  return {SESSIONS:{prepare:()=>({bind:()=>({first:()=>({scope})})})}};
}
function get(path, scope) {
  return worker.fetch(new Request(base+path, {headers:scope ? headers : {}}),gateway(scope));
}

test("a deep installer or media link has persistent phone exits in either language and scope", async () => {
  for (const scope of ["phone","operator"]) {
    for (const lang of ["es","en"]) {
      const settings = (await (await get("/atajos?lang="+lang,scope)).text());
      const media = (await (await get("/iphone/fotos?lang="+lang,scope)).text());
      for (const page of [settings,media]) {
        const nav = page.match(/<aside class="phone-return">([\s\S]*?)<\/aside>/)[1];
        assert.ok(nav.includes('href="/iphone/acciones?lang='+lang+'"'));
        assert.ok(nav.includes('href="/iphone?lang='+lang+'"'));
        assert.ok(page.includes('class="brand" href="/iphone?lang='+lang+'"'));
        assert.ok(page.includes('rel="manifest"'));
      }
      assert.equal(settings.includes(lang==="es"?"Panel del operador":"Operator dashboard"),scope==="operator");
      const links = settings.match(/<a [^>]+ download="[^"]+"[^>]*>/g);
      assert.equal(links.length,names.length);
      for (const name of names) {
        const file=links.find(link=>link.includes('download="'+name+'.shortcut"'));
        assert.ok(file.includes('target="_blank"') && file.includes('rel="noopener noreferrer"'));
        const path=new URL(file.match(/href="([^"]+)"/)[1],base).pathname;
        const asset=await pages.fetch(new Request(base+path), {ASSETS:{fetch:()=>new Response("signed")}});
        assert.equal(asset.headers.get("content-disposition"),'attachment; filename="'+name+'.shortcut"');
        assert.match(asset.headers.get("cache-control"),/must-revalidate/);
      }
      assert.match(settings,lang==="es"?/Reemplazar/:/Replace/);
      const instagram = settings.match(/id="entity-instagram">([\s\S]*?)<\/section>/)[1];
      assert.match(instagram, lang==="es" ? /llamalo «ProfileGram»/ : /name it “ProfileGram”/);
      assert.match(instagram, lang==="es" ? /derecha de SearchGram/ : /right of SearchGram/);
      assert.doesNotMatch(settings, /swipe left|deslizá el dedo hacia la izquierda|segunda página de Inicio|second Home Screen page/i);
      assert.match(instagram, lang==="es" ? /portapapeles/ : /clipboard/);
      assert.match(instagram, /chatgptricks/);
      const post = settings.match(/id="entity-instagram-post">([\s\S]*?)<\/section>/)[1];
      assert.match(post, lang === "es" ? /Nueva publicación/ : /New post/);
      assert.match(post, lang === "es" ? /mantené presionado.+Instagram en el Dock/ : /touch and hold.+Instagram app icon in the Dock/);
      assert.match(post, lang === "es" ? /«\+» y elegir «Publicación»/ : /tap \+ on your profile and choose Post/);
      assert.doesNotMatch(post, /download=|shortcuts:\/\//);
      const board = await (await get("/iphone/acciones?lang=" + lang, scope)).text();
      assert.ok(board.includes('id="phone-instagram-post" href="/atajos?lang=' + lang + '#entity-instagram-post">'));
      assert.doesNotMatch(board, /shortcuts:\/\/run-shortcut\?name=Entity%20Instagram%20Post/);
      const iconList = settings.match(/<summary>(?:Íconos de Inicio|Home Screen icons)<\/summary>\s*<ul>([\s\S]*?)<\/ul>/)[1];
      const rows = Array.from(iconList.matchAll(/<li>([^<]+)<\/li>/g), ([,row]) => row.split(" · ").slice(1));
      assert.deepEqual(rows, [["Clipboard","SS Upload","Entity Media","Clean"],["SearchGram","ProfileGram","Alfonsito"],["SearchX"],["SearchTube","Safari"],["Instagram","WhatsApp","X",lang==="es"?"Fotos":"Photos"]]);
      const mediaGuide = settings.match(/id="entity-media">([\s\S]*?)<\/section>/)[1];
      assert.match(mediaGuide, lang==="es" ? /Guardar en Fotos.+permiso temporal de importación/ : /Save to Photos.+temporary import ticket/);
      const clean = settings.match(/id="entity-clean-photos">([\s\S]*?)<\/section>/)[1];
      assert.match(clean,lang==="es"?/acceso completo a Fotos/:/full access to Photos/);
      assert.match(clean,lang==="es"?/Fotos en iCloud/:/iCloud Photos/);
      for (const tag of settings.match(/<a [^>]*href="shortcuts:\/\/open-shortcut[^>]+>/g)) assert.match(tag,/target="_blank"/);
    }
  }
});

test("an operator login and QR pairing can both return to the original phone page",async()=>{
  for (const lang of ["es","en"]) {
    const link = "/?lang="+lang+"&next=%2Fatajos";
    const login = await (await get(link)).text();
    assert.ok(login.includes('action="/auth/login?lang='+lang+'&amp;next=%2Fatajos"'));
    assert.ok(login.includes('href="/iphone?lang='+lang+'&amp;next=%2Fatajos"'));
    const pair = await (await get("/iphone?lang="+lang+"&next=%2Fatajos")).text();
    assert.ok(pair.includes('id="pair-code" data-next="/atajos"'));
    assert.ok(pair.includes("&amp;next=%2Fatajos"));
    assert.equal((await get(link,"phone")).headers.get("location"),"/atajos?lang="+lang);
    const invalid = await (await get("/iphone?lang="+lang+"&next=https%3A%2F%2Fforeign.example")).text();
    assert.ok(invalid.includes('id="pair-code" data-next="/iphone"'));
    assert.ok(!invalid.includes('foreign.example'));
  }
});

test("opening the cleanup tile only renders a scoped review and requires a second, native launch gesture",async()=>{
  for (const lang of ["es","en"]) {
    const path="/iphone/limpiar?lang="+lang;
    assert.match((await get(path)).headers.get("location"),/next=%2Fiphone%2Flimpiar/);
    for (const scope of ["phone","operator"]) {
      const board=await (await get("/iphone/acciones?lang="+lang,scope)).text();
      assert.ok(board.includes('data-manual-path="/iphone/limpiar"'));
      assert.ok(board.includes("<span>"+(lang==="es"?"Limpiar galería":"Clean gallery")+"</span>"));
      assert.ok(!board.includes("Entity%20Clean%20Photos"));
      const response=await get(path+"&confirm=true",scope);
      assert.equal(response.status,200);
      assert.equal(response.headers.get("location"),null);
      const page=await response.text();
      assert.ok(page.includes('href="shortcuts://run-shortcut?name=Entity%20Clean%20Photos">'+(lang==="es"?"Abrir atajo de limpieza":"Open cleanup shortcut")+"</a>"));
      assert.match(page, lang==="es"?/todas las fotos y todos los videos/:/all photos and videos/);
      assert.match(page, lang==="es"?/Fotos en iCloud/:/iCloud Photos/);
      assert.ok(page.includes('href="/iphone/acciones?lang='+lang+'">'+(lang==="es"?"Cancelar":"Cancel")+"</a>"));
      assert.ok(page.includes('href="/atajos?lang='+lang+'#entity-clean-photos"'));
      assert.doesNotMatch(page,/<script|http-equiv=["']refresh|onload=/i);
      const req = new Request(base+path, {method:"POST",headers:{...headers,Origin:base}});
      assert.equal((await worker.fetch(req,gateway(scope))).status,405);
    }
  }
});
