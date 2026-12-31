// Orbit Display Studio — main stage controller.
import { Scene } from "./scene.js";
import { h, svg, get, post, enc, toast, throttle, animateNumber, initials, vendorGradient } from "./lib.js";
import { t, setLang, applyStaticStrings } from "./i18n.js";
import { PAGES, lookName } from "./pages.js";
import { initPerf } from "./perf.js";

export const state = { about: null, monitors: [], mon: null };

const $ = (s) => document.querySelector(s);
const app = $("#app");
const scene = new Scene($("#scene"));
const heroValue = $("#heroValue");
const ring = $("#ring");
const ruler = $("#ruler");
const pill = $("#rulerPill");
let pending = null;
let lastInput = -1e9; // when the user last moved the brightness, so a late reply can't undo it

// ------------------------------------------------------------------ layout sync
// The particle ring must sit exactly behind the DOM ring at every window size,
// and the ruler pill must track its tick — re-measure on resize, scroll and layout changes.
const canvas = $("#scene");
let layoutQueued = false;
function syncLayout() {
  if (layoutQueued) return;
  layoutQueued = true;
  requestAnimationFrame(() => {
    layoutQueued = false;
    const c = canvas.getBoundingClientRect();
    const r = ring.getBoundingClientRect();
    scene.setAnchor(r.left - c.left + r.width / 2, r.top - c.top + r.height / 2, r.width * 0.36);
    if (pending !== null) paintRuler(pending);
  });
}
const layoutObserver = new ResizeObserver(syncLayout);
for (const el of [app, ring, document.querySelector(".ruler-wrap"), canvas]) layoutObserver.observe(el);
window.addEventListener("resize", syncLayout);
app.addEventListener("scroll", syncLayout, { passive: true });
matchMedia("(max-width: 860px)").addEventListener("change", syncLayout);

// ------------------------------------------------------------------ ruler
const TICKS = 64;
for (let i = 0; i < TICKS; i++) {
  const f = i / (TICKS - 1);
  const wave = 0.35 + 0.65 * Math.abs(Math.sin(f * 9.3) * Math.cos(f * 3.1 + 0.6));
  ruler.append(h("i", { style: { height: `${10 + wave * 34}px` } }));
}

function paintRuler(v) {
  const kids = ruler.children;
  const cur = Math.round((v / 100) * (TICKS - 1));
  for (let i = 0; i < kids.length; i++) {
    kids[i].classList.toggle("on", i <= cur);
    kids[i].classList.toggle("cur", i === cur);
  }
  const rr = ruler.getBoundingClientRect();
  const wr = ruler.parentElement.getBoundingClientRect();
  const x = rr.left - wr.left + rr.width * (0.02 + 0.96 * (v / 100));
  pill.style.left = `${x}px`;
  ruler.setAttribute("aria-valuenow", String(v));
}

// ------------------------------------------------------------------ brightness model
const pushBrightness = throttle(async (v) => {
  if (!state.mon) return;
  try {
    await post(`/api/v1/monitors/${enc(state.mon.monitor_id)}/brightness?async=true`, { value: v }, { quiet: true });
  } catch (e) {
    toast(e.message, "err");
  }
}, 70);

export function setHero(v, { push = false } = {}) {
  if (push && !state.mon) return;
  v = Math.max(0, Math.min(100, Math.round(v)));
  pending = v;
  animateNumber(heroValue, v, push ? 120 : 350);
  pill.textContent = `${v}%`;
  paintRuler(v);
  scene.setIntensity(0.12 + (v / 100) * 0.88);
  ring.setAttribute("aria-valuenow", String(v));
  if (push) {
    lastInput = performance.now();
    pushBrightness(v);
  }
}

