const lifetime = 24 * 60 * 60;
const ticketLifetime = 20 * 60;
export const mediaLimit = 90_000_000;
export const mediaTypes = new Map([
  ["image/jpeg", "jpg"],
  ["image/png", "png"],
  ["video/mp4", "mp4"],
  ["video/quicktime", "mov"],
]);
const assetRoute = /^\/api\/media\/([A-Za-z0-9_-]{8,80})(?:\/(retry|remove|confirm))?$/;
const ticketFormat = /^Bearer ([A-Za-z0-9_-]{8,80})\.(\d{1,9})\.(\d{1,12})\.([0-9a-f]{64})$/;
const assets = "SELECT id, name, mime, bytes, sha256, state, created_at, attempt, saved_at FROM media_assets";
const shortcutName = "Entity Media";
const objectKey = id => "incoming/" + id;

export const isMediaShortcut = path => ["/api/bridge/media/import", "/api/bridge/media/saved"].includes(path);

function view(row) {
  const { id, name, mime, bytes, state, created_at, saved_at } = row;
  return { id, name, mime, bytes, state, created_at, saved_at };
}

function matches(item, name, mime, bytes, sha256) {
  return item?.name === name && item.mime === mime && item.bytes === bytes && item.sha256 === sha256;
}

async function upload(request, env, id, now, json, error) {
  const size = request.headers.get("Content-Length") || "";
  const mime = request.headers.get("Content-Type");
  const sha256 = request.headers.get("X-Media-Sha256") || "";
  let name;
  try {
    name = decodeURIComponent(request.headers.get("X-Media-Name") || "").trim();
  } catch {
    return error(400, "media_name");
  }
  if (!name || name.length > 180 || /[\/\\\p{Cc}]/u.test(name)) return error(400, "media_name");
  if (!mediaTypes.has(mime)) return error(415, "media_type");
  const bytes = Number(size);
  if (!/^\d+$/.test(size) || !Number.isSafeInteger(bytes) || !bytes || !request.body) return error(400, "media_size");
  if (bytes > mediaLimit) return error(413, "media_too_large");
  if (!/^[0-9a-f]{64}$/.test(sha256)) return error(400, "media_checksum");

  const db = env.SESSIONS;
  let row = await db.prepare(assets + " WHERE id=?").bind(id).first();
  if (row) {
    return matches(row, name, mime, bytes, sha256) ? json({ media: view(row) }) : error(409, "media_conflict");
  }
  let object;
  try {
    object = await env.MEDIA.put(objectKey(id), request.body, {
      onlyIf: { etagDoesNotMatch: "*" },
      httpMetadata: { contentType: mime },
      customMetadata: { name, sha256 },
      sha256,
    });
  } catch {
    return error(422, "media_upload_failed");
  }
  object ??= await env.MEDIA.head(objectKey(id));
  if (!matches({
    name: object?.customMetadata?.name,
    mime: object?.httpMetadata?.contentType,
    bytes: object?.size,
    sha256: object?.customMetadata?.sha256,
  }, name, mime, bytes, sha256)) return error(409, "media_conflict");
  const created = Math.floor(object.uploaded.getTime() / 1000);
  if (created <= now - lifetime) return error(410, "media_expired");
  await db.batch([
    db.prepare("INSERT OR IGNORE INTO media_assets (id,name,mime,bytes,sha256,created_at) VALUES (?,?,?,?,?,?)")
      .bind(id, name, mime, bytes, sha256, created),
    db.prepare("DELETE FROM media_assets WHERE created_at <= ?").bind(now - 7 * lifetime),
  ]);
  row = await db.prepare(assets + " WHERE id=?").bind(id).first();
  return matches(row, name, mime, bytes, sha256) ? json({ media: view(row) }) : error(409, "media_conflict");
}

export async function nextPhoneMedia(env, now, sign, mediaId = null) {
  const row = await env.SESSIONS.prepare(assets + " WHERE state IN ('waiting','importing') AND created_at > ? AND (? IS NULL OR id=?) ORDER BY created_at, rowid LIMIT 1")
    .bind(now - lifetime, mediaId, mediaId).first();
  if (!row) return null;
  const item = view(row);
  if (row.state === "waiting") {
    const expires = Math.min(now + ticketLifetime, row.created_at + lifetime);
    const ticket = [row.id, row.attempt, expires].join(".");
    const signature = await sign(env.SHORTCUT_KEY, "entity-media-v1:" + ticket);
    item.shortcut = "shortcuts://run-shortcut?" + new URLSearchParams({
      name: shortcutName, input: "text", text: ticket + "." + signature,
    }).toString().replaceAll("+", "%20");
  }
  return item;
}

async function confirmSaved(db, id, attempt, now, json, error) {
  const saved = await db.prepare(
    "UPDATE media_assets SET state='saved', saved_at=COALESCE(saved_at, ?), native_saved=MAX(native_saved, ?) WHERE id=? AND created_at>? AND (? IS NULL OR attempt=?) AND state IN ('importing','saved') RETURNING id",
  ).bind(now, attempt === null ? 0 : 1, id, now - lifetime, attempt, attempt).first();
  return saved ? json({ id, state: "saved" }) : error(409, "media_changed");
}

