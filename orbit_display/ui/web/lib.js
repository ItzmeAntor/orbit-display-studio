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
    if (k === "onclick" && el.tagName === "BUTTON") el.addEventListener("click", (e) => runAction(el, () => v(e)));
    else if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "style" && typeof v === "object") {
      for (const [sk, sv] of Object.entries(v)) sk.startsWith("--") ? el.style.setProperty(sk, sv) : (el.style[sk] = sv);
    }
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

/** Run a button's action: show that it is working, ignore repeat clicks meanwhile, never fail silently. */
export async function runAction(btn, action) {
  if (btn.getAttribute("aria-busy") === "true") return;
  try {
    const r = action();
    if (!(r instanceof Promise)) return;
    btn.setAttribute("aria-busy", "true");
    await r;
  } catch (e) {
    showError(e);
  } finally {
    btn.removeAttribute("aria-busy");
  }
}

/** Toast an error once, even when several layers handle it. */
export function showError(e) {
  if (e?.shown) return;
  if (e && typeof e === "object") e.shown = true;
  toast(e?.message || t("actionFailed", "That didn't work. Please try again."), "err");
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const ta = h("textarea", { value: text, style: { position: "fixed", opacity: "0" } });
    (document.getElementById("sheet") || document.body).append(ta);
    ta.select();
    const ok = document.execCommand("copy");
    ta.remove();
    if (!ok) throw new Error(t("copyFailed", "Couldn't copy. Select the text and press Ctrl+C."));
  }
  toast(t("copied", "Copied"), "ok");
}

const ICONS = {
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1 0 1.5-.7 1.5-1.5 0-.8-.6-1.2-.6-2 0-.9.7-1.5 1.6-1.5H17a4 4 0 0 0 4-4c0-5-4-9-9-9z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10" cy="7" r="1"/><circle cx="15" cy="7.5" r="1"/>',
  undo: '<path d="M8 5L4 9l4 4"/><path d="M4 9h11a5 5 0 0 1 0 10H9"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  target: '<circle cx="12" cy="12" r="8"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/>',
  motion: '<path d="M3 12h4M5 8h6M4 16h5"/><circle cx="16" cy="12" r="4"/>',
  power: '<path d="M12 3v9M6.3 7a8 8 0 1 0 11.4 0"/>',
  layers: '<path d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M5 7l1 13h12l1-13M9 7V4h6v3"/>',
  check: '<path d="M5 12l5 5 9-10"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
};

export function svg(name) {
  const wrap = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  wrap.setAttribute("viewBox", "0 0 24 24");
  wrap.setAttribute("fill", "none");
  wrap.setAttribute("stroke", "currentColor");
  wrap.setAttribute("stroke-width", "2");
  wrap.setAttribute("stroke-linecap", "round");
  wrap.setAttribute("stroke-linejoin", "round");
  wrap.setAttribute("aria-hidden", "true");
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

export async function api(path, { method = "GET", body, quiet = false, timeout = 30000 } = {}) {
  const headers = { Accept: "application/json" };
  if (apiKey) headers["X-API-Key"] = apiKey;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res, data;
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeout);
  try {
    res = await fetch(path, { method, headers, signal: abort.signal, body: body === undefined ? undefined : JSON.stringify(body) });
    data = (res.headers.get("Content-Type") || "").includes("json") ? await res.json() : await res.text();
  } catch (e) {
    const err = abort.signal.aborted
      ? new ApiError(0, "timeout", t("timedOut", "The monitor took too long to answer. Try again."))
      : new ApiError(0, "offline", t("offline", "Orbit stopped answering. Close Orbit from the icon next to the clock, then open it again."));
    if (!quiet) showError(err);
    throw err;
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    if (res.status === 401) {
      const k = prompt(t("apiKeyPrompt", "This Orbit needs a key:"));
      if (k) {
        apiKey = k;
        sessionStorage.setItem("orbit.key", k);
        return api(path, { method, body, quiet });
      }
    }
    const err = new ApiError(res.status, data?.error?.code || "error", data?.error?.message || res.statusText);
    if (!quiet) showError(err);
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
  if (document.documentElement.dataset.motion === "reduce" || from === to) {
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