function dragValue(el, onValue) {
  el.addEventListener("pointerdown", (e) => {
    if (!state.mon) return;
    el.setPointerCapture(e.pointerId);
    document.body.classList.add("dragging");
    onValue(e, true);
    const move = (ev) => onValue(ev, false);
    const up = () => {
      document.body.classList.remove("dragging");
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
      setTimeout(refreshBrightness, 900);
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
  });
}

dragValue(ruler, (e) => {
  const r = ruler.getBoundingClientRect();
  const f = (e.clientX - r.left - r.width * 0.02) / (r.width * 0.96);
  setHero(f * 100, { push: true });
});

let ringStart = null;
dragValue(ring, (e, first) => {
  const r = ring.getBoundingClientRect();
  const ang = Math.atan2(e.clientY - (r.top + r.height / 2), e.clientX - (r.left + r.width / 2));
  if (first) {
    ringStart = { ang, v: pending ?? 50 };
    return;
  }
  let d = ang - ringStart.ang;
  if (d > Math.PI) d -= Math.PI * 2;
  if (d < -Math.PI) d += Math.PI * 2;
  const v = ringStart.v + (d / (Math.PI * 2)) * 100;
  setHero(v, { push: true });
  ringStart = { ang, v: Math.max(0, Math.min(100, v)) }; // measure from here, so turning past the end does nothing
});

for (const el of [ring, ruler]) {
  el.addEventListener("wheel", (e) => {
    e.preventDefault();
    setHero((pending ?? 50) + (e.deltaY < 0 ? 2 : -2), { push: true });
  }, { passive: false });
  el.addEventListener("keydown", (e) => {
    const step = e.shiftKey ? 10 : 1;
    const map = { ArrowUp: step, ArrowRight: step, ArrowDown: -step, ArrowLeft: -step, PageUp: 10, PageDown: -10 };
    if (e.key in map) setHero((pending ?? 50) + map[e.key], { push: true });
    else if (e.key === "Home") setHero(0, { push: true });
    else if (e.key === "End") setHero(100, { push: true });
    else return;
    e.preventDefault();
  });
}

/** No number is better than a wrong one. */
function noBrightness(text) {
  pending = null;
  delete heroValue.dataset.v;
  heroValue.textContent = "–";
  pill.textContent = text;
}

export async function refreshBrightness() {
  if (!state.mon) return;
  const id = state.mon.monitor_id;
  const asked = performance.now();
  try {
    const b = await get(`/api/v1/monitors/${enc(id)}/brightness`, { quiet: true });
    if (state.mon?.monitor_id !== id) return; // switched to another screen meanwhile
    if (b.supported === false) return noBrightness(t("cantRead", "Can't read the brightness"));
    if (lastInput < asked - 400 && !document.body.classList.contains("dragging")) setHero(b.brightness);
  } catch {
    noBrightness(t("cantRead", "Can't read the brightness"));
  }
}

// ------------------------------------------------------------------ monitors
function avatarFor(m, el) {
  el.replaceChildren();
  el.style.background = vendorGradient(m?.vendor_id);
  el.append(m?.is_internal ? svg("monitor") : document.createTextNode(initials(m?.vendor_name || m?.friendly_name)));
  if (state.monitors.length > 1) el.append(h("span.count", String(state.monitors.length)));
}

function splitName(m) {
  const vendor = m.vendor_name && !m.vendor_name.startsWith("Generic") ? m.vendor_name.split(" / ")[0] : "";
  let model = m.friendly_name || m.device_name;
  if (vendor && model.toLowerCase().startsWith(vendor.toLowerCase())) model = model.slice(vendor.length).trim();
  return [vendor || model, vendor ? model : ""];
}

export async function loadMonitors(refresh = false) {
  const res = await get(`/api/v1/monitors?fast=true${refresh ? "&refresh=true" : ""}`, { quiet: !refresh });
  state.monitors = res.monitors;
  const saved = localStorage.getItem("orbit.monitor");
  const keep = state.mon && state.monitors.find((m) => m.monitor_id === state.mon.monitor_id);
  state.mon = keep || state.monitors.find((m) => m.monitor_id === saved) || state.monitors[0] || null;
  renderMonitor();
}

export function selectMonitor(id) {
  const m = state.monitors.find((x) => x.monitor_id === id);
  if (!m) return;
  state.mon = m;
  localStorage.setItem("orbit.monitor", id);
  renderMonitor();
  refreshAll();
}

function renderMonitor() {
  const m = state.mon;
  const [a, b] = m ? (m.is_internal ? [t("laptop", "Laptop"), t("screen", "screen")] : splitName(m)) : [t("noScreen", "No screen"), ""];
  $("#vendorName").textContent = a;
  $("#modelName").textContent = b;
  avatarFor(m, $("#avatar"));
  $("#monitorBtn").setAttribute("aria-label", `${t("chooseScreen", "Choose a screen")}: ${m ? m.friendly_name : ""}`);
  $("#statusLed").classList.toggle("demo", !!state.about?.demo);
  if (!m) {
    $("#statusText").textContent = t("noScreenHelp", "No screen found. Check the cable, then press the name at the top right and choose “Find screens again”.");
    noBrightness(t("noScreen", "No screen"));
    $("#gamingChip").textContent = "–";
    return;
  }
  scene.setSpeed(m.refresh_hz);
  $("#statusText").textContent = `${m.width} × ${m.height} · ${Math.round(m.refresh_hz)} Hz${state.about?.demo ? " · " + t("demoMode", "Demo") : ""}`;
  $("#gamingChip").textContent = `${Math.round(m.refresh_hz)} Hz`;
}

// ------------------------------------------------------------------ cards
async function refreshCards() {
  try {
    const { profiles, active } = await get("/api/v1/profiles", { quiet: true });
    $("#looksChip").textContent = active ? lookName(active) : t("looksCount", "{n} looks").replace("{n}", profiles.length);
  } catch { /* offline: the brightness label says so */ }
}

// ------------------------------------------------------------------ sheet navigation
const backdrop = $("#sheetBackdrop");
const sheet = $("#sheet");
const body = $("#sheetBody");
const stack = [];
let lastFocus = null;

export function openSheet(name, params = {}) {
  lastFocus = document.activeElement;
  stack.length = 0;
  backdrop.hidden = false;
  scene.hold("sheet", true);
  push(name, params);
  document.addEventListener("keydown", sheetKeys);
}

/** how: "forward" (new page), "back", or "refresh" (same page again: stay where the reader is). */
export function push(name, params = {}, how = "forward") {
  const page = PAGES[name];
  if (!page) return;
  if (how === "forward") stack.push({ name, params });
  $("#sheetTitle").textContent = t(page.key || name, page.title);
  sheet.classList.toggle("wide", !!page.wide);
  $("#sheetBack").hidden = stack.length < 2;
  const host = h("div.page." + how, { "aria-busy": "true" });
  const scroll = body.scrollTop;
  if (how !== "refresh") { body.replaceChildren(host); body.scrollTop = 0; }
  const ctx = { state, push, pop: () => host.isConnected && pop(), refreshAll, loadMonitors, params, rerender: () => host.isConnected && push(name, params, "refresh") };
  let touched = false;
  for (const type of ["pointerdown", "keydown", "wheel"]) host.addEventListener(type, () => { touched = true; }, { passive: true });
  ctx.recheck = async (url, shown) => {
    if (how !== "forward") return;
    const key = (d) => JSON.stringify(d.controls.map((c) => [c.key, c.available, c.value]));
    const now = await get(url, { quiet: true }).catch(() => null);
    if (now && host.isConnected && !touched && key(now) !== key(shown)) ctx.rerender();
  };
  Promise.resolve().then(() => page.render(ctx, host)).catch((e) => {
    e.shown = true;
    host.replaceChildren(h("div.empty", h("p", e.message || t("actionFailed", "That didn't work. Please try again.")), h("button.btn", { onclick: () => push(name, params, "back") }, t("tryAgain", "Try again"))));
  }).finally(() => {
    host.removeAttribute("aria-busy");
    if (how === "refresh" && stack.at(-1)?.name === name && !backdrop.hidden) { // swap only when the new content is ready: nothing blinks or jumps
      body.replaceChildren(host);
      body.scrollTop = scroll;
    }
  });
  if (how !== "refresh") setTimeout(() => (sheet.querySelector("[autofocus]") || $("#sheetClose")).focus(), 30);
}

export function pop() {
  if (stack.length < 2) return closeSheet();
  stack.pop();
  const top = stack[stack.length - 1];
  push(top.name, top.params, "back");
}

export function closeSheet() {
  backdrop.hidden = true;
  scene.hold("sheet", false);
  body.replaceChildren();
  document.removeEventListener("keydown", sheetKeys);
  lastFocus?.focus?.();
  refreshAll();
}

function sheetKeys(e) {
  if (e.key === "Escape") {
    e.preventDefault();
    stack.length > 1 ? pop() : closeSheet();
  } else if (e.key === "Tab") {
    const f = [...sheet.querySelectorAll("button:not([disabled]):not([hidden]),input:not([disabled]),select,textarea,[tabindex='0']")].filter((x) => x.offsetParent);
    if (!f.length) return;
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
}

$("#sheetClose").addEventListener("click", closeSheet);
$("#sheetBack").addEventListener("click", pop);
backdrop.addEventListener("mousedown", (e) => e.target === backdrop && closeSheet());
for (const el of document.querySelectorAll("[data-open]")) {
  el.addEventListener("click", (e) => {
    e.stopPropagation();
    openSheet(el.dataset.open);
  });
}

// ------------------------------------------------------------------ monitor popover
const pop$ = $("#monitorPop");
function closePop() {
  if (pop$.hidden) return;
  const inside = pop$.contains(document.activeElement);
  pop$.hidden = true;
  $("#monitorBtn").setAttribute("aria-expanded", "false");
  if (inside) $("#monitorBtn").focus();
}
$("#monitorBtn").addEventListener("click", (e) => {
  e.stopPropagation();
  if (!pop$.hidden) return closePop();
  pop$.replaceChildren(
    ...state.monitors.map((m) => {
      const mini = h("span.mini", { style: { background: vendorGradient(m.vendor_id) } }, m.is_internal ? svg("monitor") : initials(m.vendor_name));
      return h("button.mon-row" + (m.monitor_id === state.mon?.monitor_id ? ".sel" : ""), { onclick: () => { closePop(); selectMonitor(m.monitor_id); } },
        mini, h("span", h("b", m.is_internal ? t("laptopScreen", "Laptop screen") : m.friendly_name), h("small", `${m.width} × ${m.height} · ${Math.round(m.refresh_hz)} Hz`)));
    }),
    h("div.pop-foot",
      state.monitors.length > 1 ? h("button.btn-dark", { onclick: async () => { const v = pending ?? 50; closePop(); const r = await post("/api/v1/monitors/sync-brightness", { value: v }); if (!r.ok) throw new Error(t("someFailed", "Not every screen answered. Please try again.")); toast(t("synced", "All screens are at {v}% now").replace("{v}", v), "ok"); } }, t("syncAll", "Same brightness on all")) : null,
      h("button.btn-dark", { onclick: async () => { closePop(); await loadMonitors(true); refreshAll(); toast(t("found", "{n} screens found").replace("{n}", state.monitors.length), "ok"); } }, t("redetect", "Find screens again"))),
  );
  pop$.hidden = false;
  $("#monitorBtn").setAttribute("aria-expanded", "true");
  pop$.querySelector("button")?.focus();
});
document.addEventListener("click", (e) => { if (!pop$.contains(e.target)) closePop(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closePop(); });
$("#helpBtn").addEventListener("click", () => openSheet("help"));
$("#settingsBtn").addEventListener("click", () => openSheet("settings"));
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === ",") { e.preventDefault(); openSheet("settings"); } // Ctrl+, opens Settings
});

