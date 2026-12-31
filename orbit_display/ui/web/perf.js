// Performance manager: picks a rendering tier for this PC, applies it everywhere
// (particle scene, CSS effects, animations, frame rate) and — in Auto mode —
// keeps watching real frame times and steps down if the machine struggles.

const TIERS = ["low", "balanced", "high"];

export const perf = {
  setting: "auto",       // auto | high | balanced | low
  animations: "system",  // system | on | off
  fpsLimit: 0,           // 0 = display rate
  tier: "high",          // effective tier
  autoReason: "",
  hw: null,              // detection results
  motionReduced: false,
};

let scene = null;
let guardTimer = 0;
let slowSince = 0;

function detectRenderer() {
  try {
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl", { failIfMajorPerformanceCaveat: false }) || c.getContext("experimental-webgl");
    if (!gl) return { renderer: "No WebGL", software: true };
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    const renderer = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    const vendor = ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR);
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    const software = /swiftshader|llvmpipe|softpipe|software|basic render|microsoft basic|mesa offscreen/i.test(`${renderer} ${vendor}`);
    return { renderer: String(renderer || "Unknown"), vendor: String(vendor || ""), software };
  } catch {
    return { renderer: "Unknown", software: false };
  }
}

async function detect() {
  const r = detectRenderer();
  const cores = navigator.hardwareConcurrency || 4;
  const memory = navigator.deviceMemory || null; // GB, Chromium only (capped at 8)
  let battery = null;
  try {
    if (navigator.getBattery) {
      const b = await navigator.getBattery();
      battery = { charging: b.charging, level: b.level };
    }
  } catch { /* not available */ }
  let tier = "high";
  let reason = "capable GPU";
  if (r.software) { tier = "low"; reason = "software rendering (no GPU)"; }
  else if (cores <= 2 || (memory && memory <= 2)) { tier = "low"; reason = `${cores} CPU cores${memory ? `, ${memory} GB RAM` : ""}`; }
  else if (cores <= 4 || (memory && memory <= 4)) { tier = "balanced"; reason = `${cores} CPU cores${memory ? `, ${memory} GB RAM` : ""}`; }
  if (battery && !battery.charging && battery.level < 0.25 && tier !== "low") {
    tier = TIERS[TIERS.indexOf(tier) - 1];
    reason += ", low battery";
  }
  return { ...r, cores, memory, battery, tier, reason };
}

function systemReducedMotion() {
  return matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function apply() {
  const tier = perf.setting === "auto" ? (perf.autoTier || perf.hw?.tier || "high") : perf.setting;
  perf.tier = tier;
  perf.motionReduced = perf.animations === "off" || (perf.animations === "system" && systemReducedMotion());
  const root = document.documentElement;
  root.dataset.perf = tier;
  root.dataset.motion = perf.motionReduced ? "reduce" : "full";
  const limit = perf.fpsLimit || (perf.setting === "auto" ? 60 : 0);  // 144 fps costs more than twice the power and looks the same here
  scene?.configure({ tier, fpsLimit: limit, animate: !perf.motionReduced });  // only "Reduce animations" freezes the scene; Low just animates lighter
}

export async function initPerf(sceneRef, settings) {
  scene = sceneRef;
  perf.setting = settings?.performance || "auto";
  perf.animations = settings?.animations || "system";
  perf.fpsLimit = Number(settings?.fps_limit || 0);
  perf.hw = await detect();
  perf.autoTier = null;
  apply();
  matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", apply);
  startGuard();
}

export function updatePerf(settings) {
  const before = `${perf.setting}|${perf.animations}|${perf.fpsLimit}`;
  if ("performance" in settings && settings.performance !== perf.setting) { perf.setting = settings.performance; perf.autoTier = null; }
  if ("animations" in settings) perf.animations = settings.animations;
  if ("fps_limit" in settings) perf.fpsLimit = Number(settings.fps_limit);
  if (before !== `${perf.setting}|${perf.animations}|${perf.fpsLimit}`) apply();
}

// Auto mode: if the scene can't hold its frame-rate target for ~4 s, drop one tier.
function startGuard() {
  clearInterval(guardTimer);
  guardTimer = setInterval(() => {
    if (!scene || perf.setting !== "auto" || document.hidden || !scene.running) { slowSince = 0; return; }
    const stats = scene.stats();
    const target = stats.target || 60;
    const struggling = stats.fps > 0 && (stats.fps < target * 0.7 || stats.cost > 14) && stats.quality <= 0.4;
    if (!struggling) { slowSince = 0; return; }
    slowSince ||= performance.now();
    if (performance.now() - slowSince > 4000 && perf.tier !== "low") {
      perf.autoTier = TIERS[TIERS.indexOf(perf.tier) - 1];
      perf.autoReason = `measured ${Math.round(stats.fps)} fps`;
      slowSince = 0;
      apply();
      document.dispatchEvent(new CustomEvent("orbit:perf-downgrade", { detail: perf.tier }));
    }
  }, 1000);
}
