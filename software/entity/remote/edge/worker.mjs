import { cleanReview, mediaReview, preparedShortcuts, shortcutLaunchURL } from "./phone-actions.mjs";
import { cleanPhotosPage, referencePage, tasksPage, cameraPage, homePage, loginPage, mediaPage, phoneActionsPage, phoneMediaPage, shortcutsPage, phoneOfflinePage, phonePairPage, phoneHead, bridgeActionLinks } from "./views.mjs";

import { approvePhone, phonePairing, PHONE_LIFETIME } from "./pairing.mjs";
import { bindPublication, isPublicationReference, publicationReference, isMediaShortcut, mediaPortal, mediaShortcut, nextPhoneMedia } from "./media.mjs";

const COOKIE = "__Host-entity_session";
const WEEK = 7 * 24 * 60 * 60;
const MAX_BYTES = 16384;
const utf8 = new TextEncoder();
const hosts = new Set(["entity.livinginacat.world", "entity-alfonsito.pages.dev"]);
const phoneEntries = new Set(["/iphone", "/iphone/limpiar", "/iphone/acciones", "/iphone/fotos", "/bridge", "/jugar", "/atajos"]);
const entryPages = new Set(["/", "/entity/", "/setup-hardware", "/entity/travel", "/referencia", "/control", "/camara", "/tareas", "/medios", ...phoneEntries]);
const actionStatePath = "/entity/api/phone/action";
const profileClipboardPath = "/iphone/portapapeles/usuario";
const shortcutLaunches = new Map(preparedShortcuts.map(shortcut => ["/iphone/acciones/" + shortcut.path, shortcut]));
const bridgeSocket = "/api/bridge/socket";
const phoneReads = new Set([...phoneEntries, actionStatePath, ...shortcutLaunches.keys(), bridgeSocket, "/api/bridge/state", "/pulse.js", "/pulse.css", "/sentient.svg", "/space-grotesk.ttf"]);
const phoneWrites = new Set(["/iphone/fotos", "/iphone/limpiar", "/api/bridge/screen-dimension", "/api/bridge/touch", "/api/bridge/tapped", "/api/phone"]);
const shortcutMethods = new Map([["/api/bridge/screenshot", "POST"], ["/api/bridge/clipboard", "GET"]]);
const MAX_SCREENSHOT_BYTES = 10 * 1024 * 1024;
const flags = "Path=/; Secure; HttpOnly; SameSite=Lax";
const baseHeaders = {
  "Cache-Control": "private, no-store",
  "Strict-Transport-Security": "max-age=31536000",
  // Native form POSTs need their same-origin Origin header to pass the CSRF check.
  "Referrer-Policy": "same-origin",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "X-Robots-Tag": "noindex, nofollow, noarchive",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
};
const portalCsp = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'";
// The pre-existing local setup wizard and LCD use inline scripts and styling.
const deviceCsp = portalCsp.replace("script-src 'self'", "script-src 'self' 'unsafe-inline'").replace("style-src 'self'", "style-src 'self' 'unsafe-inline'");

