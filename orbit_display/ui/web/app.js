// Orbit Display Studio — main stage controller.
import { Scene } from "./scene.js";
import { h, svg, get, post, enc, toast, throttle, animateNumber, initials, vendorGradient } from "./lib.js";
import { t, setLang, currentLang, applyStaticStrings } from "./i18n.js";
import { PAGES } from "./pages.js";
import { initPerf } from "./perf.js";

export const state = {
  about: null,
  monitors: [],
  mon: null,
  controls: null,
  brightness: null,
  profiles: [],
  health: null,
  busy: false,
};

const $ = (s) => document.querySelector(s);
const app = $("#app");
const scene = new Scene($("#scene"));
const heroValue = $("#heroValue");
const ring = $("#ring");
const ruler = $("#ruler");
const pill = $("#rulerPill");
let pending = null;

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

function methodLabel(b) {
  const m = (b && b.method) || "";
  if (m === "ddc") return t("viaDdc", "DDC/CI");
  if (m.startsWith("hdr")) return t("viaHdr", "HDR · SDR white") + (b.nits ? ` ${Math.round(b.nits)} nits` : "");
  if (m === "software") return t("viaSoftware", "Software dimming");
  if (m.includes("backlight") || m.includes("lcd") || m.includes("wmi") || m.includes("sysfs")) return t("viaBacklight", "Built-in backlight");
  return m || "—";
}

export function setHero(v, { push = false } = {}) {
  v = Math.max(0, Math.min(100, Math.round(v)));
  pending = v;
  animateNumber(heroValue, v, push ? 120 : 600);
  paintRuler(v);
  scene.setIntensity(0.12 + (v / 100) * 0.88);
  ring.setAttribute("aria-valuenow", String(v));
  if (push) pushBrightness(v);
}

