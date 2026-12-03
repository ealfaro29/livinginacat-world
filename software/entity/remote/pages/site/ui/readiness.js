export function showReadiness(document, view, connectionError = "") {
  const state = document.getElementById("task-connection");
  const panel = document.getElementById("task-readiness");
  const link = document.getElementById("readiness-setup");
  if (!panel || !state || !link) return;
  const es = document.documentElement.lang === "es";
  const t = (spanish, english) => es ? spanish : english;
  const reasons = {
    arm_disconnected: [t("El brazo MKS está desconectado.", "The MKS arm is disconnected."), t("Revisar conexión del brazo", "Check arm connection")],
    camera_disconnected: [t("La cámara está desconectada.", "The camera is disconnected."), t("Revisar conexión de la cámara", "Check camera connection")],
    startup_reference: [t("Falta comprobar la referencia de arranque.", "The startup reference needs verification."), t("Ver referencia de arranque", "View startup reference")],
    reference_unconfirmed: [t("Falta confirmar la posición de referencia del brazo.", "The arm’s reference position needs confirmation."), t("Verificar la referencia del brazo", "Verify the arm reference")],
    calibration_required: [t("La calibración del equipo está pendiente de verificación.", "The equipment calibration needs verification."), t("Revisar calibración", "Review calibration")],
    setup_incomplete: [t("La configuración del equipo está incompleta.", "Equipment setup is incomplete."), t("Continuar configuración", "Continue setup")],
    not_ready: [t("El equipo aún no está listo. El servidor no indica qué falta.", "The equipment is not ready. The server has not reported what is missing."), t("Revisar configuración", "Review setup")],
    unknown: [t("El servidor no informa si el equipo está listo para tareas.", "The server has not reported whether the equipment is ready for tasks."), t("Revisar configuración", "Review setup")],
    ready: [t("Listo para tareas", "Ready for tasks")],
    offline: [connectionError || t("No se pudo consultar el estado de Alfonsito.", "Could not reach Alfonsito to check readiness.")],
  };

  let reason = "offline";
  if (view) {
    const reported = view.readiness;
    if (reported && typeof reported.ready === "boolean") {
      if (reported.ready) reason = "ready";
      else reason = ["arm_disconnected", "camera_disconnected", "startup_reference", "reference_unconfirmed", "calibration_required", "setup_incomplete"].includes(reported.reason)
        ? reported.reason : "not_ready";
    } else if (view.hardware?.arm === false) reason = "arm_disconnected";
    else if (view.hardware?.camera === false) reason = "camera_disconnected";
    // Legacy /tasks reports queue readiness. /entity/state's hardware.ready
    // alone cannot confirm the arm reference or calibration verification.
    else if (view.ready === true) reason = "ready";
    else if (view.ready === false || view.hardware?.ready === false) reason = "not_ready";
    else reason = "unknown";
  }

  const [message, action] = reasons[reason];
  const training = document.getElementById("training-notice");
  if (training) training.hidden = reason !== "offline" && reason !== "arm_disconnected";
  panel.dataset.reason = reason;
  if (state.textContent !== message) state.textContent = message;
  link.hidden = !action;
  if (action) {
    link.textContent = action;
    const reference = reason === "startup_reference" || reason === "reference_unconfirmed";
    link.href = (reference ? "/referencia" : "/setup-hardware") + "?lang=" + (es ? "es" : "en")
      + (reason === "calibration_required" ? "&calibrate=1" : "");
  }
}

// Older portal snapshots omit the diagnostic reason. Read the hardware status
// only for an unresolved snapshot, at most once per ten seconds and never in parallel.
export function readinessDisplay(document, fetch) {
  let latest, cached, loading = false, nextCheck = 0, generation = 0;
  function display(status) {
    let reason;
    if (status?.arm === false) reason = "arm_disconnected";
    else if (status?.camera === false) reason = "camera_disconnected";
    else if (status?.origin_pinned === false) reason = "reference_unconfirmed";
    else if (status?.calibrated === false) reason = "calibration_required";
    else if (status?.ready === false && status.calibrated === true && status.origin_pinned === true) reason = "setup_incomplete";
    else if (latest?.hardware?.ready === true && latest.ready !== false &&
             status?.ready === true && status.arm === true && status.camera === true &&
             status.origin_pinned === true && status.calibrated === true) reason = "ready";
    showReadiness(document, reason ? {...latest, readiness:{ready:reason === "ready", reason}} : latest);
  }
  return function update(view, error) {
    latest = view;
    if (!view || typeof view.readiness?.ready === "boolean" || view.ready === true
        || view.hardware?.arm === false || view.hardware?.camera === false) {
      generation++;
      cached = undefined;
      nextCheck = 0;
      showReadiness(document, view, error);
      return;
    }
    display(cached);
    if (loading || Date.now() < nextCheck) return;
    nextCheck = Date.now() + 10000;
    const version = generation;
    loading = true;
    (async () => {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 5000);
      try {
        const response = await fetch("/api/status", {cache:"no-store", signal:controller.signal});
        if (!response.ok) throw Error("status_unavailable");
        const status = await response.json();
        if (version !== generation) return;
        cached = status;
        display(status);
      } catch {
        // Keep the primary snapshot's message when diagnostics are unreachable.
        if (version === generation) { cached = undefined; display(); }
      } finally { clearTimeout(timeout); loading = false; }
    })();
  };
}