function reply(body, status, type, extra = {}) {
  return new Response(body, {
    status, headers: { ...baseHeaders, "Content-Type": type, "Content-Security-Policy": portalCsp, ...extra },
  });
}
function html(body, status = 200) {
  return reply(body, status, "text/html; charset=utf-8");
}
function error(status, code, message) {
  return reply(JSON.stringify({ error: code, message }), status, "application/json");
}
function json(body) {
  return reply(JSON.stringify(body), 200, "application/json");
}
function redirect(location, cookie) {
  const headers = { Location: location };
  if (cookie) headers["Set-Cookie"] = cookie;
  return reply(null, 303, "text/plain", headers);
}
function hex(bytes) {
  return Array.from(new Uint8Array(bytes), value => value.toString(16).padStart(2, "0")).join("");
}
function unhex(string) {
  return Uint8Array.from(string.match(/../g) ?? [], byte => parseInt(byte, 16));
}
export async function derive(password, salt) {
  const material = await crypto.subtle.importKey("raw", utf8.encode(password), "PBKDF2", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({
    name: "PBKDF2", hash: "SHA-256", salt: unhex(salt), iterations: 100000,
  }, material, 256));
}
function sameBytes(left, right) {
  if (left.length !== right.length) return false;
  let different = 0;
  for (let i = 0; i < left.length; i++) different |= left[i] ^ right[i];
  return different === 0;
}
function cookieToken(request, name) {
  const raw = (request.headers.get("Cookie") || "").split(";")
    .map(part => part.trim()).find(part => part.startsWith(name + "="))?.slice(name.length + 1);
  return raw && /^[0-9a-f]{64}$/.test(raw) ? raw : null;
}
const tokenHash = async token => hex(await crypto.subtle.digest("SHA-256", utf8.encode(token)));
const randomToken = () => hex(crypto.getRandomValues(new Uint8Array(32)));
const sessionCookie = (token, age) => COOKIE + "=" + token + "; " + flags + "; Max-Age=" + age;
async function readBody(request, limit = MAX_BYTES) {
  if (Number(request.headers.get("Content-Length")) > limit) return null;
  const reader = request.body?.getReader();
  if (!reader) return new Uint8Array();
  const chunks = [];
  let size = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > limit) { await reader.cancel(); return null; }
    chunks.push(value);
  }
  const result = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { result.set(chunk, offset); offset += chunk.length; }
  return result;
}
function destination(value, lang) {
  return (entryPages.has(value) ? value : "/") + "?lang=" + lang;
}
async function login(request, env, url, lang) {
  const key = request.headers.get("CF-Connecting-IP") || "direct";
  const next = entryPages.has(url.searchParams.get("next")) ? url.searchParams.get("next") : "/";
  if (!(await env.LOGIN_LIMIT.limit({ key })).success) return html(loginPage(lang, next, "rate"), 429);
  if (!request.headers.get("Content-Type")?.startsWith("application/x-www-form-urlencoded")) return error(415, "form_required");
  const body = await readBody(request);
  if (body === null) return error(413, "too_large");
  const fields = new URLSearchParams(new TextDecoder().decode(body));
  const username = (fields.get("username") ?? "").trim();
  const candidate = fields.get("password") ?? "";
  // For an unknown name, verify against a fallback row so failures do the same
  // PBKDF2 work. A completely unconfigured installation still reports 503.
  const account = await env.SESSIONS.prepare(`
    SELECT username, salt, verifier FROM operator WHERE id = COALESCE(
      (SELECT id FROM operator WHERE username = ?),
      (SELECT id FROM operator LIMIT 1)
    )
  `).bind(username).first();
  if (!account) return html(loginPage(lang, next, "unavailable"), 503);
  if (candidate.length > 256) return html(loginPage(lang, next, "wrong"), 401);
  const digest = await derive(candidate, account.salt);
  if (!sameBytes(digest, unhex(account.verifier)) || username !== account.username) {
    return html(loginPage(lang, next, "wrong"), 401);
  }
  const raw = randomToken();
  const hash = await tokenHash(raw);
  const now = Math.floor(Date.now() / 1000);
  const scope = phoneEntries.has(next) ? "phone" : "operator";
  const age = scope === "phone" ? PHONE_LIFETIME : WEEK;
  await env.SESSIONS.batch([
    env.SESSIONS.prepare("DELETE FROM sessions WHERE expires <= ?").bind(now),
    env.SESSIONS.prepare("INSERT INTO sessions(token_hash,expires,scope) VALUES(?,?,?)").bind(hash, now + age, scope),
  ]);
  return redirect(destination(next, lang), sessionCookie(raw, age));
}
async function sign(secret, value) {
  const key = await crypto.subtle.importKey("raw", utf8.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", key, utf8.encode(value)));
}
async function shortcutCredential(env, path) {
  if (!env.SHORTCUT_KEY) throw new Error("Shortcut key unavailable");
  return "Bearer " + await sign(env.SHORTCUT_KEY, "entity-shortcut-v1:" + path);
}
const mediaResponses = { json, error, reply, sign, equal: (left, right) => sameBytes(utf8.encode(left), utf8.encode(right)) };
function offline(lang, path) {
  if (phoneEntries.has(path)) return html(phoneOfflinePage(lang, path), 503);
  return entryPages.has(path) ? html(homePage(lang, true), 503) : error(503, "device_offline");
}

let availabilityCheck;
let availabilityUntil = 0;
function deviceTraining(env) {
  if (!env.ALFONSITO) return false;
  if (Date.now() < availabilityUntil) return availabilityCheck;
  availabilityUntil = Date.now() + 15_000;
  availabilityCheck = (async () => {
    try {
      // The sign-in page exposes a notice only. Session and queue details stay private.
      const response = await env.ALFONSITO.fetch("http://127.0.0.1:8052/entity/state", {
        headers: { "X-Entity-Relay": env.RELAY_KEY },
        redirect: "manual", signal: AbortSignal.timeout(2000),
      });
      if (!response.ok) return true;
      const state = await response.json();
      return state.hardware?.arm === false || state.readiness?.reason === "arm_disconnected";
    } catch {
      return true;
    }
  })();
  return availabilityCheck;
}
const profileShortcut = preparedShortcuts.find(shortcut => shortcut.kind === "instagram_profile");
const manualProfileTitles = [
  /^(?:abrí|abre|abra|abrir) (?:el perfil de )?@([^ ]+) en Instagram[.!]?$/i,
  /^open (?:the profile of )?@([^ ]+) on Instagram[.!]?$/i,
];

function manualProfileUsername(title) {
  if (typeof title !== "string" || title.length > 128 || /[\u0000-\u001f\u007f\u2028\u2029]/.test(title)) return null;
  for (const grammar of manualProfileTitles) {
    const name = grammar.exec(title)?.[1];
    if (name && !name.startsWith(".") && !name.endsWith(".")) return profileShortcut.input({username:name});
  }
  return null;
}

async function profileClipboard(request, env, url, lang) {
  const none = () => reply(null, 204, "application/json");
  const origin = request.headers.get("Origin");
  if ((origin && origin !== url.origin) || request.headers.get("Sec-Fetch-Site") === "cross-site") return error(403, "origin");
  async function pi(path) {
    const upstream = new URL(path, url);
    const result = await visitDevice(new Request(upstream), env, upstream, lang);
    if (!result.ok) throw new Error("unavailable");
    return result.json();
  }
  try {
    // The operator snapshot includes an explicit null instruction only on a manual MCP lease.
    const state = await pi("/entity/api/tasks");
    if (!Object.hasOwn(state, "current")) throw new Error("unavailable");
    const current = state.current;
    if (!current || current.state !== "running" || current.control !== "running") return none();
    if (!Number.isSafeInteger(current.id) || current.id < 1) throw new Error("unavailable");
    let username;
    if (current.instructions === null) {
      username = manualProfileUsername(current.title);
    } else if (typeof current.instructions === "string") {
      // The typed route rechecks the runnable task. A task change between reads invalidates this result.
      const result = await pi(actionStatePath);
      if (!Object.hasOwn(result, "action")) throw new Error("unavailable");
      const action = result.action;
      if (action?.kind !== "instagram_profile" || action.id !== current.id) return none();
      username = profileShortcut.input(action);
      if (!username) throw new Error("unavailable");
    } else {
      throw new Error("unavailable");
    }
    return username ? json({task_id:current.id, username}) : none();
  } catch {
    return error(503, "device_unavailable");
  }
}
async function openBridgeSocket(request, env, url, session) {
  if (request.method !== "GET" || url.search || request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
    return error(400, "websocket");
  }
  if (request.headers.get("Origin") !== url.origin || request.headers.get("Sec-Fetch-Site") === "cross-site") {
    return error(403, "origin");
  }
  const lease = Math.min(60, session.expires - Math.floor(Date.now()/1000));
  if (!Number.isInteger(lease) || lease <= 0) return error(401, "sign_in");
  try {
    // Do not forward browser cookies, credentials or arbitrary headers.
    const response = await env.ALFONSITO.fetch("http://127.0.0.1:8052" + bridgeSocket, {
      headers: { "X-Entity-Relay": env.RELAY_KEY, "X-Entity-Bridge-Lease": String(lease), Upgrade: "websocket" },
      redirect: "manual", signal: AbortSignal.timeout(70000),
    });
    return response.status === 101 && response.webSocket ? response : error(503, "bridge_unavailable");
  } catch {
    return error(503, "bridge_unavailable");
  }
}
async function visitDevice(request, env, url, lang) {
  const isPage = entryPages.has(url.pathname);
  const timeout = request.method === "POST" ? 90000 : isPage ? 60000 : 12000;
  const options = {
    method: request.method, redirect: "manual", headers: { "X-Entity-Relay": env.RELAY_KEY },
    signal: AbortSignal.timeout(timeout),
  };
  if (request.method === "POST") {
    const screenshot = url.pathname === "/api/bridge/screenshot";
    const body = await readBody(request, screenshot ? MAX_SCREENSHOT_BYTES : MAX_BYTES);
    if (body === null) return error(413, "too_large");
    options.body = body;
    if (url.pathname === "/entity/api/tasks") {
      let task;
      try { task = JSON.parse(new TextDecoder().decode(body)); } catch { return error(400, "invalid_task"); }
      if (task && typeof task === "object" && Object.hasOwn(task, "publication")) return error(400, "invalid_task");
      if (task?.action === "add" && Object.hasOwn(task, "media_id")) {
        try {
          const publication = await bindPublication(env, task.media_id, sign);
          if (!publication) return error(409, "publication_media_unavailable");
          delete task.media_id;
          options.body = JSON.stringify({ ...task, publication });
        } catch { return error(503, "media_unavailable"); }
      }
    }
    options.headers["Content-Type"] = screenshot ? request.headers.get("Content-Type") || "application/octet-stream" : "application/json";
  }
  try {
    const target = "http://127.0.0.1:8052" + url.pathname + url.search;
    const upstream = await env.ALFONSITO.fetch(target, options);
    if (upstream.status >= 502 || (upstream.status >= 300 && upstream.status < 400 && upstream.status !== 304)) return offline(lang, url.pathname);
    if (upstream.ok && ["/iphone", "/jugar"].includes(url.pathname) && upstream.headers.get("Content-Type")?.startsWith("text/html")) {
      const media = url.pathname === "/iphone" && env.MEDIA
        ? '<link rel="stylesheet" href="/ui/iphone-media.css"><script defer src="/ui/iphone-media.js"></script>' : "";
      let page = await upstream.text();
      if (url.pathname === "/iphone") {
        page = page.replace('<p id="msg-status"', bridgeActionLinks + '<p id="msg-status"')
          .replace("</head>", '<link rel="stylesheet" href="/ui/phone-actions.css?v=4"></head>');
      }
      page = page.replace("</head>", phoneHead + '<script defer src="/ui/iphone-ready.js"></script>' + media + "</head>");
      const csp = url.pathname === "/iphone"
        ? deviceCsp.replace("connect-src 'self'", "connect-src 'self' wss://" + url.host) : deviceCsp;
      return reply(page, 200, "text/html; charset=utf-8", { "Content-Security-Policy": csp });
    }
    if (upstream.ok && ["/entity/", "/entity/travel", "/setup-hardware", "/control"].includes(url.pathname)
        && upstream.headers.get("Content-Type")?.startsWith("text/html")) {
      const back = `<nav class="entity-home-nav" aria-label="${lang === "es" ? "Navegación" : "Navigation"}"><a href="/?lang=${lang}">← ${lang === "es" ? "Volver al inicio" : "Back to dashboard"}</a></nav>`;
      const page = (await upstream.text()).replace("</head>", '<link rel="stylesheet" href="/ui/dashboard-nav.css"></head>')
        .replace(/<body(?:\s[^>]*)?>/i, (body) => body + back);
      return reply(page, 200, "text/html; charset=utf-8", {"Content-Security-Policy": deviceCsp});
    }
    // Return the payload only. Internal cookies, headers and redirects stay on the Pi.
    return reply([204, 205, 304].includes(upstream.status) ? null : upstream.body, upstream.status, upstream.headers.get("Content-Type") || "application/octet-stream", {
      "Content-Security-Policy": deviceCsp,
    });
  } catch {
    return offline(lang, url.pathname);
  }
}
async function currentTaskAction(request, env, url, lang, shortcut) {
  const origin = request.headers.get("Origin");
  if ((origin && origin !== url.origin) || request.headers.get("Sec-Fetch-Site") === "cross-site") return {failure:error(403, "origin")};
  const id = url.searchParams.get("task");
  const changed = () => html(phoneActionsPage(lang, "changed", shortcut), 409);
  const unavailable = () => html(phoneActionsPage(lang, "unavailable", shortcut), 503);
  if (!/^[1-9]\d*$/.test(id || "")) return {failure:changed()};
  const statusUrl = new URL(actionStatePath, url);
  const latest = await visitDevice(new Request(statusUrl), env, statusUrl, lang);
  try {
    if (!latest.ok) return {failure:unavailable()};
    const {action} = await latest.json();
    if (action?.kind !== shortcut.kind || !Number.isSafeInteger(action.id) || String(action.id) !== id) return {failure:changed()};
    return {action};
  } catch {
    return {failure:unavailable()};
  }
}

function nativeShortcut(target) {
  return reply(null, 303, "text/plain", { Location: target, "Referrer-Policy": "no-referrer" });
}

async function launchShortcut(request, env, url, lang, shortcut) {
  const {action, failure} = await currentTaskAction(request, env, url, lang, shortcut);
  if (failure) return failure;
  try {
    const target = shortcutLaunchURL(shortcut, action);
    if (target) return nativeShortcut(target);
  } catch { /* Invalid native input. */ }
  return html(phoneActionsPage(lang, "unavailable", shortcut), 503);
}

async function reviewTaskAction(request, env, url, lang, shortcut) {
  const {action, failure} = await currentTaskAction(request, env, url, lang, shortcut);
  if (failure) return failure;
  if (shortcut === cleanReview) {
    return request.method === "POST" ? nativeShortcut("shortcuts://run-shortcut?name=Entity%20Clean%20Photos")
      : html(cleanPhotosPage(lang, action.id));
  }
  try {
    if (!env.MEDIA || !env.SHORTCUT_KEY || typeof action.media_id !== "string" || !/^[A-Za-z0-9_-]{8,80}$/.test(action.media_id)) {
      return html(phoneActionsPage(lang, "unavailable", shortcut), 503);
    }
    const media = await nextPhoneMedia(env, Math.floor(Date.now()/1000), sign, action.media_id);
    if (!media || media.id !== action.media_id) return html(phoneActionsPage(lang, "changed", shortcut), 409);
    if (request.method === "POST") {
      if (url.searchParams.get("media") !== media.id || !media.shortcut) return html(phoneActionsPage(lang, "changed", shortcut), 409);
      return nativeShortcut(media.shortcut);
    }
    return html(phoneMediaPage(lang, media, false, action.id));
  } catch {
    return html(phoneActionsPage(lang, "unavailable", shortcut), 503);
  }
}
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const lang = url.searchParams.get("lang") === "en" ? "en" : "es";
    if (url.protocol !== "https:" || !hosts.has(url.hostname)) return error(404, "not_found");
    if (!["GET", "POST", "HEAD"].includes(request.method)) return error(405, "method");
    if (isPublicationReference(url.pathname)) {
      try { return await publicationReference(request, env, url.pathname, mediaResponses); }
      catch { return error(503, "media_unavailable"); }
    }
    if (isMediaShortcut(url.pathname)) {
      try {
        return await mediaShortcut(request, env, url, mediaResponses);
      } catch {
        return error(503, "media_unavailable");
      }
    }
    if (shortcutMethods.has(url.pathname)) {
      if (request.method !== shortcutMethods.get(url.pathname)) return error(405, "method");
      const origin = request.headers.get("Origin");
      if ((origin !== null && origin !== url.origin) || request.headers.get("Sec-Fetch-Site") === "cross-site") return error(403, "origin");
      const given = request.headers.get("Authorization") || "";
      if (!/^Bearer [0-9a-f]{64}$/.test(given)) return error(401, "shortcut_auth");
      if (!env.SHORTCUT_KEY) return error(503, "shortcut_unavailable");
      const expected = await shortcutCredential(env, url.pathname);
      if (!sameBytes(utf8.encode(given), utf8.encode(expected))) return error(401, "shortcut_auth");
      return visitDevice(request, env, url, lang);
    }
    const isAuthForm = url.pathname === "/auth/login" || url.pathname === "/auth/logout";
    if (isAuthForm && request.method === "GET") {
      const next = url.searchParams.get("next");
      return redirect("/?lang=" + lang + (entryPages.has(next) ? "&next=" + encodeURIComponent(next) : ""));
    }
    if (request.method === "POST" && (request.headers.get("Origin") !== url.origin ||
        request.headers.get("Sec-Fetch-Site") === "cross-site")) {
      if (isAuthForm && request.headers.get("Accept")?.includes("text/html")) {
        const next = url.searchParams.get("next");
        return html(loginPage(lang, entryPages.has(next) ? next : "/", "retry"), 403);
      }
      return error(403, "origin");
    }
    if (url.pathname === "/auth/login" && request.method === "POST") return login(request, env, url, lang);
    const raw = cookieToken(request, COOKIE);
    const hash = raw && await tokenHash(raw);
    if (url.pathname === "/auth/logout" && request.method === "POST") {
      if (hash) await env.SESSIONS.prepare("DELETE FROM sessions WHERE token_hash=?").bind(hash).run();
      return redirect("/?lang=" + lang, COOKIE + "=; " + flags + "; Max-Age=0");
    }
    const signedIn = hash && await env.SESSIONS.prepare("SELECT scope, expires FROM sessions WHERE token_hash=? AND expires>?")
      .bind(hash, Math.floor(Date.now()/1000)).first();
    if (request.method === "POST" && ["/iphone/pair/start", "/iphone/pair/status"].includes(url.pathname)) {
      if (signedIn) return reply('{"linked":true}', 200, "application/json");
      return phonePairing(request, env, { cookieToken, tokenHash, flags, reply, error, randomToken, sessionCookie });
    }
    if (url.pathname === "/iphone" && !signedIn && request.method === "GET") {
      const next = url.searchParams.get("next");
      return html(phonePairPage(lang, phoneEntries.has(next) ? next : "/iphone"));
    }
    if (url.pathname === "/bridge" && request.method === "GET") return redirect(destination("/iphone", lang));
    if (url.pathname === "/" && (request.method === "GET" || request.method === "HEAD")) {
      if (request.method === "HEAD") return html(null);
      const next = entryPages.has(url.searchParams.get("next")) ? url.searchParams.get("next") : "/";
      if (!signedIn) return html(loginPage(lang, next, "", !phoneEntries.has(next) && await deviceTraining(env)));
      if (next !== "/" && (signedIn.scope === "operator" || phoneEntries.has(next))) return redirect(destination(next, lang));
      if (signedIn.scope === "phone") return html(loginPage(lang, next));
      return html(homePage(lang));
    }
    if (!signedIn) {
      if (request.method === "GET" && [cleanReview.review,mediaReview.review].includes(url.pathname) && url.searchParams.has("task")) {
        return redirect("/?lang=" + lang + "&next=%2Fiphone%2Facciones");
      }
      return entryPages.has(url.pathname) && request.method === "GET"
        ? redirect("/?lang=" + lang + "&next=" + encodeURIComponent(url.pathname)) : error(401, "sign_in");
    }
    if (request.method === "HEAD") return error(405, "method");
    if (url.pathname === profileClipboardPath) {
      if (request.method !== "GET") return error(405, "method");
      if (!["phone", "operator"].includes(signedIn.scope)) return error(403, "scope");
      return profileClipboard(request, env, url, lang);
    }
    if (url.pathname === "/atajos" && request.method === "GET") return html(shortcutsPage(lang, signedIn.scope));
    const credential = /^\/atajos\/autorizacion\/(screenshot|clipboard)$/.exec(url.pathname);
    if (credential && request.method === "POST") {
      if (!env.SHORTCUT_KEY) return error(503, "shortcut_unavailable");
      return reply(await shortcutCredential(env, "/api/bridge/" + credential[1]), 200, "text/plain; charset=utf-8");
    }
    if (url.pathname.startsWith("/api/media")) {
      try {
        return await mediaPortal(request, env, url.pathname, signedIn.scope, mediaResponses) || error(404, "not_found");
      } catch {
        return error(503, "media_unavailable");
      }
    }
    if (signedIn.scope !== "operator" && !(request.method === "GET" ? phoneReads : phoneWrites).has(url.pathname)) {
      return error(403, "operator_required");
    }
    if (url.pathname === bridgeSocket) return openBridgeSocket(request, env, url, signedIn);
    if (url.pathname === cleanReview.review || url.pathname === mediaReview.review) {
      if (url.searchParams.has("task")) {
        const shortcut = url.pathname === cleanReview.review ? cleanReview : mediaReview;
        return reviewTaskAction(request, env, url, lang, shortcut);
      }
      if (request.method !== "GET") return error(405, "method");
    if (url.pathname === cleanReview.review) return html(cleanPhotosPage(lang));
    }
    if (url.pathname === "/iphone/acciones" && request.method === "GET") return html(phoneActionsPage(lang));
    const shortcut = shortcutLaunches.get(url.pathname);
    if (shortcut && request.method === "GET") return launchShortcut(request, env, url, lang, shortcut);
    if (url.pathname === "/referencia" && request.method === "GET") return html(referencePage(lang));
    if (url.pathname === "/tareas" && request.method === "GET") return html(tasksPage(lang));
    if (url.pathname === "/medios" && request.method === "GET") return html(mediaPage(lang));
    if (url.pathname === "/iphone/fotos" && request.method === "GET") {
      try {
        if (!env.MEDIA || !env.SHORTCUT_KEY) return html(phoneMediaPage(lang, null, true), 503);
        const item = await nextPhoneMedia(env, Math.floor(Date.now() / 1000), sign);
        return html(phoneMediaPage(lang, item));
      } catch {
        return html(phoneMediaPage(lang, null, true), 503);
      }
    }
    if (url.pathname === "/camara" && request.method === "GET") {
      return reply(cameraPage(lang), 200, "text/html; charset=utf-8", {
        "Content-Security-Policy": portalCsp.replace("img-src 'self' data:", "img-src 'self' data: blob:"),
      });
    }
    if (url.pathname === "/operator/pair-phone" && request.method === "POST") {
      return approvePhone(request, env, { readBody, error, reply });
    }
    return visitDevice(request, env, url, lang);
  },
};
