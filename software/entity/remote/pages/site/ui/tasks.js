import { conservativePoll } from "./visible-poll.js?v=conservative-1";
import { taskControls } from "./task-controls.js";
import { readinessDisplay } from "./readiness.js";

const updateReadiness = readinessDisplay(document, fetch);

const es = document.documentElement.lang === "es";
const tr = (spanish, english) => es ? spanish : english;
const byId = id => document.getElementById(id);
const input = byId("instructions"), mode = byId("timing"), date = byId("scheduled");
const submit = byId("submit-task"), feedback = byId("task-feedback");
const training = byId("training-notice");
const media = byId("publication-media");
const storage = "entity-task-draft-v1";
const labels = {
  queued: tr("En cola","Queued"), running: tr("En curso","Running"), done: tr("Completada","Completed"),
  failed: tr("Fallida","Failed"), cancelled: tr("Eliminada de la cola","Removed from queue"),
  interrupted: tr("Interrumpida","Interrupted"),
};
const errors = {
  invalid_publication: tr("Con una imagen adjunta, indicá «Publicá esta imagen en Instagram».", "With an attached image, enter “Post this image on Instagram.”"),
  publication_media_unavailable: tr("Elegí una imagen pendiente de Entity Media.", "Choose a waiting image from Entity Media."),
  publication_media_reserved: tr("Esa imagen ya está vinculada a otra publicación.", "That image is already attached to another post."),
  past_time: tr("Elegí una fecha y hora futuras.","Choose a future date and time."),
  invalid_time: tr("Revisá la fecha y hora.","Check the date and time."),
  invalid_task: tr("Escribí entre 1 y 2000 caracteres.","Enter 1 to 2000 characters."),
  queue_changed: tr("La cola cambió. Revisá el orden actualizado.","The queue changed. Check the refreshed order."),
  request_conflict: tr("Esta solicitud ya tiene otro contenido. Editá el texto y reintentá.","This request already has different content. Edit the text and retry."),
  device_offline: tr("No se pudo llegar a Alfonsito. Tu borrador sigue aquí.","Could not reach Alfonsito. Your draft is still here."),
  sign_in: tr("Tu sesión venció. Volvé al inicio para ingresar.","Your session expired. Return to the dashboard to sign in."),
  operator_required: tr("Ingresá con la cuenta de operador.","Sign in with the operator account."),
  execution_error: tr("La ejecución se detuvo. Revisá la conexión del equipo y del proveedor.","Execution stopped. Check equipment and provider connectivity."),
  provider_declined: tr("El proveedor declinó la tarea.","The provider declined the task."),
  action_failed: tr("Alfonsito no pudo completar esa acción.","Alfonsito could not complete the action."),
  unconfirmed: tr("Alfonsito no pudo confirmar el resultado.","Alfonsito could not verify the result."),
  limit: tr("Se alcanzó el límite de tiempo o de acciones.","The time or action limit was reached."),
};
let key = crypto.randomUUID(), online = false, busy = false, stamp = "", revision = 0, current = null;
const activeTask = taskControls(document, body => mutate(body, "", true));
const draft = () => ({text:input.value,mode:mode.value,at:date.value,mediaId:media.value,mediaName:media.value ? media.selectedOptions[0]?.textContent : "",key});
function save() { try { sessionStorage.setItem(storage,JSON.stringify(draft())); } catch {} }
function load() {
  try {
    const d=JSON.parse(sessionStorage.getItem(storage));
    if (!d || typeof d.text !== "string") return;
    if (d.mediaId) {
      media.add(new Option(d.mediaName || d.mediaId, d.mediaId));
      media.value=d.mediaId;
    }
    input.value=d.text; mode.value=d.mode==="later"?"later":"now"; date.value=d.at||""; key=d.key||key;
  } catch {}
}
async function refreshMedia() {
  if (document.hidden) return;
  try {
    const response = await fetch("/api/media", {cache:"no-store"});
    if (!response.ok) return;
    const {media:items} = await response.json();
    if (document.hidden) return;
    const selected = media.value;
    const previous = media.selectedOptions[0];
    const options = items.filter(item => item.state === "waiting" && item.mime.startsWith("image/"))
      .map(item => new Option(item.name, item.id));
    if (selected && previous && !options.some(option => option.value === selected)) options.push(previous);
    media.replaceChildren(media.options[0], ...options);
    media.value = selected;
  } catch { /* The ordinary task composer also works while the media inbox is offline. */ }
}
function timing() {
  const later=mode.value==="later";
  byId("schedule-field").hidden=!later; date.required=later;
  submit.textContent=later?tr("Programar tarea","Schedule task"):tr("Agregar a la cola","Add to queue");
  submit.disabled=!online||busy||training?.hidden===false;
  activeTask.lock(busy);
}
function el(name,txt,cls) {
  const node=document.createElement(name);
  if (txt!==undefined) node.textContent=txt;
  if (cls) node.className=cls;
  return node;
}
const dateFormat = new Intl.DateTimeFormat(es?"es-CR":"en",{dateStyle:"medium",timeStyle:"short"});
function detail(row,meta) {
  const box=el("div",undefined,"queue-detail");
  box.append(el("p",row.instructions||row.title,"queue-title"));
  if (meta) box.append(el("p",meta,"queue-meta"));
  return box;
}
function resultText(value) {
  return value?.startsWith("@") && Object.hasOwn(errors, value.slice(1)) ? errors[value.slice(1)] : value;
}
function lastResult(row) {
  if (row.result === "@operator_stopped") return detail(row, tr("Detenida por el operador", "Stopped by operator"));
  const result = row.result || "";
  const [marker] = result.split("\n", 1);
  if (row.state === "failed" && (marker === "@home_unconfirmed_done" || marker === "@home_unconfirmed_failed")) {
    const original = resultText(result.slice(marker.length + 1));
    const work = marker === "@home_unconfirmed_done" ? tr("Objetivo cumplido", "Goal completed") : tr("Objetivo sin confirmar", "Goal unconfirmed");
    const box = detail(row, [work, original].filter(Boolean).join(" · "));
    box.append(el("p", tr("Tarea fallida · No se pudo confirmar el regreso a Inicio.", "Task failed · The return to the Home Screen could not be verified."), "queue-meta"));
    return box;
  }
  return detail(row, [labels[row.state], resultText(result)].filter(Boolean).join(" · "));
}
function draw(view) {
  online=true; current=view.current; activeTask.show(view);
  updateReadiness(view);
  timing();
  const next=JSON.stringify([view.queue,view.current,view.last,view.action]);
  if(next===stamp)return;
  stamp=next;
  const focusId=document.activeElement?.dataset.queueKey;
  const waiting=byId("waiting-tasks");
  waiting.replaceChildren();
  byId("empty-queue").hidden=!!view.queue.length;
  view.queue.forEach((row,i)=>{
    const item=el("li",undefined,"queue-item");
    const time=row.run_at?dateFormat.format(row.run_at*1000):tr("Turno disponible","Next available turn");
    item.append(detail(row,(i+1)+". "+time+(row.instructions?"":tr(" · Cliente MCP"," · MCP client"))));
    const actions=el("div",undefined,"queue-actions");
    const buttons=[
      ["up","↑",tr("Subir","Move up"),view.queue[i-1]],
      ["down","↓",tr("Bajar","Move down"),view.queue[i+1]],
      ["remove",tr("Eliminar","Remove"),tr("Eliminar","Remove"),row],
    ];
    for(const [kind,symbol,label,other] of buttons){
      const button=el("button",symbol,"small");
      button.type="button"; button.disabled=!other; button.dataset.queueKey=row.id+"-"+kind;
      button.setAttribute("aria-label",label+" · "+row.title); button.title=label;
      button.addEventListener("click",()=>mutate(kind==="remove"?{action:kind,id:row.id}:{action:"move",id:row.id,neighbor:other.id,direction:kind},
        kind==="remove"?tr("Tarea eliminada.","Task removed."):tr("Orden actualizado.","Order updated.")));
      actions.append(button);
    }
    item.append(actions); waiting.append(item);
  });
  if(focusId) [...waiting.querySelectorAll("button")].find(b=>b.dataset.queueKey===focusId&&!b.disabled)?.focus({preventScroll:true});
  const last=view.last; byId("last-section").hidden=!last;
  if(last) {
    const result = lastResult(last);
    if (last.state !== "done" && ["share_attempted","published","cleaning","cleaned"].includes(last.publication_stage)) {
      const stage = last.publication_stage;
      const note = stage === "share_attempted"
        ? tr("Se intentó compartir. Revisá Instagram antes de repetir la publicación.", "Sharing was attempted. Check Instagram before posting again.")
        : stage === "cleaned"
          ? tr("Publicación y limpieza de Fotos confirmadas.", "Instagram post and Photos cleanup confirmed.")
          : tr("La publicación está confirmada. Queda pendiente verificar la limpieza de Fotos.", "Instagram post confirmed. Photos cleanup still needs verification.");
      result.append(el("p", note, "queue-meta"));
    }
    byId("last-task").replaceChildren(result);
  }
}
async function api(body, signal) {
  const resp=await fetch("/entity/api/tasks",body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),cache:"no-store"}:{cache:"no-store",signal});
  let data;try{data=await resp.json();}catch{throw Error("device_offline");}
  if(!resp.ok)throw Error(data.error||"device_offline");
  return data;
}
function unavailable(e) {
  online=false; current=null; activeTask.show(null); timing();
  updateReadiness(null, errors[e.message] || errors.device_offline);
}
async function refresh(signal) {
  if(busy || document.hidden)return;
  const ticket=++revision;
  try{const view=await api(undefined, signal);if(ticket===revision && !signal.aborted)draw(view);}
  catch(e){if(ticket===revision && !signal.aborted)unavailable(e);}
}
async function mutate(body,notice,control = false) {
  if(busy||!online||(body.action==="add" && training?.hidden===false))return;
  busy=true;revision++;timing();
  const formSnapshot=JSON.stringify(draft());
  let updated = false;
  try{
    const view=await api(body);
    if(body.action==="add" && formSnapshot===JSON.stringify(draft())) {
      media.value="";input.value="";mode.value="now";date.value="";key=crypto.randomUUID();save();
    }
    draw(view); updated = true;
    if (!control) feedback.textContent=notice;
  }catch(e){
    if (!control) feedback.textContent=errors[e.message]||errors.device_offline;
    if(e.message==="device_offline"||e.message==="sign_in"||e instanceof TypeError)unavailable(e);
    if (control) throw e;
  }finally{busy=false;timing();if (!control || !updated) await poll();else poll.retime();}
}
load(); timing(); refreshMedia();
window.addEventListener("focus", refreshMedia);
byId("zone").textContent=Intl.DateTimeFormat().resolvedOptions().timeZone;
for(const field of [input,mode,date,media])field.addEventListener("input",()=>{key=crypto.randomUUID();feedback.textContent="";timing();save();});
byId("composer").addEventListener("submit",e=>{
  e.preventDefault();
  const instructions=input.value.trim();
  if(!instructions){feedback.textContent=errors.invalid_task;input.focus();return;}
  const run_at=mode.value==="later"?Math.floor(new Date(date.value).getTime()/1000):null;
  if(run_at!==null&&(!Number.isFinite(run_at)||run_at<=Date.now()/1000)){feedback.textContent=errors.past_time;date.focus();return;}
  save();mutate({action:"add",request_id:key,instructions,run_at,...(media.value ? {media_id:media.value} : {})},run_at?tr("Tarea programada.","Task scheduled."):tr("Tarea agregada.","Task added."));
});
const poll = conservativePoll(document, window, refresh, {
  interval: 3000, available: () => online,
  active: () => Boolean(current && current.control !== "paused"),
});
