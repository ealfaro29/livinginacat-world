const endpoint = "/entity/api/reference";
const es = document.documentElement.lang === "es";
const t = (spanish, english) => es ? spanish : english;
const el = id => document.getElementById("reference-" + id);
const openPhone = t("Abrí Alfonsito en el iPhone y dejalo visible mientras se comprueba el blanco.", "Open Alfonsito on the mounted iPhone and leave it visible while the target is checked.");
const messages = {
  starting: t("Entity está iniciando.", "Entity is starting."),
  needs_reference: t("La posición del carro requiere confirmación. Colocalo en el tope, confirmá aquí y después abrí Alfonsito en el iPhone.", "Confirm the carriage position. Place it at the stop, confirm here, then open Alfonsito on the mounted iPhone."),
  waiting_bridge: t(
    "El punto de partida es el tope trasero izquierdo. Con el carro ya colocado ahí y la punta levantada, abrí Alfonsito en el iPhone y dejá la pantalla visible.",
    "The starting point is the rear-left mechanical stop. With the carriage at that stop and the stylus raised, open Alfonsito on the iPhone and leave it visible."
  ),
  checking: t("Comprobando el blanco en el iPhone. Dejá el teléfono y el carro en su sitio.", "Checking the target on the iPhone. Leave the phone and carriage in place."),
  ready: t("Referencia verificada.", "Reference verified."),
  failed: t("La verificación se detuvo. Revisá el motivo antes de volver a colocar el carro en el tope.", "Verification stopped. Check the reason before placing the carriage at the stop again."),
  setup: t("Completá la configuración del equipo antes de verificar el arranque.", "Complete equipment setup before verifying the startup reference."),
  unavailable: t("El equipo no está disponible para verificar la referencia.", "The equipment is unavailable for reference verification."),
};
const failures = {
  startup_disabled: t("Esta instalación no tiene activa la verificación de arranque.", "Startup verification is not enabled on this installation."),
  task_active: t("Hay una tarea en curso. Esperá a que termine antes de verificar el brazo.", "A task is running. Let it finish before verifying the arm."),
  invalid_action: t("No se pudo confirmar la colocación. Volvé a revisar la posición del carro.", "Placement could not be confirmed. Check the carriage position again."),
  reference_geometry: t("Revisá la calibración guardada y las cuatro esquinas de recorrido.", "Check the saved calibration and the four travel corners."),
  bridge_unavailable: openPhone,
  target_unconfirmed: t("El iPhone no confirmó el blanco. Abrí Alfonsito y mantené la pantalla encendida.", "The iPhone did not confirm the target. Open Alfonsito and keep the screen awake."),
  touch_unconfirmed: t("El iPhone no registró el toque. Revisá la punta y la posición del teléfono.", "The iPhone did not register the touch. Check the stylus and phone position."),
  offset_too_large: t("El desplazamiento supera el margen permitido. Revisá la cuna y la esquina de partida.", "The offset exceeds the allowed range. Check the cradle and the starting corner."),
  reference_residual: t("El toque de comprobación quedó fuera de tolerancia. Revisá la posición del teléfono.", "The verification tap fell outside tolerance. Check the phone position."),
  hardware_unavailable: t("Revisá la conexión de la MKS y la cámara.", "Check the MKS and camera connection."),
  reference_cancelled: t("Se interrumpió la verificación.", "Verification was interrupted."),
  attempt_changed: t("La máquina inició otra verificación. Revisá el estado actual.", "The machine started another verification attempt. Check its current state."),
};
let attempt, busy = false, timer;
const manual = value => ["needs_reference", "failed"].includes(value.state) || (value.state === "waiting_bridge" && value.seed === "park");
function display(value) {
  const handoff = value.state === "waiting_bridge" && value.seed === "park";
  el("state").textContent = handoff ? t(
    "Si el carro sigue estacionado, abrí Alfonsito en el iPhone. Si lo moviste mientras estaba apagado, mantené Alfonsito cerrado, colocá el carro en el tope y confirmá aquí antes de abrirlo.",
    "If the carriage is still parked, open Alfonsito on the iPhone. If you moved it while powered off, keep Alfonsito closed, place the carriage at the stop and confirm here before opening it."
  ) : messages[value.state] || messages.unavailable;
  attempt = manual(value) && value.attempt ? value.attempt : null;
  el("manual").hidden = !attempt;
  el("confirm").disabled = busy || !attempt;
  el("setup").hidden = !["unavailable", "setup"].includes(value.state) && value.error !== "reference_geometry";
  el("error").hidden = !value.error;
  el("error").textContent = value.error ? failures[value.error] || t("La máquina informó un error de verificación.", "The machine reported a verification error.") : "";
  const measures = [];
  const format = num => num.toLocaleString(es ? "es" : "en", {maximumFractionDigits:2});
  if (value.state === "ready" || value.state === "failed") {
    const offset = value.offset_mm;
    if (Array.isArray(offset) && offset.length === 2 && offset.every(Number.isFinite)) {
      measures.push(t("Desplazamiento medido", "Measured offset") + " X " + format(offset[0]) + " mm · Y " + format(offset[1]) + " mm.");
    }
    if (Number.isFinite(value.residual_mm)) {
      measures.push(t("Error final ", "Final error ") + format(value.residual_mm) + " mm.");
    }
  }
  el("measure").hidden = measures.length === 0;
  el("measure").textContent = measures.join(" ");
}
async function sync(confirmedAttempt) {
  if (busy) return;
  busy = true;
  clearTimeout(timer);
  el("confirm").disabled = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10000);
  try {
    const options = {cache:"no-store", signal:controller.signal};
    if (confirmedAttempt != null) {
      options.method = "POST";
      options.headers = {"Content-Type":"application/json"};
      options.body = JSON.stringify({action:"verify", at_rear_left:true, attempt:confirmedAttempt});
    }
    const response = await fetch(endpoint, options);
    if (response.status === 401) {
      location.replace("/?lang=" + (es ? "es" : "en") + "&next=%2Freferencia");
      return;
    }
    const value = await response.json();
    if (!response.ok || !messages[value.state]) {
      display({state:"unavailable", error:value.error});
      return;
    }
    display(value);
  } catch {
    display({state:"unavailable"});
  } finally {
    clearTimeout(timeout);
    busy = false;
    el("confirm").disabled = !attempt;
    if (!document.hidden) timer = setTimeout(() => sync(), 1500);
  }
}
el("confirm").addEventListener("click", () => {
  if (attempt && !busy && !document.hidden) sync(attempt);
});
document.addEventListener("visibilitychange", () => {
  clearTimeout(timer);
  if (!document.hidden) sync();
});
sync();