function dragValue(el, onValue) {
  el.addEventListener("pointerdown", (e) => {
    el.setPointerCapture(e.pointerId);
    onValue(e, true);
    const move = (ev) => onValue(ev, false);
    const up = () => {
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
  if (v >= 0 && v <= 100) {
    ringStart = { ang, v };
  }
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

export async function refreshBrightness() {
  if (!state.mon) return;
  try {
    const b = await get(`/api/v1/monitors/${enc(state.mon.monitor_id)}/brightness`, { quiet: true });
    state.brightness = b;
    pill.textContent = methodLabel(b);
    if (!document.querySelector(".ring:active")) setHero(b.brightness);
  } catch {
    pill.textContent = t("unavailable", "Unavailable");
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
  const vendor = m.vendor_name && m.vendor_name !== "Generic MCCS" ? m.vendor_name.split(" / ")[0] : (m.is_internal ? t("builtIn", "Built-in") : "");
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
  state.controls = null;
  localStorage.setItem("orbit.monitor", id);
  renderMonitor();
  refreshAll();
}

function renderMonitor() {
  const m = state.mon;
  const [a, b] = m ? splitName(m) : [t("noDisplay", "No display"), ""];
  $("#vendorName").textContent = a;
  $("#modelName").textContent = b;
  avatarFor(m, $("#avatar"));
  $("#monitorBtn").setAttribute("aria-label", `${t("switchDisplay", "Switch display")}: ${m ? m.friendly_name : ""}`);
  if (m) scene.setSpeed(m.refresh_hz);
  const led = $("#statusLed");
  led.classList.toggle("demo", !!state.about?.demo);
  $("#statusText").textContent = m
    ? `${m.width}×${m.height} · ${Math.round(m.refresh_hz)} Hz · ${m.connection}${state.about?.demo ? " · " + t("demoMode", "Demo mode") : ""}`
    : t("noDisplay", "No display");
}

// ------------------------------------------------------------------ cards
async function refreshCards() {
  const m = state.mon;
  if (!m) return;
  try {
    state.controls = await get(`/api/v1/monitors/${enc(m.monitor_id)}/controls`, { quiet: true });
  } catch {
    state.controls = { controls: [] };
  }
  const ctl = state.controls.controls || [];
  const pic = ctl.filter((c) => ["picture", "color"].includes(c.group) && c.available).length;
  $("#pictureMeta").textContent = m.ddc_supported ? `${pic} ${t("controls", "controls")}` : t("softwareColor", "Software color");
  const od = ctl.find((c) => c.key === "overdrive" && c.available && c.value !== null);
  const as = ctl.find((c) => c.key === "adaptive_sync" && c.available && c.value !== null);
  $("#gamingChip").textContent = od ? `${t("overdrive", "Overdrive")} ${od.labels?.[od.value] ?? od.value}`
    : as ? `${t("adaptiveSync", "Adaptive-Sync")} ${as.value ? t("on", "On") : t("off", "Off")}` : `${Math.round(m.refresh_hz)} Hz`;
  try {
    state.profiles = (await get("/api/v1/profiles", { quiet: true })).profiles;
    $("#profilesChip").textContent = `${state.profiles.length} ${t("looks", "looks")}`;
  } catch { /* offline */ }
  try {
    state.health = await get(`/api/v1/monitors/${enc(m.monitor_id)}/color-health`, { quiet: true });
  } catch {
    state.health = null;
  }
  renderSnapshot();
}

function renderSnapshot() {
  const m = state.mon;
  const box = $("#snapText");
  box.replaceChildren();
  if (!m) return;
  const lines = [];
  lines.push(t("snapRunning", "{name} is running {w}×{h} at {hz} Hz over {conn}.")
    .replace("{name}", m.friendly_name).replace("{w}", m.width).replace("{h}", m.height).replace("{hz}", Math.round(m.refresh_hz)).replace("{conn}", m.connection));
  if (m.is_internal) lines.push(t("snapInternal", "It's a built-in panel, so Orbit uses the system backlight and the software color pipeline."));
  else if (m.ddc_supported) lines.push(t("snapDdc", "DDC/CI is answering, so changes go straight to the monitor's own scaler — no washed-out software dimming."));
  else lines.push(t("snapNoDdc", "DDC/CI isn't answering. Turn it on in the monitor's menu; until then Orbit dims in software."));
  if (m.hdr_enabled) lines.push(t("snapHdr", "HDR is on — brightness follows the SDR content white level."));
  const recs = state.health?.recommendations || [];
  if (recs.length) lines.push(recs[0]);
  box.append(h("p", { style: { margin: 0 } }, lines.join(" ")));
  const st = state.health?.status || "healthy";
  box.append(h("div.health", h("span.dot." + st), st === "healthy" ? t("pipelineHealthy", "Color pipeline healthy") : t("pipelineIssues", "Color pipeline needs attention")));
}

const snap = $("#cardSnapshot");
snap.addEventListener("click", (e) => {
  if (e.target.closest("[data-open]")) return;
  const open = !snap.classList.contains("open");
  snap.classList.toggle("open", open);
  snap.setAttribute("aria-expanded", String(open));
});
snap.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    snap.click();
  }
});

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
  push(name, params);
  document.addEventListener("keydown", sheetKeys);
}

export function push(name, params = {}, back = false) {
  const page = PAGES[name];
  if (!page) return;
  if (!back) stack.push({ name, params });
  $("#sheetTitle").textContent = typeof page.title === "function" ? page.title(params) : t(name, page.title);
  sheet.classList.toggle("wide", !!page.wide);
  $("#sheetBack").hidden = stack.length < 2;
  const host = h("div.page" + (back ? ".back" : ""));
  body.replaceChildren(host);
  body.scrollTop = 0;
  const ctx = { state, push, pop, close: closeSheet, refreshAll, refreshBrightness, selectMonitor, loadMonitors, setHero, scene, params, rerender: () => push(name, params, true) };
  Promise.resolve(page.render(ctx, host)).catch((e) => host.append(h("div.empty", e.message || String(e))));
  setTimeout(() => (sheet.querySelector("[autofocus]") || $("#sheetClose")).focus(), 30);
}

export function pop() {
  if (stack.length < 2) return closeSheet();
  stack.pop();
  const top = stack[stack.length - 1];
  push(top.name, top.params, true);
}

export function closeSheet() {
  backdrop.hidden = true;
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
$("#monitorBtn").addEventListener("click", (e) => {
  e.stopPropagation();
  if (!pop$.hidden) return (pop$.hidden = true);
  pop$.replaceChildren(
    ...state.monitors.map((m) => {
      const mini = h("span.mini", { style: { background: vendorGradient(m.vendor_id) } }, m.is_internal ? svg("monitor") : initials(m.vendor_name));
      return h("button.mon-row" + (m.monitor_id === state.mon?.monitor_id ? ".sel" : ""), {
        onclick: () => { pop$.hidden = true; selectMonitor(m.monitor_id); },
      }, mini, h("span", h("b", m.friendly_name), h("small", `${m.width}×${m.height} · ${Math.round(m.refresh_hz)} Hz`)),
        h("span.tag", m.is_internal ? t("builtIn", "Built-in") : m.ddc_supported ? "DDC/CI" : t("software", "Software")));
    }),
    h("div.pop-foot",
      h("button.btn-dark", { onclick: async () => { pop$.hidden = true; await post("/api/v1/monitors/sync-brightness", { value: pending ?? 50 }); toast(t("synced", "Brightness synced across displays"), "ok"); } }, t("syncAll", "Sync brightness to all")),
      h("button.btn-dark", { onclick: async () => { pop$.hidden = true; await loadMonitors(true); refreshAll(); toast(t("redetected", "Displays re-detected"), "ok"); } }, t("redetect", "Re-detect"))),
  );
  pop$.hidden = false;
  pop$.querySelector(".mon-row")?.focus();
});
document.addEventListener("click", (e) => { if (!pop$.contains(e.target)) pop$.hidden = true; });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") pop$.hidden = true; });
$("#helpBtn").addEventListener("click", () => openSheet("studio"));
$("#settingsBtn").addEventListener("click", () => openSheet("settings"));
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === ",") { e.preventDefault(); openSheet("settings"); } // Ctrl+, opens Settings
});

