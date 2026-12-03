const hosts = new Set(["entity.livinginacat.world", "entity-alfonsito.pages.dev"]);
const publicAssets = new Set(["/ui/portal.css", "/ui/portal.js", "/ui/tasks.js", "/ui/dashboard-nav.css", "/ui/camera.js", "/ui/shortcuts.js", "/ui/iphone.webmanifest", "/ui/iphone-qr.png", "/ui/alfonsito-180.png", "/ui/alfonsito-192.png", "/ui/alfonsito-512.png", "/ui/iphone-pair.js", "/ui/iphone-ready.js", "/ui/reconnect.js", "/ui/sentient.svg", "/ui/space-grotesk.ttf", "/ui/OFL.txt"]);
for (const path of ["/ui/media.js", "/ui/iphone-media.css", "/ui/iphone-media.js", "/ui/iphone-username.js", "/ui/entity-media.shortcut", "/ui/entity-safari.shortcut", "/ui/entity-instagram.shortcut", "/ui/phone-actions.js", "/ui/phone-actions.css", "/ui/capture-feed.js", "/ui/task-controls.js", "/ui/visible-poll.js", "/ui/readiness.js", "/ui/reference.js"]) {
  publicAssets.add(path);
}

publicAssets.add("/ui/alfonsito-training.webp");

const shortcutDownloads = new Map([
  ["/ui/entity-clean-photos.shortcut", "Entity Clean Photos.shortcut"],
  ["/ui/entity-safari.shortcut", "Entity Safari.shortcut"],
  ["/ui/entity-media.shortcut", "Entity Media.shortcut"],
  ["/ui/entity-instagram.shortcut", "Entity Instagram.shortcut"],
  ...["Instagram", "YouTube", "X"].map(app => ["/ui/entity-" + app.toLowerCase() + "-search.shortcut", "Entity " + app + " Search.shortcut"]),
]);

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!hosts.has(url.hostname)) return new Response("Not found", { status: 404 });
    if (url.pathname === "/ui/entity-instagram-post.shortcut" && ["GET", "HEAD"].includes(request.method)) {
      const lang = url.searchParams.get("lang") || request.headers.get("Accept-Language") || "es";
      const guide = new URL("/atajos", url);
      guide.searchParams.set("lang", /^en\b/i.test(lang) ? "en" : "es");
      guide.hash = "entity-instagram-post";
      return new Response(null, {status: 302, headers: {"Location": guide.href, "Cache-Control": "no-store"}});
    }
    const filename = shortcutDownloads.get(url.pathname);
    if ((publicAssets.has(url.pathname) || filename) && ["GET", "HEAD"].includes(request.method)) {
      const asset = await env.ASSETS.fetch(request);
      if (!filename || !asset.ok) return asset;
      const download = new Response(asset.body, asset);
      download.headers.set("Cache-Control", "public, max-age=0, must-revalidate");
      download.headers.set("Content-Disposition", 'attachment; filename="' + filename + '"');
      return download;
    }
    return env.OPERATOR.fetch(request);
  },
};