// ------------------------------------------------------------------ safety banner (keep / revert)
let safetyTimer = null;
/** asked: when the change was requested. The countdown on the other side started before the screen had switched. */
export function showSafety(timer, asked = performance.now(), onDone = () => {}) {
  if (!timer?.token) return;
  const el = $("#safety");
  const end = asked + timer.timeout_sec * 1000;
  const close = async (kept) => {
    clearInterval(safetyTimer);
    el.hidden = true;
    toast(kept ? t("kept", "Changes kept") : t("reverted", "Back to how it was"), "ok");
    await loadMonitors(true).catch(() => {});
    refreshAll();
    onDone();
  };
  const tick = () => {
    const left = Math.max(0, (end - performance.now()) / 1000);
    $("#safetyCount").textContent = String(Math.ceil(left));
    if (left <= 0) {
      clearInterval(safetyTimer);
      setTimeout(() => close(false), 800); // the screen needs a moment to switch back
    }
  };
  clearInterval(safetyTimer);
  safetyTimer = setInterval(tick, 200);
  el.hidden = false;
  tick();
  $("#safetyKeep").onclick = async () => {
    clearInterval(safetyTimer);
    const r = await post("/api/v1/safety/confirm", { token: timer.token }).catch(() => null);
    close(r?.status === "confirmed"); // too late counts as "no"
  };
  $("#safetyRevert").onclick = async () => {
    clearInterval(safetyTimer);
    await post("/api/v1/safety/revert", { token: timer.token }).catch(() => null);
    close(false);
  };
  $("#safetyKeep").focus();
}