// ------------------------------------------------------------------ safety banner (keep / revert)
let safetyTimer = null;
export function showSafety(timer) {
  if (!timer?.token) return;
  const el = $("#safety");
  el.hidden = false;
  const end = performance.now() + timer.timeout_sec * 1000;
  clearInterval(safetyTimer);
  const tick = () => {
    const left = Math.max(0, Math.ceil((end - performance.now()) / 1000));
    $("#safetyCount").textContent = String(left);
    if (left <= 0) {
      clearInterval(safetyTimer);
      el.hidden = true;
      setTimeout(() => { loadMonitors(true); refreshAll(); }, 800);
    }
  };
  tick();
  safetyTimer = setInterval(tick, 250);
  $("#safetyKeep").onclick = async () => { clearInterval(safetyTimer); el.hidden = true; await post("/api/v1/safety/confirm", { token: timer.token }); toast(t("kept", "Changes kept"), "ok"); };
  $("#safetyRevert").onclick = async () => { clearInterval(safetyTimer); el.hidden = true; await post("/api/v1/safety/revert", { token: timer.token }); toast(t("reverted", "Reverted"), "ok"); loadMonitors(true).then(refreshAll); };
  $("#safetyKeep").focus();
}

// ------------------------------------------------------------------ events / polling
let lastEvent = 0;
async function pollEvents() {
  try {
    const { events } = await get(`/api/v1/events?since_id=${lastEvent}`, { quiet: true });
    for (const ev of events) {
      if (lastEvent) toast(ev.subtitle || "", "", ev.title);
      lastEvent = Math.max(lastEvent, ev.id);
    }
  } catch { /* offline */ }
}

export async function refreshAll() {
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
  state.settings = settings;
  await initPerf(scene, settings);
  window.orbit = Object.freeze({ scene, state, perf: (await import("./perf.js")).perf }); // diagnostics handle
  document.addEventListener("orbit:perf-downgrade", (e) => toast(t("perfDown", "Switched to {tier} mode to keep Orbit smooth on this PC.").replace("{tier}", t("tier_" + e.detail, e.detail)), "", t("performance", "Performance")));
  try {
    state.about = await get("/api/v1/about", { quiet: true });
  } catch {
    toast(t("offline", "Orbit's local service is not reachable."), "err");
  }
  await loadMonitors().catch(() => {});
  await refreshAll();
  await pollEvents();
  openFromHash();
  window.addEventListener("hashchange", openFromHash);
  setInterval(pollEvents, 2500);
  setInterval(async () => {
    if (!backdrop.hidden || document.hidden) return;
    await loadMonitors().catch(() => {});
    refreshBrightness();
  }, 12000);
  setTimeout(() => loadMonitors().then(refreshCards).catch(() => {}), 2500); // pick up background capability probe
}

// Deep links: #open=picture | gaming | profiles | studio | vcpLab ...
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
