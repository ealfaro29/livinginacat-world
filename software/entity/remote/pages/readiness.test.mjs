import assert from "node:assert/strict";
import test from "node:test";
import { homePage, tasksPage } from "../edge/views.mjs";
import { showReadiness, readinessDisplay } from "./site/ui/readiness.js";

function panel(lang) {
  const nodes = Object.fromEntries(["task-readiness","task-connection","readiness-setup"].map(id => [id,{dataset:{}}]));
  const document = {documentElement: {lang}, getElementById: id => nodes[id]};
  return {document, show: (view, error) => showReadiness(document, view, error),
    reason: nodes["task-readiness"].dataset, text: nodes["task-connection"], link: nodes["readiness-setup"]};
}
test("both operator pages expose a localized readiness message and a contextual setup link", () => {
  for (const lang of ["es","en"]) {
    for (const html of [homePage(lang),tasksPage(lang)]) {
      assert.match(html, /id="task-readiness"/);
      assert.ok(html.includes(lang === "es" ? "Comprobando si el equipo está listo…" : "Checking equipment readiness…"));
      assert.ok(html.includes('<a id="readiness-setup" href="/setup-hardware?lang=' + lang + '" hidden>'));
      assert.ok(html.indexOf('id="task-readiness"') < html.indexOf('id="current-task-controls"'));
    }
    const p = panel(lang);
    const cases = [
      ["arm_disconnected", "El brazo MKS está desconectado.", "The MKS arm is disconnected."],
      ["camera_disconnected", "La cámara está desconectada.", "The camera is disconnected."],
      ["startup_reference", "Falta comprobar la referencia de arranque.", "The startup reference needs verification."],
      ["reference_unconfirmed", "Falta confirmar la posición de referencia del brazo.", "The arm’s reference position needs confirmation."],
      ["calibration_required", "La calibración del equipo está pendiente de verificación.", "The equipment calibration needs verification."],
      ["setup_incomplete", "La configuración del equipo está incompleta.", "Equipment setup is incomplete."],
      ["ready", "Listo para tareas", "Ready for tasks"],
    ];
    for (const [reason, spanish, english] of cases) {
      p.show({readiness: {ready: reason === "ready", reason}});
      assert.equal(p.reason.reason, reason);
      assert.equal(p.text.textContent, lang === "es" ? spanish : english);
      assert.equal(p.link.hidden, reason === "ready");
      if (!p.link.hidden) {
        assert.ok(p.link.textContent);
        const url = new URL(p.link.href, "https://example.test");
        assert.equal(url.searchParams.get("lang"),lang);
        assert.equal(url.pathname, ["startup_reference","reference_unconfirmed"].includes(reason) ? "/referencia" : "/setup-hardware");
        assert.equal(url.searchParams.get("calibrate"),reason === "calibration_required" ? "1" : null);
      }
    }
  }
});

test("missing, incomplete, or offline telemetry does not invent a calibration or reference failure", () => {
  const p = panel("en");
  for (const [view, reason] of [
    [{hardware:{arm:false,camera:true}}, "arm_disconnected"],
    [{hardware:{arm:true,camera:false}}, "camera_disconnected"],
    [{hardware:{arm:true,camera:true,ready:true}}, "unknown"],
    [{hardware:{arm:true,camera:true,ready:false}}, "not_ready"],
    [{ready:false}, "not_ready"], [{ready:true}, "ready"],
    [{readiness:{ready:false,reason:"future_reason"}}, "not_ready"],
    [{readiness:{ready:false,reason:"reference_unconfirmed"},ready:true}, "reference_unconfirmed"],
    [{}, "unknown"], [null, "offline"],
  ]) {
    p.show(view); assert.equal(p.reason.reason,reason);
  }
  p.show(null, "Your session expired."); assert.equal(p.text.textContent, "Your session expired.");
  assert.equal(p.link.hidden,true);
});

test("legacy diagnostics identify reference and calibration failures without upgrading an uncertain ready flag", async () => {
  const view = {hardware:{arm:true,camera:true,ready:true}};
  for (const [status, reason] of [
    [{arm:true,camera:true,calibrated:true,origin_pinned:false,ready:true}, "reference_unconfirmed"],
    [{arm:true,camera:true,calibrated:false,origin_pinned:true,ready:true}, "calibration_required"],
    [{arm:true,camera:true,calibrated:true,origin_pinned:true,ready:false}, "setup_incomplete"],
    [{arm:true,camera:true,calibrated:true,origin_pinned:true,ready:true}, "ready"],
    [{arm:true,camera:true,ready:true}, "unknown"],
  ]) {
    const p = panel("en"); const requests = [];
    const update = readinessDisplay(p.document, async path => { requests.push(path); return Response.json(status); });
    update(view); update(view); await new Promise(r => setImmediate(r)); update(view);
    assert.deepEqual(requests,["/api/status"]); assert.equal(p.reason.reason,reason);
  }
});

test("confirmed readiness skips the extra GET and an older diagnostic cannot overwrite it", async () => {
  let resolve; const p = panel("es"), requests = [];
  const update = readinessDisplay(p.document, path => {
    requests.push(path); return new Promise(r => { resolve = r; });
  });
  const ready = {readiness:{ready:true,reason:"ready"}};
  update(ready); update({ready:true}); update({readiness:{ready:false,reason:"calibration_required"}});
  update({hardware:{arm:false,camera:true}}); update(null);
  assert.deepEqual(requests,[]);
  update({ready:false}); update(ready);
  resolve(Response.json({arm:false})); await new Promise(r => setImmediate(r));
  assert.deepEqual(requests,["/api/status"]); assert.equal(p.reason.reason,"ready");
});