// ------------------------------------------------------------------ events / polling
/** The desktop app calls this when its window goes to the tray or comes back: draw and ask for nothing meanwhile. */
let away = false;
window.orbitAway = (on) => {
  if (away === on) return away;
  away = on;
  document.documentElement.toggleAttribute("data-away", on);
  scene.hold("away", on);
  if (!on) {
    lastEvent = -1; // what happened meanwhile was already shown on the desktop
    loadMonitors().then(refreshAll).catch(() => {});
  }
  return away;
};

let lastEvent = -1; // -1: nothing read yet, so what is there now is old news
async function pollEvents() {
  if (away) return;
  try {
    const { events } = await get(`/api/v1/events?since_id=${Math.max(0, lastEvent)}`, { quiet: true });
    if (lastEvent >= 0) {
      for (const ev of events) {
        if (ev.popup) refreshBrightness(); // already shown on the desktop
        else if (ev.source !== "profile") toast(ev.subtitle || "", "", ev.title);
      }
    }
    lastEvent = Math.max(0, lastEvent, ...events.map((ev) => ev.id));
  } catch { /* offline */ }
}

export async function refreshAll() {
  renderMonitor();
  await refreshBrightness();
  await refreshCards();
}

async function boot() {
  setLang(localStorage.getItem("orbit.lang") || navigator.language || "en");
  applyStaticStrings();
  const accent = localStorage.getItem("orbit.accent");
  if (accent) applyAccent(accent);
  syncLayout();
  let settings = null;
  try { settings = JSON.parse(localStorage.getItem("orbit.settings") || "null"); } catch { /* ignore */ }
  try {
    settings = await get("/api/v1/settings", { quiet: true });
    localStorage.setItem("orbit.settings", JSON.stringify(settings));
  } catch { /* use cached */ }
  await initPerf(scene, settings);
  window.orbit = Object.freeze({ scene, state, perf: (await import("./perf.js")).perf }); // diagnostics handle
  document.addEventListener("orbit:perf-downgrade", () => toast(t("perfDown", "The background is simpler now, to keep Orbit smooth on this PC.")));
  try {
    state.about = await get("/api/v1/about", { quiet: true });
  } catch {
    toast(t("offline", "Orbit stopped answering. Close Orbit from the icon next to the clock, then open it again."), "err");
  }
  await loadMonitors().catch(renderMonitor);
  await refreshAll();
  await pollEvents();
  openFromHash();
  window.addEventListener("hashchange", openFromHash);
  setInterval(pollEvents, 2500);
  setInterval(async () => {
    if (!backdrop.hidden || document.hidden || away) return;
    await loadMonitors().catch(() => {});
    refreshBrightness();
  }, 12000);
  setTimeout(() => loadMonitors().catch(() => {}), 2500); // the names are complete once the background check is done
}

// Deep links: #open=picture | gaming | profiles ...
function openFromHash() {
  const page = new URLSearchParams(location.hash.slice(1)).get("open");
  if (page && PAGES[page]) openSheet(page);
}

export function applyAccent(hex) {
  document.documentElement.style.setProperty("--accent", hex);
  scene.setAccent(hex);
  localStorage.setItem("orbit.accent", hex);
}

window.addEventListener("error", (e) => post("/api/v1/logs/errors/report", { source: "ui", message: String(e.message || e), detail: `${e.filename}:${e.lineno}` }, { quiet: true }).catch(() => {}));
boot();
