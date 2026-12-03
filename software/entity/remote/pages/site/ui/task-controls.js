// Both operator pages render the same controls from their existing status poll.
export function taskControls(document, send) {
  const el = id => document.getElementById(id);
  const es = document.documentElement.lang === "es";
  const t = (spanish, english) => es ? spanish : english;
  const title = el("task-control-title"), state = el("task-control-state"), feedback = el("task-control-feedback");
  const pause = el("task-pause"), stop = el("task-stop");
  if (!pause || !stop) return {show() {}, lock() {}};
  const changed = t("La tarea cambió. Revisá la tarea actual.", "The task changed. Check the current task.");
  const gestures = new Map();
  let snapshot, locked = false, sending = false;
  const actions = {
    peek: t("Observar pantalla", "Observe screen"), screenshot: t("Captura del iPhone", "iPhone screenshot"),
    tap: t("Toque", "Tap"), double_tap: t("Toque doble", "Double tap"), long_press: t("Pulsación larga", "Long press"),
    swipe: t("Deslizar", "Swipe"), home_screen: t("Ir a Inicio", "Go to Home"), entity_tap_home_shortcut: t("Tocar el atajo guardado", "Tap saved shortcut"), entity_open_profile_shortcuts: t("Abrir Clipboard y ProfileGram", "Open Clipboard and ProfileGram"), entity_home_fast: t("Volver a Inicio y verificar", "Return to Home and verify"),
    entity_replay_profilegram: t("Abrir perfil de Instagram con gestos guardados", "Open Instagram profile with saved gestures"),
    entity_replay_instagram_post: t("Abrir Nueva publicación en Instagram", "Open New post in Instagram"),
    entity_open_photos_fast: t("Abrir Fotos", "Open Photos"), go_back: t("Volver", "Go back"),
    force_quit: t("Cerrar aplicación", "Close app"), unlock_phone: t("Desbloquear", "Unlock"),
    send_to_clipboard: t("Copiar al portapapeles", "Copy to clipboard"), sequence: t("Secuencia", "Sequence"),
  };

  function label(node, value) {
    if (node.textContent !== value) node.textContent = value;
  }
  function statusText() {
    if (snapshot === undefined) return t("Consultando estado…", "Checking status…");
    if (snapshot === null) return t("Sin conexión", "Offline");
    if (snapshot.current === null) return t("Alfonsito está en reposo.", "Alfonsito is idle.");
    switch (snapshot.current?.control) {
      case "running": return t("En curso", "Running");
      case "paused": return t("En pausa", "Paused");
      case "pausing": return snapshot.action
        ? t("Terminando el gesto en curso para pausar.", "Finishing the current gesture before pausing.") : t("Pausando…", "Pausing…");
      case "stopping": return snapshot.action
        ? t("Terminando el gesto en curso para detener la tarea.", "Finishing the current gesture before stopping.") : t("Deteniendo la tarea…", "Stopping the task…");
      default: return t("Los controles de tarea no están disponibles.", "Task controls are unavailable.");
    }
  }
  function render() {
    const current = snapshot?.current;
    const control = current?.control;
    const valid = Number.isSafeInteger(current?.id) && current.id > 0;
    const blocked = locked || sending || !valid;
    label(title, current?.instructions || current?.title || "");
    title.hidden = !title.textContent;
    label(state, statusText());
    const activity = el("task-control-action");
    const action = current && snapshot.action || "";
    label(activity, Object.hasOwn(actions, action) ? actions[action] : action);
    activity.hidden = !activity.textContent;
    label(pause, control === "paused" ? t("Reanudar tarea", "Resume task") : t("Pausar tarea", "Pause task"));
    pause.disabled = blocked || !["running", "paused"].includes(control);
    stop.disabled = blocked || !["running", "pausing", "paused"].includes(control);
    pause.dataset.action = control === "paused" ? "resume" : "pause";
    stop.dataset.action = "stop";
    pause.dataset.taskId = stop.dataset.taskId = valid ? String(current.id) : "";
  }
  for (const button of [pause, stop]) {
    const target = () => ({id: Number(button.dataset.taskId), action: button.dataset.action});
    // A poll may replace the active task between pressing and releasing a button.
    button.addEventListener("pointerdown", () => gestures.set(button, target()));
    button.addEventListener("keydown", event => {
      if (!event.repeat && (event.key === "Enter" || event.key === " ")) gestures.set(button, target());
    });
    button.addEventListener("pointercancel", () => gestures.delete(button));
    button.addEventListener("click", async () => {
      const shown = target();
      const requested = gestures.get(button) || shown;
      gestures.delete(button);
      if (button.disabled) return;
      if (shown.id !== requested.id || shown.action !== requested.action) {
        label(feedback, changed);
        return;
      }
      sending = true;
      label(feedback, ""); render();
      try {
        await send(requested);
        if (requested.action === "stop" && snapshot?.current?.id !== requested.id) {
          label(feedback, t("Tarea detenida.", "Task stopped."));
        }
      } catch (error) {
        label(feedback, ["task_changed", "queue_changed"].includes(error.message) ? changed
          : t("No se pudo confirmar el cambio. Revisá el estado de la tarea.", "Could not confirm the change. Check the task status."));
      } finally { sending = false; render(); }
    });
  }
  return {
    show(view) { snapshot = view; render(); },
    lock(value) { locked = value; render(); },
  };
}
