function safariInput(action) {
  if (typeof action.url !== "string" || !/^https?:\/\//i.test(action.url) || /[\s\\]/.test(action.url)) return null;
  const url = new URL(action.url);
  return url.username || url.password ? null : action.url;
}

function instagramInput(action) {
  const name = action.username;
  return typeof name === "string" && name.length > 0 && name.length <= 30 && !/[^A-Za-z0-9._]/.test(name) ? name : null;
}

function searchInput(action) {
  if (typeof action.query !== "string" || /\p{Cc}/u.test(action.query)) return null;
  const query = action.query.trim();
  return query && [...query].length <= 200 ? query : null;
}

export const searchShortcuts = ["Instagram", "YouTube", "X"].map(app => ({
  app, kind: app.toLowerCase() + "_search", acceptsClipboard: true, path: app.toLowerCase() + "-search",
  name: "Entity " + app + " Search", input: searchInput,
  es: {
    title: "Buscar en " + app, ready: app + " preparado", checking: "Comprobando búsqueda…",
    manual: "Buscar desde portapapeles", unavailable: "No se pudo comprobar la búsqueda", changed: "La búsqueda ya no está preparada",
  },
  en: {
    title: "Search " + app, ready: app + " ready", checking: "Checking search…",
    manual: "Search from clipboard", unavailable: "Couldn’t check the search", changed: "The search is no longer ready",
  },
}));

export const preparedShortcuts = [
  {
    kind: "safari", path: "safari", name: "Entity Safari", input: safariInput,
    es: {
      title: "Abrir URL en Safari", checking: "Buscando una URL…", ready: "URL preparada", manual: "Ingresar URL a mano",
      unavailable: "No se pudo comprobar la URL", changed: "La URL ya no está preparada",
    },
    en: {
      title: "Open URL in Safari", checking: "Checking for a URL…", ready: "URL ready", manual: "Enter URL manually",
      unavailable: "Couldn’t check the URL", changed: "The URL is no longer ready",
    },
  },
  {
    kind: "instagram_profile", path: "instagram", name: "Entity Instagram", input: instagramInput,
    es: {
      title: "Abrir perfil de Instagram", checking: "Buscando un usuario…", ready: "Perfil preparado", manual: "Ingresar usuario a mano",
      unavailable: "No se pudo comprobar el usuario", changed: "El perfil ya no está preparado",
    },
    en: {
      title: "Open Instagram profile", checking: "Checking for a username…", ready: "Profile ready", manual: "Enter username manually",
      unavailable: "Couldn’t check the username", changed: "The profile is no longer ready",
    },
  },
  ...searchShortcuts,
];

// The phone reads its own clipboard only when that was the requested source.
// An absent or invalid text argument must never launch that fallback.
export function shortcutLaunchURL(shortcut, action) {
  const base = "shortcuts://run-shortcut?name=" + encodeURIComponent(shortcut.name);
  if (Object.hasOwn(action, "source")) {
    if (!shortcut.acceptsClipboard || action.source !== "clipboard" ||
        Object.keys(action).some(key => !["id", "kind", "source"].includes(key))) return null;
    return base;
  }
  const input = shortcut.input(action);
  return input ? base + "&input=text&text=" + encodeURIComponent(input) : null;
}

// These two actions use an authenticated review page before opening a native shortcut.
export const mediaReview = {
  kind:"publish_media", path:"save-photos", review:"/iphone/fotos",
  es:{title:"Guardar en Fotos",ready:"Imagen preparada",manual:"Bandeja de medios",checking:"Comprobando tarea…",
    unavailable:"No se pudo comprobar la imagen",changed:"La imagen ya no está preparada"},
  en:{title:"Save to Photos",ready:"Image ready",manual:"Media inbox",checking:"Checking task…",
    unavailable:"Couldn’t check the image",changed:"The image is no longer ready"},
};
export const cleanReview = {
  kind:"clean_photos", path:"clean-photos", review:"/iphone/limpiar",
  es:{title:"Limpiar galería",ready:"Limpieza preparada",manual:"Revisar limpieza",checking:"Comprobando tarea…",
    unavailable:"No se pudo comprobar la limpieza",changed:"La limpieza ya no está preparada"},
  en:{title:"Clean gallery",ready:"Cleanup ready",manual:"Review cleanup",checking:"Checking task…",
    unavailable:"Couldn’t check cleanup",changed:"Cleanup is no longer ready"},
};