export async function mediaPortal(request, env, pathname, scope, { json, error, sign }) {
  const match = assetRoute.exec(pathname);
  const inbox = pathname === "/api/media";
  const phone = pathname === "/api/media/phone";
  if (!inbox && !phone && !match) return null;
  if (scope !== "operator" && !(phone && scope === "phone")) return error(403, "operator_required");
  if (request.method !== (inbox || phone ? "GET" : "POST")) return error(405, "method");
  if (!env.MEDIA || !env.SHORTCUT_KEY) return error(503, "media_unavailable");
  const now = Math.floor(Date.now() / 1000);

  if (phone) return json({ media: await nextPhoneMedia(env, now, sign) });
  if (inbox) {
    const { results } = await env.SESSIONS.prepare(assets + " WHERE state!='removed' AND created_at > ? ORDER BY state='saved', CASE WHEN state='saved' THEN -rowid ELSE rowid END LIMIT 30")
      .bind(now - lifetime).all();
    return json({ media: results.map(view) });
  }

  const [, id, operation] = match;
  if (!operation) return upload(request, env, id, now, json, error);
  if (operation === "confirm") return confirmSaved(env.SESSIONS, id, null, now, json, error);
  const [from, to] = operation === "retry" ? ["importing", "waiting"] : ["waiting", "removed"];
  const changed = await env.SESSIONS.prepare(
    "UPDATE media_assets SET state=?, attempt=attempt+1 WHERE id=? AND state=? AND created_at>? RETURNING id",
  ).bind(to, id, from, now - lifetime).first();
  return changed ? json({ id, state: to }) : error(409, "media_changed");
}

export async function mediaShortcut(request, env, url, { json, error, reply, sign, equal }) {
  if (request.method !== "POST") return error(405, "method");
  const origin = request.headers.get("Origin");
  if ((origin !== null && origin !== url.origin) || request.headers.get("Sec-Fetch-Site") === "cross-site") {
    return error(403, "origin");
  }
  const ticket = ticketFormat.exec(request.headers.get("Authorization") || "");
  const language = request.headers.get("Accept-Language") || "";
  const en = language.toLowerCase().startsWith("en");
  if (!ticket) {
    return error(401, "media_ticket_required", en
      ? "Open Alfonsito on this iPhone and tap Save to Photos next to the file."
      : "Abrí Alfonsito en este iPhone y tocá Guardar en Fotos junto al archivo.");
  }
  if (!env.MEDIA || !env.SHORTCUT_KEY) return error(503, "media_unavailable");
  const [, id, attempt, expires, signature] = ticket;
  const now = Math.floor(Date.now() / 1000);
  const expected = await sign(env.SHORTCUT_KEY, "entity-media-v1:" + [id, attempt, expires].join("."));
  if (Number(expires) <= now || !equal(signature, expected)) {
    return error(401, "media_ticket", en
      ? "Return to Alfonsito and tap Save to Photos to get a fresh authorization."
      : "Volvé a Alfonsito y tocá Guardar en Fotos para obtener una autorización nueva.");
  }

  const db = env.SESSIONS;
  if (url.pathname.endsWith("/saved")) return confirmSaved(db, id, Number(attempt), now, json, error);
  const row = await db.prepare(assets + " WHERE id=? AND attempt=? AND created_at>?")
    .bind(id, Number(attempt), now - lifetime).first();
  if (!row || row.state !== "waiting") return error(409, "media_changed");
  const file = await env.MEDIA.get(objectKey(id));
  if (!file) return error(410, "media_expired");
  const claimed = await db.prepare(
    "UPDATE media_assets SET state='importing' WHERE id=? AND attempt=? AND state='waiting' RETURNING id",
  ).bind(id, Number(attempt)).first();
  if (!claimed) {
    await file.body.cancel().catch(() => {});
    return error(409, "media_changed");
  }
  return reply(file.body, 200, row.mime, {
    "Content-Length": String(row.bytes),
    "Content-Disposition": 'attachment; filename="alfonsito.' + mediaTypes.get(row.mime) + '"',
  });
}

// Bind the worker's read-only reference to the exact uploaded bytes. Only the Pi
// receives this credential when the operator adds a task with an attachment.
const referencePath = /^\/api\/bridge\/publication\/([A-Za-z0-9_-]{8,80})\/(state|image)$/;
export const isPublicationReference = path => referencePath.test(path);
async function publicationRow(env, id) {
  if (typeof id !== "string" || !/^[A-Za-z0-9_-]{8,80}$/.test(id)) return null;
  const now = Math.floor(Date.now() / 1000);
  return env.SESSIONS.prepare("SELECT id,name,mime,bytes,sha256,created_at,state,native_saved FROM media_assets WHERE id=? AND created_at>? AND state!='removed' AND mime IN ('image/jpeg','image/png')")
    .bind(id, now - lifetime).first();
}

const publicationToken = (env, row, sign) =>
  sign(env.SHORTCUT_KEY, ["entity-publication-v1", row.id, row.sha256, row.created_at].join(":"));

export async function bindPublication(env, mediaId, sign) {
  const row = await publicationRow(env, mediaId);
  if (!row) return null;
  return { id: row.id, name: row.name, token: await publicationToken(env, row, sign), waiting: row.state === "waiting" };
}

export async function publicationReference(request, env, pathname, { json, error, reply, sign, equal }) {
  if (request.method !== "GET") return error(405, "method");
  const bearer = /^Bearer ([0-9a-f]{64})$/.exec(request.headers.get("Authorization") || "");
  if (!bearer) return error(401, "publication_auth");
  const [, id, kind] = referencePath.exec(pathname);
  const row = await publicationRow(env, id);
  if (!row || !equal(bearer[1], await publicationToken(env, row, sign))) return error(403, "publication_auth");
  if (kind === "state") return json({ id, state: row.state === "saved" && !row.native_saved ? "unconfirmed" : row.state });
  const file = await env.MEDIA.get(objectKey(id));
  if (!file || file.size !== row.bytes) return error(410, "media_expired");
  return reply(file.body, 200, row.mime, { "Content-Length": String(row.bytes) });
}
