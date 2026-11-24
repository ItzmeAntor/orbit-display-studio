// Small shared helpers: safe DOM builder, API client, icons, toasts.
import { t } from "./i18n.js";

/** h("div.cls#id", {attrs}, ...children) – never uses innerHTML for data. */
export function h(sel, attrs, ...kids) {
  const m = sel.match(/^([a-z0-9]+)?((?:[.#][\w-]+)*)$/i) || [];
  const el = document.createElement(m[1] || "div");
  for (const part of (m[2] || "").match(/[.#][\w-]+/g) || []) {
    if (part[0] === ".") el.classList.add(part.slice(1));
    else el.id = part.slice(1);
  }
  if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) {
    kids.unshift(attrs);
    attrs = null;
  }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "style" && typeof v === "object") {
      for (const [sk, sv] of Object.entries(v)) sk.startsWith("--") ? el.style.setProperty(sk, sv) : (el.style[sk] = sv);
    }
    else if (k === "html") el.append(svg(v));
    else if (k === "value" && el.tagName === "TEXTAREA") el.value = String(v);
    else if (k in el && k !== "list" && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

const ICONS = {
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  back: '<path d="M19 12H5M11 18l-6-6 6-6"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1 0 1.5-.7 1.5-1.5 0-.8-.6-1.2-.6-2 0-.9.7-1.5 1.6-1.5H17a4 4 0 0 0 4-4c0-5-4-9-9-9z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10" cy="7" r="1"/><circle cx="15" cy="7.5" r="1"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  hdr: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10v4M10 10v4M7 12h3M13 10h1.5a2 2 0 0 1 0 4H13zM18 14v-4h1.2a1.2 1.2 0 0 1 0 2.4H18"/>',
  gpu: '<rect x="3" y="7" width="18" height="10" rx="2"/><circle cx="9" cy="12" r="2.2"/><circle cx="15.5" cy="12" r="2.2"/><path d="M6 17v3M10 17v3M14 17v3M18 17v3"/>',
  heart: '<path d="M20.8 6.6a5 5 0 0 0-8.8-2 5 5 0 0 0-8.8 2c-.7 5 8.8 12 8.8 12s9.5-7 8.8-12z"/>',
  bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  target: '<circle cx="12" cy="12" r="8"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/>',
  motion: '<path d="M3 12h4M5 8h6M4 16h5"/><circle cx="16" cy="12" r="4"/>',
  input: '<path d="M10 17l5-5-5-5M15 12H3M15 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4"/>',
  sound: '<path d="M11 5L6 9H3v6h3l5 4zM16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12"/>',
  power: '<path d="M12 3v9M6.3 7a8 8 0 1 0 11.4 0"/>',
  layers: '<path d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  chip: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  box: '<path d="M21 8l-9-5-9 5 9 5zM3 8v8l9 5 9-5V8M12 13v8"/>',
  code: '<path d="M8 8l-4 4 4 4M16 8l4 4-4 4M14 4l-4 16"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  play: '<path d="M7 4l13 8-13 8z"/>',
  save: '<path d="M5 3h11l3 3v15H5zM8 3v5h7M8 21v-7h8v7"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>',
  upload: '<path d="M12 21V9M7 14l5-5 5 5M4 3h16"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M5 7l1 13h12l1-13M9 7V4h6v3"/>',
  check: '<path d="M5 12l5 5 9-10"/>',
  scan: '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M4 12h16"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
};

export function svg(name, extra = "") {
  const wrap = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  wrap.setAttribute("viewBox", "0 0 24 24");
  wrap.setAttribute("fill", "none");
  wrap.setAttribute("stroke", "currentColor");
  wrap.setAttribute("stroke-width", "2");
  wrap.setAttribute("stroke-linecap", "round");
  wrap.setAttribute("stroke-linejoin", "round");
  wrap.setAttribute("aria-hidden", "true");
  if (extra) wrap.setAttribute("class", extra);
  // Icon markup is a static, trusted constant defined above.
  const tpl = document.createElementNS("http://www.w3.org/2000/svg", "g");
  tpl.innerHTML = ICONS[name] || ICONS.info;
  wrap.append(...tpl.childNodes);
  return wrap;
}

// ------------------------------------------------------------------ API client
let apiKey = sessionStorage.getItem("orbit.key") || "";
const hash = new URLSearchParams(location.hash.slice(1));
if (hash.get("key")) {
  apiKey = hash.get("key");
  sessionStorage.setItem("orbit.key", apiKey);
  hash.delete("key");
  const rest = hash.toString();
  history.replaceState(null, "", location.pathname + location.search + (rest ? "#" + rest : ""));
}

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function api(path, { method = "GET", body, quiet = false } = {}) {
  const headers = { Accept: "application/json" };
  if (apiKey) headers["X-API-Key"] = apiKey;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch (e) {
    const err = new ApiError(0, "offline", t("offline", "Orbit's local service is not reachable."));
    if (!quiet) toast(err.message, "err");
    throw err;
  }
  const isJson = (res.headers.get("Content-Type") || "").includes("json");
  const data = isJson ? await res.json() : await res.text();
  if (!res.ok) {
    if (res.status === 401) {
      const k = prompt(t("apiKeyPrompt", "This Orbit server needs an API key:"));
      if (k) {
        apiKey = k;
        sessionStorage.setItem("orbit.key", k);
        return api(path, { method, body, quiet });
      }
    }
    const err = new ApiError(res.status, data?.error?.code || "error", data?.error?.message || res.statusText);
    if (!quiet) toast(err.message, "err");
    throw err;
  }
  return data;
}
export const get = (p, o) => api(p, o);
export const post = (p, body = {}, o = {}) => api(p, { ...o, method: "POST", body });
export const del = (p, o = {}) => api(p, { ...o, method: "DELETE" });
export const enc = encodeURIComponent;

// ------------------------------------------------------------------ toasts
export function toast(msg, kind = "", title = "") {
  const host = document.getElementById("toasts");
  if (!host) return;
  const el = h("div.toast" + (kind ? "." + kind : ""), { role: kind === "err" ? "alert" : "status" }, h("span.t-dot"), title ? h("b", title) : null, h("span", msg));
  host.append(el);
  while (host.children.length > 3) host.firstChild.remove();
  setTimeout(() => {
    el.classList.add("out");
    setTimeout(() => el.remove(), 320);
  }, kind === "err" ? 5200 : 2600);
}

export function debounce(fn, ms = 120) {
  let id;
  return (...a) => {
    clearTimeout(id);
    id = setTimeout(() => fn(...a), ms);
  };
}

export function throttle(fn, ms = 60) {
  let last = 0, timer, lastArgs;
  return (...a) => {
    lastArgs = a;
    const now = performance.now();
    const run = () => {
      last = performance.now();
      fn(...lastArgs);
    };
    if (now - last >= ms) run();
    else {
      clearTimeout(timer);
      timer = setTimeout(run, ms - (now - last));
    }
  };
}

export function animateNumber(el, to, ms = 500) {
  const from = Number(el.dataset.v ?? el.textContent) || 0;
  el.dataset.v = String(to);
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || from === to) {
    el.textContent = String(to);
    return;
  }
  const t0 = performance.now();
  const step = (now) => {
    const k = Math.min(1, (now - t0) / ms);
    const e = 1 - Math.pow(1 - k, 3);
    el.textContent = String(Math.round(from + (to - from) * e));
    if (k < 1 && el.dataset.v === String(to)) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

export function initials(name) {
  return (name || "?").replace(/[^A-Za-z0-9 ]/g, " ").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
}

export const VENDOR_COLORS = {
  acer: ["#ffd68a", "#ff8a1c", "#9b3a06"], dell: ["#bfe6ff", "#3d9be0", "#0c3d66"], lg: ["#ffc2d1", "#d6336c", "#5c0f2a"],
  samsung: ["#c9d4ff", "#4c6ef5", "#1b2a7a"], asus: ["#ffd0c2", "#e8590c", "#5c1f05"], benq: ["#d0bfff", "#7048e8", "#2b1470"],
  msi: ["#ffc9c9", "#e03131", "#5c0b0b"], internal: ["#e9ecef", "#868e96", "#343a40"], generic: ["#fff3bf", "#fab005", "#5c3d00"],
};
export function vendorGradient(id) {
  const c = VENDOR_COLORS[id] || VENDOR_COLORS.generic;
  return `radial-gradient(circle at 35% 30%, ${c[0]}, ${c[1]} 55%, ${c[2]})`;
}
