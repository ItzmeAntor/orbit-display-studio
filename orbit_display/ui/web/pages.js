// Every page of the settings sheet. Plain words, few choices: this app is for everybody.
import { h, svg, get, post, del, enc, toast, showError, copyText, throttle, debounce } from "./lib.js";
import { t, LANGS, setLang, currentLang, applyStaticStrings } from "./i18n.js";

// Fixed when the page opens: what it still saves later must not land on another screen.
const mid = (ctx) => (ctx.monitorId ??= enc(ctx.state.mon?.monitor_id || "default"));
const monitorUrl = (ctx, path) => `/api/v1/monitors/${mid(ctx)}/${path}`;

// ------------------------------------------------------------------ building blocks
function row(icon, title, sub, onclick) {
  return h("button.row", { onclick }, h("span.ic", svg(icon)), h("span", h("b", title), sub ? h("small", sub) : null), h("span.go", svg("arrow")));
}

function section(title, ...kids) {
  return h("section", title ? h("h4", title) : null, ...kids);
}

const lead = (text) => h("p.lead", text);

/** "Default: ..." next to a setting. When something else is set it becomes a button that puts the default back.
 *  Controls tell it about changes with a "settled" event. solo: not part of the page's "All back to default". */
function defaultChip(value, same, back, { text = t("defaultIs", "Default: {v}"), solo = false } = {}) {
  const chip = h("button.default" + (solo ? ".solo" : ""), { title: t("putBack", "Put it back"), onclick: back }, svg("undo"), h("span", text.replace("{v}", value)));
  chip.back = back;
  chip.show = (isSame) => {
    chip.disabled = isSame;
    chip.dispatchEvent(new CustomEvent("defaults", { bubbles: true }));
  };
  chip.show(same);
  return chip;
}

/** The chip for a control element that has set(value) and says "settled" with its value. */
function follow(el, value, def, words) {
  if (def === undefined || def === null) return null;
  const chip = defaultChip(words(def), value === def, () => el.set(def));
  el.addEventListener("settled", (e) => chip.show(e.detail === def));
  return chip;
}
const settled = (el, value) => el.dispatchEvent(new CustomEvent("settled", { detail: value }));

/** Several chips say "Default: Off", so a screen reader needs the name of the setting too. */
function named(chip, label) {
  chip?.setAttribute("aria-label", `${label}: ${chip.textContent}`);
  return chip;
}

/** An input or select that saves on change. If saving fails, the last saved value comes back. */
function keeps(el, save) {
  let saved = el.value;
  const change = async () => {
    const v = el.value;
    try {
      if (v) {
        await save(v);
        saved = v;
      }
    } catch (e) {
      showError(e);
    }
    el.value = saved;
    settled(el, saved);
  };
  el.addEventListener("change", change);
  el.set = (v) => { el.value = v; return change(); };
  return el;
}

const heading = (label, chip, right = null) => h("div.ctl-top", h("div.ctl-name", h("label", label), named(chip, label)), right);

function sw(checked, onchange, label) {
  const b = h("button.switch", { role: "switch", "aria-checked": String(!!checked), "aria-label": label });
  let busy = false;
  const isOn = () => b.getAttribute("aria-checked") === "true";
  b.set = async (v) => {
    if (busy || isOn() === v) return; // ignore clicks while the previous change is still being saved
    busy = true;
    b.setAttribute("aria-busy", "true");
    b.setAttribute("aria-checked", String(v));
    try {
      await onchange(v);
    } catch (e) {
      b.setAttribute("aria-checked", String(!v)); // show the real state again
      showError(e);
    } finally {
      busy = false;
      b.removeAttribute("aria-busy");
      settled(b, isOn());
    }
  };
  b.addEventListener("click", () => b.set(!isOn()));
  return b;
}

const onOff = (v) => (v ? t("on", "On") : t("off", "Off"));

/** A label with a switch on the right and an optional explanation below. */
function toggle(label, note, on, save, def) {
  const s = sw(on, save, label);
  return h("div.ctl", heading(label, follow(s, !!on, def, onOff), s), note ? h("div.note", note) : null);
}

/** onInput: while dragging, may skip values. onCommit: saves the final value and fails if that didn't work. */
function slider({ label, value, min = 0, max = 100, step = 1, unit = "", onInput, onCommit, note, def }) {
  let saved = value ?? null;
  const middle = Math.round((min + max) / 2);
  const out = h("output");
  const inp = h("input", { type: "range", min, max, step, value: saved ?? middle, "aria-label": label });
  const paint = (v) => {
    out.textContent = v === null ? t("notKnown", "Not known") : `${v}${unit}`;
    inp.style.setProperty("--p", `${((inp.value - min) / (max - min || 1)) * 100}%`);
    settled(inp, v);
  };
  const commit = async () => {
    const v = Number(inp.value);
    try {
      await onCommit(v);
      saved = v;
    } catch (e) {
      showError(e);
      inp.value = saved ?? middle;
      paint(saved);
    }
  };
  inp.addEventListener("input", () => { paint(Number(inp.value)); onInput?.(Number(inp.value)); });
  inp.addEventListener("change", commit);
  inp.set = (v) => { inp.value = v; paint(v); return commit(); };
  const chip = follow(inp, saved, def, (v) => `${v}${unit}`);
  paint(saved);
  return h("div.ctl", heading(label, chip, out), inp, note ? h("div.note", note) : null);
}

/** Choice buttons. If the change fails, the selection goes back to what is really active.
 *  onpick may return a promise; resolve it to { revertTo: index } to report the real value. */
function segmented(labels, value, onpick) {
  const wrap = h("div.seg", { role: "group" });
  let active = value, latest = 0;
  const mark = (i) => [...wrap.children].forEach((x, n) => x.setAttribute("aria-pressed", String(n === i)));
  wrap.set = async (i) => {
    const mine = ++latest, b = wrap.children[i];
    mark(i);
    b.setAttribute("aria-busy", "true");
    try {
      const r = await onpick(i);
      active = r && typeof r === "object" && "revertTo" in r ? r.revertTo ?? active : i;
    } catch (e) {
      showError(e);
    } finally {
      b.removeAttribute("aria-busy");
      if (mine === latest) { // a newer click decides what is shown
        mark(active);
        settled(wrap, active);
      }
    }
  };
  labels.forEach((lab, i) => wrap.append(h("button", { "aria-pressed": String(i === value), onclick: () => { wrap.set(i); } }, lab)));
  return wrap;
}

/** unknown: shown only until something is picked, for monitors that don't say what is set. */
function choice(label, labels, value, onpick, note, def, unknown) {
  const seg = segmented(labels, value, onpick);
  const hint = unknown && value === -1 ? h("div.note", t("notReported", "Your monitor doesn't say what this is set to. Pick one to set it.")) : null;
  if (hint) seg.addEventListener("settled", (e) => e.detail >= 0 && hint.remove());
  return h("div.ctl", heading(label, follow(seg, value, def, (i) => labels[i])), seg, note ? h("div.note", note) : null, hint);
}

/** One button for the whole page, there only while something differs from its default. */
function allBack(host) {
  const chips = () => [...host.querySelectorAll("button.default:not(.solo)")];
  if (chips().length < 2) return;
  const btn = h("button.btn.ghost", { onclick: async () => {
    for (const c of chips()) { // one after another: a monitor takes one change at a time
      if (!host.isConnected) return;
      if (!c.disabled) await Promise.resolve(c.back()).catch(showError);
    }
    if (chips().every((c) => c.disabled)) toast(t("allBackDone", "Back to default"), "ok");
  } }, svg("undo"), t("allBack", "All back to default"));
  const box = h("div.btns.all-back", btn);
  host.tabIndex = -1;
  const paint = () => {
    const done = chips().every((c) => c.disabled);
    if (done && box.contains(document.activeElement)) host.focus({ preventScroll: true }); // keep the keyboard inside the page
    box.hidden = done;
  };
  host.addEventListener("defaults", paint);
  host.append(box);
  paint();
}

const failed = () => new Error(t("actionFailed", "That didn't work. Please try again."));

// ------------------------------------------------------------------ monitor controls
// Name and one-line help for every control a beginner may want. Controls that are not listed stay hidden.
const CONTROLS = {
  contrast: () => [t("c_contrast", "Contrast")],
  sharpness: () => [t("c_sharpness", "Sharpness")],
  picture_mode: () => [t("c_picture_mode", "Picture mode")],
  color_preset: () => [t("c_color_preset", "Color tone")],
  dynamic_contrast: () => [t("c_dynamic_contrast", "Auto contrast"), t("c_dynamic_contrast_h", "Changes the brightness by itself while you watch. Off is best for most people.")],
  overdrive: () => [t("c_overdrive", "Sharper motion"), t("c_overdrive_h", "Less blur when things move fast. Normal looks best on most screens. Also called Overdrive.")],
  adaptive_sync: () => [t("c_adaptive_sync", "Smooth gameplay"), t("c_adaptive_sync_h", "Stops the picture from tearing in games. Also called Adaptive-Sync or FreeSync.")],
  black_equalizer: () => [t("c_black_equalizer", "See in dark places"), t("c_black_equalizer_h", "Brightens dark corners in games.")],
  low_latency: () => [t("c_low_latency", "Faster response"), t("c_low_latency_h", "The screen reacts quicker to your mouse and keyboard.")],
  input: () => [t("c_input", "Input")],
  volume: () => [t("c_volume", "Volume")],
  mute: () => [t("c_mute", "Sound")],
  osd_lock: () => [t("c_osd_lock", "Buttons on the monitor"), t("c_osd_lock_h", "Lock them so nobody changes settings by accident.")],
  eco_mode: () => [t("c_eco_mode", "Power saving")],
};
const LEVEL_WORDS = { Unmuted: "On", Muted: "Off" };

function controlView(ctx, c) {
  const [label, help] = CONTROLS[c.key]();
  const url = monitorUrl(ctx, `controls/${c.key}`);
  const send = async (value, background = false) => {
    const res = await post(url, { value, background }, { quiet: true });
    if (background) return res;
    for (const w of res.warnings || []) if (w.code !== "freesync_locks_overdrive") toast(w.message); // that one Orbit handles by itself
    if (!res.ok) toast(res.message, "err");
    return res;
  };
  const note = help || "";
  if (c.levels) {
    const labels = (c.labels || c.levels.map(String)).map((x) => LEVEL_WORDS[x] || x).map((x) => t("lvl_" + x, x));
    return choice(label, labels, c.value ?? -1, async (i) => {
      const res = await send(i);
      return res.ok ? null : { revertTo: res.actual };
    }, note, c.default, c.reported === false);
  }
  if (c.options && Object.keys(c.options).length) return optionView(c, label, note, send);
  const push = throttle((v) => send(v, true).catch(() => {}), 80);
  const commit = async (v) => {
    const res = await post(url, { value: v }, { quiet: true });
    if (!res.ok) throw new Error(res.message);
  };
  return slider({ label, value: c.value, min: c.min ?? 0, max: c.scale ? (c.max ?? 100) : (c.maximum || c.max || 100), note, onInput: push, onCommit: commit, def: c.default });
}

// The inputs a normal monitor has. Orbit knows many more codes, but picking a wrong one blanks the screen.
const INPUTS = /^(VGA-1|DVI-1|DisplayPort-[12]|HDMI-[12]|USB-C)/i;

function optionView(c, label, note, send) {
  const isInput = c.key === "input";
  const options = Object.entries(c.options).filter(([k, v]) => !isInput || INPUTS.test(v) || String(c.value) === k);
  const known = options.some(([k]) => k === String(c.value));
  const sel = h("select", { "aria-label": label },
    known ? null : h("option", { value: "", selected: true, disabled: true }, t("pickOne", "Pick one…")),
    options.map(([k, v]) => h("option", { value: k, selected: String(c.value) === k }, v)));
  let active = sel.value;
  const change = async () => {
    const want = sel.value, name = sel.selectedOptions[0].textContent;
    if (isInput && !confirm(t("inputAsk", "Switch the monitor to {name}? The picture from this PC will disappear from it. To come back, use the input button on the monitor.").replace("{name}", name))) {
      sel.value = active;
      return;
    }
    try {
      const res = await send(Number(want));
      active = res.ok ? want : String(res.actual ?? active);
    } catch (e) { showError(e); }
    sel.value = active;
    settled(sel, active === "" ? null : Number(active));
  };
  sel.addEventListener("change", change);
  sel.set = (v) => { sel.value = v; return change(); };
  const def = options.some(([k]) => k === String(c.default)) ? c.default : null;
  return h("div.ctl", heading(label, follow(sel, c.value, def, (v) => c.options[v])), sel, note ? h("div.note", note) : null);
}

/** The given controls in the given order, as far as this monitor has them. */
async function controlsFor(ctx, keys) {
  // Reading everything takes over a second on real monitors, so show recent values at once
  // and check for changes (made with the monitor's own buttons) in the background.
  const url = monitorUrl(ctx, "controls");
  const data = await get(`${url}?max_age=900`);
  ctx.recheck(url, data);
  return keys.map((k) => data.controls.find((c) => c.key === k)).filter((c) => c?.available);
}

/** Why a page has nothing to show for this screen. */
function whyEmpty(ctx) {
  const m = ctx.state.mon;
  if (m?.is_internal) return h("div.empty", t("laptopHint", "This is your laptop's own screen. These settings are for other monitors."));
  if (m && !m.ddc_supported) {
    return h("div.empty", h("p", t("noReachHint", "Orbit can't reach this monitor's settings. Open the menu with the buttons on the monitor, turn on DDC/CI, then try again.")),
      h("button.btn", { onclick: async () => { await ctx.loadMonitors(true); ctx.rerender(); } }, t("tryAgain", "Try again")));
  }
  return h("div.empty", t("nothingHere", "This monitor has nothing to change here."));
}

const LEVELS = () => ["Off", "Low", "Medium", "High", "Max"].map((x) => t("lvl_" + x, x));
// Warmth is shown as 0-100%; the screen works in kelvin, where lower means warmer.
const toWarmth = (kelvin) => Math.round((6500 - Math.max(2700, Math.min(6500, kelvin))) / 38);
const toKelvin = (warmth) => Math.round((6500 - warmth * 38) / 50) * 50;

// ================================================================== EYE COMFORT
const comfort = {
  title: "Eye comfort",
  async render(ctx, host) {
    host.append(lead(t("comfortLead", "Makes the screen warmer and easier on your eyes, especially at night.")));
    const [data, lut] = await Promise.all([
      get(monitorUrl(ctx, "controls?max_age=900"), { quiet: true }).catch(() => null),
      get(monitorUrl(ctx, "lut"), { quiet: true }).catch(() => null)]);
    const hw = data?.controls.find((c) => c.key === "low_blue_light" && c.available);
    const level = hw ? hw.value ?? -1 : lut?.enabled ? Math.min(4, Math.round((lut.blue_light_filter || 0) / 15)) : 0;
    const warmth = lut?.enabled ? toWarmth(lut.color_temp_k) : 0;
    // One request after another, each with the newest warmth: two at once would overwrite each other.
    let queue = Promise.resolve();
    const send = (lvl) => {
      const job = queue.then(async () => {
        const r = await post(monitorUrl(ctx, "comfort"), { level: lvl, color_temp_k: toKelvin(now) });
        if (!r.ok) throw failed();
      });
      queue = job.catch(() => {});
      return job;
    };
    let now = warmth;
    host.append(
      choice(t("blueLight", "Less blue light"), LEVELS(), level, send, "", 0, true),
      slider({ label: t("warmth", "Warmth"), value: warmth, unit: "%", def: 0, onCommit: (v) => { const old = now; now = v; return send(null).catch((e) => { now = old; throw e; }); } }),
      h("div.btns", h("button.btn.ghost", { onclick: async () => {
        await post(monitorUrl(ctx, "color-health/reset"));
        now = 0;
        await send(0);
        toast(t("colorsNormal", "Colors are back to normal"), "ok");
        ctx.rerender();
      } }, t("normalColors", "Back to normal colors"))),
      section(null, h("div.list", row("clock", t("schedule", "Day and night"), t("scheduleSub", "Change brightness and warmth by itself"), () => ctx.push("schedule")))));
  },
};

// ================================================================== PICTURE
const picture = {
  title: "Picture",
  async render(ctx, host) {
    const [list, gpu] = await Promise.all([
      controlsFor(ctx, ["picture_mode", "contrast", "sharpness", "color_preset", "dynamic_contrast"]),
      get(monitorUrl(ctx, "gpu-color"), { quiet: true }).catch(() => null)]);
    if (list.length) host.append(...list.map((c) => controlView(ctx, c)));
    if (gpu?.attached) {
      const save = async (v) => { const r = await post(monitorUrl(ctx, "gpu-color"), { vibrance: v }, { quiet: true }); if (r.ok === false) throw failed(); };
      host.append(slider({ label: t("vibrance", "Color strength"), value: gpu.digital_vibrance, onInput: throttle((v) => save(v).catch(() => {}), 100), onCommit: save, def: 50, note: t("vibranceNote", "Higher makes colors stronger.") }));
    }
    if (!list.length && !gpu?.attached) host.append(whyEmpty(ctx));
    host.append(section(t("more", "More"), h("div.list",
      row("moon", t("comfort", "Eye comfort"), t("comfortSub", "Warmer colors for the evening"), () => ctx.push("comfort")),
      row("monitor", t("displayMode", "Screen size and smoothness"), t("displayModeSub", "Resolution and refresh rate"), () => ctx.push("modes")),
      ctx.state.mon?.hdr_supported ? row("sun", "HDR", t("hdrSub", "Brighter highlights in movies and games"), () => ctx.push("hdr")) : null,
      ctx.state.mon?.is_internal ? null : row("power", t("monitorPage", "Input, sound and power"), t("monitorPageSub", "Switch input, volume, screen off, reset"), () => ctx.push("monitor")))));
  },
};

const hdr = {
  title: "HDR",
  async render(ctx, host) {
    const m = ctx.state.mon;
    host.append(toggle("HDR", t("hdrNote", "Use it for HDR movies and games. Normal apps may look better with HDR off."), m.hdr_enabled, async (v) => {
      const r = await post(monitorUrl(ctx, "hdr"), { enabled: v });
      if (!r.ok) throw new Error(t("hdrFailed", "Windows couldn't change HDR for this screen."));
      await ctx.loadMonitors(true);
      ctx.rerender();
    }, false));
    if (!m.hdr_enabled) return;
    const sdr = await get(monitorUrl(ctx, "sdr-brightness")).catch(() => null);
    if (sdr) {
      host.append(slider({ label: t("sdrBrightness", "Brightness of normal apps"), value: sdr.level_pct, unit: "%",
        onCommit: (v) => post(monitorUrl(ctx, "sdr-brightness"), { value: v }).then((r) => { if (!r.ok) throw failed(); }).catch(showError) }));
    }
  },
};

const modes = {
  title: "Screen size and smoothness", key: "displayMode",
  async render(ctx, host) {
    const m = ctx.state.mon;
    const { modes: all } = await get(monitorUrl(ctx, "modes"));
    if (!all.length) return host.append(h("div.empty", t("modesNA", "Use your system's display settings to change this.")));
    const byRes = new Map();
    for (const md of all) {
      const key = `${md.width} × ${md.height}`;
      if (!byRes.has(key)) byRes.set(key, new Set());
      byRes.get(key).add(md.refresh_rate);
    }
    const now = `${m.width} × ${m.height}`;
    const res = byRes.has(now) ? now : byRes.keys().next().value;
    const sel = h("select", { "aria-label": t("resolution", "Resolution") }, [...byRes.keys()].map((k) => h("option", { value: k, selected: k === res }, k === now ? `${k} (${t("current", "now")})` : k)));
    const hzBox = h("div");
    let hz = Math.round(m.refresh_hz);
    const best = { text: t("bestIs", "Best: {v}"), solo: true };
    const sharpest = [...byRes.keys()].reduce((a, b) => { const px = (k) => k.split(" × ").reduce((x, y) => x * y); return px(b) > px(a) ? b : a; });
    const paint = () => {
      const rates = [...byRes.get(sel.value)].sort((a, b) => b - a);
      if (!rates.includes(hz)) hz = rates[0];
      const seg = segmented(rates.map((r) => `${r} Hz`), rates.indexOf(hz), (i) => { hz = rates[i]; });
      const chip = defaultChip(`${rates[0]} Hz`, hz === rates[0], () => seg.set(0), best);
      seg.addEventListener("settled", () => chip.show(hz === rates[0]));
      hzBox.replaceChildren(chip, seg);
      resChip.show(sel.value === sharpest);
    };
    const resChip = defaultChip(sharpest, res === sharpest, () => { sel.value = sharpest; paint(); }, best);
    sel.addEventListener("change", paint);
    paint();
    const { showSafety } = await import("./app.js");
    host.append(
      section(t("resolution", "Resolution"), resChip, sel, h("div.note.after", t("resolutionNote", "The highest one is the sharpest."))),
      section(t("refresh", "Smoothness"), hzBox, h("div.note.after", t("refreshNote", "A higher number makes motion smoother."))),
      h("div.btns", h("button.btn", { onclick: async () => {
        const [width, height] = sel.value.split(" × ").map(Number);
        const asked = performance.now();
        const r = await post(monitorUrl(ctx, "mode"), { width, height, refresh_rate: hz, safety_timeout: 10 });
        if (!r.ok) throw new Error(t("modeFailed", "This screen didn't accept that. Nothing was changed."));
        if (r.safety) showSafety(r.safety, asked, ctx.rerender);
        await ctx.loadMonitors(true);
      } }, t("apply", "Apply"))),
      h("div.note.after", t("modeSafe", "If the picture disappears, just wait 10 seconds. Orbit goes back by itself.")));
  },
};

const monitor = {
  title: "Input, sound and power", key: "monitorPage",
  async render(ctx, host) {
    const list = await controlsFor(ctx, ["input", "volume", "mute", "eco_mode", "osd_lock"]);
    if (!list.length) return host.append(whyEmpty(ctx));
    host.append(...list.map((c) => controlView(ctx, c)));
    const reset = async (scope, ask) => {
      if (!confirm(ask)) return;
      const r = await post(monitorUrl(ctx, "reset"), { scope, confirm: true });
      // The monitor itself has to take it; Orbit's own part always works.
      if (!r.actions?.includes(scope === "all" ? "factory_reset_0x04" : "picture_defaults")) throw new Error(t("resetFailed", "The monitor didn't accept the reset."));
      toast(t("resetDone", "Done. The monitor is back to its normal settings."), "ok");
      ctx.rerender();
    };
    host.append(section(t("power", "Power and reset"), h("div.btns",
      h("button.btn.ghost", { onclick: async () => {
        if (confirm(t("screenOffAsk", "Turn this screen off? Move the mouse or press a key to wake it."))) {
          const r = await post(monitorUrl(ctx, "controls/power"), { value: 4, confirm: true });
          if (!r.ok) throw new Error(r.message);
        }
      } }, t("screenOff", "Turn screen off")),
      h("button.btn.ghost", { onclick: () => reset("picture", t("resetPictureAsk", "Set brightness, contrast and colors back to normal?")) }, t("resetPicture", "Reset picture")),
      h("button.btn.danger", { onclick: () => reset("all", t("resetAllAsk", "Erase every setting saved in this monitor, including its own menu settings? This can't be undone.")) }, t("resetAll", "Reset everything")))));
  },
};

// ================================================================== GAMING
const gaming = {
  title: "Gaming",
  async render(ctx, host) {
    const list = await controlsFor(ctx, ["adaptive_sync", "overdrive", "low_latency", "black_equalizer"]);
    host.append(...(list.length ? list.map((c) => controlView(ctx, c)) : [whyEmpty(ctx)]));
    host.append(section(t("more", "More"), h("div.list",
      row("motion", t("displayMode", "Screen size and smoothness"), `${t("nowAt", "Now")}: ${Math.round(ctx.state.mon?.refresh_hz || 0)} Hz`, () => ctx.push("modes")),
      row("target", t("crosshair", "Crosshair"), t("crosshairSub", "Always in the middle of your main screen"), () => ctx.push("crosshair")),
      row("layers", t("appRules", "Games and apps"), t("appRulesSub", "Use a look by itself when a game opens"), () => ctx.push("appRules")))));
  },
};

const crosshair = {
  title: "Crosshair",
  async render(ctx, host) {
    const { defaults: d, ...c } = await get("/api/v1/crosshair");
    const prev = h("div.cross-preview");
    const draw = () => {
      const s = c.size * 2 + 20;
      const cv = h("canvas", { width: s * 2, height: s * 2, style: { width: `${s}px`, height: `${s}px` } });
      drawCrosshair(cv.getContext("2d"), c, s, s);
      prev.replaceChildren(cv);
    };
    const good = { ...c }; // what is saved for sure
    const drag = debounce(() => post("/api/v1/crosshair", c, { quiet: true }).catch(() => {}), 80);
    const live = (k) => (v) => { c[k] = v; draw(); drag(); };
    const set = (k) => async (v) => {
      c[k] = v;
      draw();
      try {
        await post("/api/v1/crosshair", c, { quiet: true });
        good[k] = v;
      } catch (e) {
        c[k] = good[k];
        draw();
        throw e;
      }
    };
    const styles = ["cross", "dot", "circle", "x"];
    const names = [t("cs_cross", "Cross"), t("cs_dot", "Dot"), t("cs_circle", "Circle"), t("cs_x", "X")];
    const color = h("input.color", { type: "color", value: c.color, "aria-label": t("color", "Color") });
    color.addEventListener("input", () => live("color")(color.value));
    keeps(color, set("color"));
    host.append(toggle(t("showCrosshair", "Show crosshair"), "", c.enabled, set("enabled"), d.enabled), prev,
      choice(t("shape", "Shape"), names, styles.indexOf(c.style), (i) => set("style")(styles[i]), "", styles.indexOf(d.style)),
      h("div.ctl", heading(t("color", "Color"), follow(color, c.color.toLowerCase(), d.color, (v) => COLORS()[v] || v), color)),
      slider({ label: t("size", "Size"), value: c.size, min: 6, max: 128, onInput: live("size"), onCommit: set("size"), def: d.size }),
      slider({ label: t("thickness", "Thickness"), value: c.thickness, min: 1, max: 16, onInput: live("thickness"), onCommit: set("thickness"), def: d.thickness }),
      slider({ label: t("gap", "Space in the middle"), value: c.gap, min: 0, max: 40, onInput: live("gap"), onCommit: set("gap"), def: d.gap }));
    draw();
  },
};

function drawCrosshair(g, c, cx, cy) {
  g.scale(2, 2);
  g.globalAlpha = c.opacity;
  g.strokeStyle = g.fillStyle = c.color;
  g.lineWidth = c.thickness;
  g.lineCap = "round";
  const x = cx / 2, y = cy / 2, s = c.size / 2, gap = c.gap / 2;
  const line = (x1, y1, x2, y2) => { g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); };
  if (c.style === "cross" || c.style === "t") {
    if (c.style === "cross") line(x, y - gap - s, x, y - gap);
    line(x, y + gap, x, y + gap + s); line(x - gap - s, y, x - gap, y); line(x + gap, y, x + gap + s, y);
  } else if (c.style === "x") {
    const d = s * 0.7, gg = gap * 0.7;
    line(x - gg - d, y - gg - d, x - gg, y - gg); line(x + gg, y + gg, x + gg + d, y + gg + d);
    line(x + gg + d, y - gg - d, x + gg, y - gg); line(x - gg, y + gg, x - gg - d, y + gg + d);
  } else if (c.style === "circle") {
    g.beginPath(); g.arc(x, y, s / 2 + gap, 0, Math.PI * 2); g.stroke();
  }
  if (c.dot || c.style === "dot") { g.beginPath(); g.arc(x, y, Math.max(1, c.thickness * 0.9), 0, Math.PI * 2); g.fill(); }
}

// ================================================================== LOOKS
// The built-in looks keep their stored names (rules and shortcuts refer to them) and get friendly ones here.
const LOOKS = {
  "Native Max Refresh": () => [t("look_smooth", "Smoothest"), t("look_smooth_h", "The highest smoothness your screen can do")],
  Competitive: () => [t("look_game", "Gaming"), t("look_game_h", "Fast and clear")],
  Cinema: () => [t("look_movie", "Movies"), t("look_movie_h", "Soft, natural colors")],
  Reading: () => [t("look_read", "Reading"), t("look_read_h", "Easy on the eyes")],
  "Creator sRGB": () => [t("look_true", "True colors"), t("look_true_h", "For photos and design")],
  Night: () => [t("look_night", "Night"), t("look_night_h", "Dim and warm")],
};
const lookName = (name) => LOOKS[name]?.()[0] || name;

const profiles = {
  title: "Looks", key: "looks",
  wide: true,
  async render(ctx, host) {
    const { profiles: list, active } = await get("/api/v1/profiles");
    let everywhere = false;
    const apply = async (p) => {
      const r = await post(`/api/v1/profiles/${enc(p.name)}/apply`, { monitor_id: everywhere ? "all" : ctx.state.mon?.monitor_id });
      if (!r.ok) throw new Error(t("lookFailed", "The monitor didn't answer. Please try again."));
      toast(t("lookOn", "{name} is on").replace("{name}", lookName(p.name)), "ok");
      for (const x of grid.children) x.classList.toggle("on", x.dataset.name === p.name);
      ctx.refreshAll();
    };
    const grid = h("div.tiles", list.map((p) => h("div.tile" + (p.name === active ? ".on" : ""), { "data-name": p.name, style: { "--c": p.accent } },
      h("button.tile-main", { onclick: () => apply(p) }, h("b", lookName(p.name)), h("small", LOOKS[p.name]?.()[1] || t("look_own", "Your own look")), h("span.on-mark", svg("check"), t("on", "On"))),
      p.builtin ? null : h("button.mini-btn", { title: t("delete", "Delete"), "aria-label": `${t("delete", "Delete")}: ${p.name}`, onclick: async () => {
        if (!confirm(t("deleteAsk", "Delete “{name}”?").replace("{name}", p.name))) return;
        await del(`/api/v1/profiles/${enc(p.name)}`);
        ctx.rerender();
      } }, svg("trash")))));
    host.append(lead(t("looksLead", "Press one to use it.")), grid);
    if (ctx.state.monitors.length > 1) host.append(toggle(t("allScreens", "Use on all screens"), "", false, (v) => { everywhere = v; }));
    host.append(h("div.btns", h("button.btn", { onclick: () => ctx.push("saveProfile", { names: list.map((p) => p.name) }) }, t("saveCurrent", "Save how it looks now"))),
      section(t("automatic", "By itself"), h("div.list",
        row("clock", t("schedule", "Day and night"), t("scheduleSub", "Change brightness and warmth by itself"), () => ctx.push("schedule")),
        row("layers", t("appRules", "Games and apps"), t("appRulesSub", "Use a look by itself when a game opens"), () => ctx.push("appRules")),
        row("bolt", t("hotkeys", "Keyboard shortcuts"), t("hotkeysSub", "Change brightness or looks from anywhere"), () => ctx.push("hotkeys")))));
  },
};

const saveProfile = {
  title: "Save how it looks now", key: "saveCurrent",
  render(ctx, host) {
    const name = h("input", { type: "text", placeholder: t("lookNameHint", "For example: My evening"), "aria-label": t("name", "Name"), maxlength: 60, autofocus: true });
    const save = async () => {
      const n = name.value.trim();
      if (!n) { name.focus(); throw new Error(t("nameNeeded", "Give it a name first.")); }
      if (n in LOOKS) throw new Error(t("nameTaken", "That name is already used. Pick another one."));
      if (ctx.params.names?.includes(n) && !confirm(t("replaceAsk", "You already have “{name}”. Replace it?").replace("{name}", n))) return;
      await post("/api/v1/profiles", { name: n, description: "", accent: "#ff7a1a", capture: true, monitor_id: ctx.state.mon?.monitor_id });
      toast(t("saved", "Saved"), "ok", n);
      ctx.pop();
    };
    const btn = h("button.btn", { onclick: save }, t("save", "Save"));
    name.addEventListener("keydown", (e) => e.key === "Enter" && btn.click());
    host.append(lead(t("saveLead", "Keeps the brightness, colors and gaming settings of this screen, so you can come back to them with one press.")), name, h("div.btns", btn));
  },
};

// ================================================================== AUTOMATIC
const automation = () => get("/api/v1/automation");
const saveAutomation = (patch) => post("/api/v1/automation", patch);

/** "18:30" the way this PC writes times, like the time box next to it. */
const clock = (hhmm) => new Date(`2000-01-01T${hhmm}`).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

const schedule = {
  title: "Day and night",
  async render(ctx, host) {
    const st = await automation();
    const sc = st.config.schedule, d = st.defaults.schedule;
    const save = (patch) => saveAutomation({ schedule: patch });
    const phases = h("div.phases", { "aria-disabled": String(!sc.enabled) }, [["day", t("ph_day", "Day"), "sun"], ["evening", t("ph_evening", "Evening"), "clock"], ["night", t("ph_night", "Night"), "moon"]].map(([key, title, icon]) => {
      const p = sc[key];
      const time = h("input.time", { type: "time", value: sc[key + "_start"].padStart(5, "0"), "aria-label": `${title}: ${t("startsAt", "starts at")}` });
      keeps(time, (v) => save({ [key + "_start"]: v }));
      const set = (field) => (v) => save({ [key]: { [field]: v } });
      return h("div.phase", h("div.phase-head", h("span.ic", svg(icon)), h("b", title), named(follow(time, time.value, d[key + "_start"], clock), title), h("small", t("startsAt", "starts at")), time),
        slider({ label: t("brightness", "Brightness"), value: p.brightness, unit: "%", onCommit: set("brightness"), def: d[key].brightness }),
        slider({ label: t("warmth", "Warmth"), value: toWarmth(p.color_temp_k), unit: "%", onCommit: (v) => set("color_temp_k")(toKelvin(v)), def: toWarmth(d[key].color_temp_k) }),
        choice(t("blueLight", "Less blue light"), LEVELS(), p.low_blue_light, (i) => save({ [key]: { low_blue_light: i } }), "", d[key].low_blue_light));
    }));
    host.append(lead(t("scheduleLead", "Your screens get dimmer and warmer in the evening, and bright again in the morning.")),
      toggle(t("scheduleOn", "Change by time of day"), "", sc.enabled, async (v) => { await save({ enabled: v }); phases.setAttribute("aria-disabled", String(!v)); }, d.enabled), phases);
  },
};

const appRules = {
  title: "Games and apps",
  async render(ctx, host) {
    const st = await automation();
    const cfg = st.config.app_rules, d = st.defaults.app_rules;
    const { profiles: looks } = await get("/api/v1/profiles");
    let rules = cfg.rules.map((r) => ({ ...r }));
    const save = debounce(() => saveAutomation({ app_rules: { rules: rules.filter((r) => (r.app || r.exe || "").trim()) } }).catch(showError), 300);
    const list = h("div.rules");
    const paint = (focusLast = false) => {
      list.replaceChildren(...rules.map((r, i) => {
        const app = h("input", { type: "text", value: r.app || r.exe || "", placeholder: "game.exe", "aria-label": t("appName", "Game or app") });
        app.addEventListener("input", () => { r.app = app.value; save(); });
        const gone = !looks.some((p) => p.name === r.profile); // the look was deleted
        const look = h("select", { "aria-label": t("look", "Look") }, gone ? h("option", { value: "", selected: true, disabled: true }, t("pickOne", "Pick one…")) : null, looks.map((p) => h("option", { value: p.name, selected: p.name === r.profile }, lookName(p.name))));
        look.addEventListener("change", () => { r.profile = look.value; save(); });
        return h("div.rule", app, look, sw(r.enabled !== false, (v) => { r.enabled = v; save(); }, `${t("on", "On")}: ${r.app || ""}`),
          h("button.mini-btn.dark", { title: t("delete", "Delete"), "aria-label": `${t("delete", "Delete")}: ${r.app || ""}`, onclick: () => { rules.splice(i, 1); save(); paint(); } }, svg("trash")));
      }));
      if (focusLast) list.lastElementChild?.querySelector("input").focus();
    };
    paint();
    host.append(lead(t("appRulesLead", "When you open one of these, Orbit uses the look you chose. When you close it, your own look comes back.")),
      toggle(t("appRulesOn", "Change look for games and apps"), "", cfg.enabled, (v) => saveAutomation({ app_rules: { enabled: v } }), d.enabled), list,
      h("div.btns", h("button.btn.ghost", { onclick: () => { rules.push({ app: "", profile: looks[0]?.name, enabled: true }); paint(true); } }, t("addApp", "Add a game or app")),
        h("button.btn.ghost", { onclick: () => {
          if (!confirm(t("listAsk", "Replace your list with Orbit's own list?"))) return;
          rules = d.rules.map((r) => ({ ...r }));
          save();
          paint();
        } }, svg("undo"), t("defaultList", "Default list"))),
      h("div.note.after", t("appNameHelp", "Write the program's file name. To find it: open the game, press Ctrl + Shift + Esc, right-click the game and choose “Go to details”.")));
  },
};

/** The key by its place on the keyboard, so it also works while typing Bangla. Undefined: Windows can't use it. */
function keyName(e) {
  const m = /^(?:Key([A-Z])|Digit(\d)|(F\d{1,2}))$/.exec(e.code);
  return m ? m[1] || m[2] || m[3] : { ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right", Space: "Space", Equal: "Plus", NumpadAdd: "Plus", Minus: "Minus",
    PageUp: "PgUp", PageDown: "PgDn", Home: "Home", End: "End", Enter: "Enter" }[e.code];
}

const hotkeys = {
  title: "Keyboard shortcuts",
  async render(ctx, host) {
    const st = await automation();
    const hk = st.config.hotkeys;
    if (!st.hotkeys_supported) return host.append(h("div.empty", t("hotkeysNA", "Shortcuts work on Windows only.")));
    const words = (b) => b.action === "brightness_delta" ? (b.params?.delta > 0 ? t("act_up", "Brighter") : t("act_down", "Darker"))
      : b.action === "crosshair_toggle" ? t("act_cross", "Crosshair on or off") : b.action === "apply_profile" ? `${t("look", "Look")}: ${lookName(b.params?.profile)}` : b.action;
    host.append(toggle(t("hotkeysOn", "Use shortcuts"), "", hk.enabled, async (v) => { await saveAutomation({ hotkeys: { enabled: v } }); if (v) setTimeout(ctx.rerender, 400); }, st.defaults.hotkeys.enabled));
    if (st.hotkeys_failed?.length) host.append(h("div.ctl", h("div.warn", `${t("hotkeysTaken", "Another program already uses this. Pick a different one:")} ${st.hotkeys_failed.join(", ")}`)));
    const binds = hk.bindings.map((b) => ({ ...b }));
    host.append(...binds.map((b) => {
      const combo = h("input.combo", { type: "text", value: b.combo, readonly: true, "aria-label": `${words(b)}: ${t("shortcut", "shortcut")}` });
      combo.addEventListener("keydown", (e) => {
        if (["Tab", "Escape", "Control", "Alt", "Shift", "Meta"].includes(e.key)) return;
        e.preventDefault();
        if (!(e.ctrlKey || e.altKey || e.metaKey) && !/^F\d{1,2}$/.test(e.key)) return toast(t("comboNeedsCtrl", "Use Ctrl or Alt together with another key, for example Ctrl + Alt + G."), "err");
        const key = keyName(e);
        if (!key) return toast(t("comboUnknown", "This key can't be used. Try a letter, a number or an arrow key."), "err");
        combo.set([e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Win", key].filter(Boolean).join("+"));
      });
      combo.set = async (keys) => {
        const old = b.combo;
        b.combo = combo.value = keys;
        try {
          await saveAutomation({ hotkeys: { bindings: binds } });
          toast(t("saved", "Saved"), "ok", keys);
        } catch (err) {
          b.combo = combo.value = old;
          showError(err);
        }
        settled(combo, b.combo);
      };
      const def = st.defaults.hotkeys.bindings.find((x) => x.id === b.id)?.combo;
      return h("div.ctl", heading(words(b), follow(combo, b.combo, def, (v) => v), combo));
    }), h("div.note.after", t("comboHelp", "Click a box and press the keys you want.")));
  },
};

// ================================================================== BRIGHTNESS KEYS
const COLORS = () => ({ auto: t("autoColor", "Automatic"), "#ff7a1a": t("orange", "Orange"), "#f43f5e": t("red", "Red"), "#a855f7": t("purple", "Purple"), "#3aa7ff": t("blue", "Blue"),
  "#22d3ee": t("cyan", "Cyan"), "#22c55e": t("green", "Green"), "#eab308": t("yellow", "Yellow"), "#ffffff": t("white", "White") });

/** Round colour buttons with a name for everybody. onpick(color) may return a promise. */
function colorDots(names, active, onpick) {
  const box = h("div.swatches", names.map((c) => {
    const b = h("button.swatch", { title: COLORS()[c], "aria-label": COLORS()[c], "aria-pressed": String(c === active), style: { background: c === "auto" ? "conic-gradient(#ff7a1a, #eab308, #22c55e, #3aa7ff, #a855f7, #ff7a1a)" : c },
      onclick: () => box.set(c) });
    b.dataset.color = c;
    return b;
  }));
  box.set = async (c) => {
    await onpick(c);
    for (const x of box.children) x.setAttribute("aria-pressed", String(x.dataset.color === c));
    settled(box, c);
  };
  return box;
}

const brightnessKeys = {
  title: "Brightness keys and popup",
  wide: true,
  async render(ctx, host) {
    const st = await automation();
    const keys = st.config.brightness_keys, d = st.defaults.brightness_keys, dp = st.defaults.popup;
    if (st.brightness_keys_supported) {
      host.append(
        toggle(t("fnKeys", "Fn brightness keys follow the mouse"), t("fnKeysNote", "The keys change the screen your mouse is on."), keys.enabled, (v) => saveAutomation({ brightness_keys: { enabled: v } }), d.enabled),
        toggle(t("hideWinPopup", "Hide the Windows brightness popup"), t("hideWinPopupNote", "Only Orbit's popup is shown. The volume popup stays as it is."), keys.hide_system_popup, (v) => saveAutomation({ brightness_keys: { hide_system_popup: v } }), d.hide_system_popup),
        choice(t("keyStep", "Change with each press"), ["5%", "10%", "20%"], [5, 10, 20].indexOf(keys.step), (i) => saveAutomation({ brightness_keys: { step: [5, 10, 20][i] } }), "", [5, 10, 20].indexOf(d.step)));
    }
    let g = await get("/api/v1/brightness-popup");
    if (!g.available) return;
    const save = async (patch) => {
      await saveAutomation({ popup: patch });
      post("/api/v1/brightness-popup/preview", {}, { quiet: true }).catch(() => null);
      g = await get("/api/v1/brightness-popup");
      paint();
    };
    const grid = h("div.popup-grid", { role: "group", "aria-label": t("popupStyle", "Popup style") });
    const picks = g.styles.map((s) => h("button.popup-pick", { "data-id": s.id, onclick: () => grid.set(s.id) }, h("span.popup-shot", h("img", { alt: "" })), h("b", t("popup_" + s.id, s.label))));
    grid.append(...picks);
    grid.set = async (id) => { await save({ style: id }); settled(grid, id); };
    const paint = () => g.styles.forEach((s, i) => { picks[i].querySelector("img").src = s.image; picks[i].setAttribute("aria-pressed", String(s.id === g.config.style)); });
    paint();
    const pick = (label, key, values, labels) => choice(label, labels, values.indexOf(g.config[key]), (i) => save({ [key]: values[i] }), "", values.indexOf(dp[key]));
    const dots = colorDots(Object.keys(COLORS()), g.config.color, (c) => save({ color: c }));
    host.append(section(null, heading(t("popupStyle", "Popup style"), follow(grid, g.config.style, dp.style, (id) => t("popup_" + id, g.styles.find((x) => x.id === id).label))), grid),
      pick(t("size", "Size"), "size", ["small", "medium", "large"], [t("small", "Small"), t("medium", "Medium"), t("large", "Large")]),
      h("details.more", h("summary", t("moreOptions", "More options")),
        h("div.ctl", heading(t("color", "Color"), follow(dots, g.config.color, dp.color, (c) => COLORS()[c]), dots)),
        pick(t("popupTheme", "Background"), "theme", ["dark", "light", "glass"], [t("dark", "Dark"), t("light", "Light"), t("glass", "See-through")]),
        pick(t("popupPosition", "Place"), "position", g.positions, [t("auto", "Auto"), t("bottom", "Bottom"), t("top", "Top"), t("left", "Left"), t("right", "Right"), t("center", "Center"), t("nearMouse", "Near the mouse")]),
        toggle(t("popupName", "Show the screen's name"), "", g.config.show_name, (v) => save({ show_name: v }), dp.show_name)),
      h("div.btns", h("button.btn.ghost", { onclick: async () => {
        const r = await post("/api/v1/brightness-popup/preview", {});
        if (!r.ok) throw new Error(t("popupNoDesktop", "The popup only shows in the Orbit app."));
      } }, t("popupTry", "Show it on the screen"))));
  },
};

// ================================================================== SETTINGS
let saveChain = Promise.resolve();
/** Settings are saved strictly one after another, so quick changes can't overwrite each other. */
function saveSettings(patch) {
  const run = saveChain.then(async () => {
    const st = await post("/api/v1/settings", patch);
    (await import("./perf.js")).updatePerf(st);
    localStorage.setItem("orbit.settings", JSON.stringify(st));
    return st;
  });
  saveChain = run.catch(() => {});
  return run;
}

function settingRow(icon, title, desc, control, chip) {
  return h("div.setting", h("span.ic", svg(icon)), h("div.setting-text", h("b", title), desc ? h("small", desc) : null, named(chip, title)), control);
}

const settings = {
  title: "Settings",
  async render(ctx, host) {
    const { perf } = await import("./perf.js");
    const [st, auto] = await Promise.all([get("/api/v1/settings"), automation()]);
    const rt = st.runtime || {};
    if (rt.admin_required && !rt.admin) {
      host.append(h("div.warn.big", t("adminNeeded", "Orbit needs permission to control your monitor. Close Orbit, open it again and click Yes when Windows asks.")));
    }
    const lang = h("select.compact", { "aria-label": t("language", "Language") }, Object.entries(LANGS).map(([k, v]) => h("option", { value: k, selected: k === currentLang() }, v)));
    const setLanguage = () => { localStorage.setItem("orbit.lang", lang.value); setLang(lang.value); applyStaticStrings(); ctx.refreshAll(); ctx.rerender(); };
    lang.addEventListener("change", setLanguage);
    const windowsLang = LANGS[navigator.language.slice(0, 2)] ? navigator.language.slice(0, 2) : "en"; // what a new Orbit starts with
    const { applyAccent } = await import("./app.js");
    const accents = ["#ff7a1a", "#f43f5e", "#a855f7", "#22d3ee", "#22c55e", "#eab308"];
    // Moving background: follows Windows ("system") until the user picks something.
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const D = st.defaults, fx = { performance: st.performance, animations: st.animations, fps_limit: st.fps_limit };
    const names = { auto: t("fx_auto", "Automatic"), high: t("fx_high", "Best looking"), low: t("fx_low", "Saves battery"), off: t("fx_off", "Off") };
    const normal = reduced ? "off" : D.performance;
    const isNormal = () => fx.performance === D.performance && fx.fps_limit === D.fps_limit && (fx.animations === D.animations || fx.animations === (reduced ? "off" : "on"));
    const shown = perf.motionReduced ? "off" : fx.performance;
    const quality = h("select.compact", { "aria-label": t("effects", "Moving background") },
      names[shown] ? null : h("option", { value: "", selected: true, disabled: true }, t("pickOne", "Pick one…")), // a choice of an older version
      Object.entries(names).map(([k, name]) => h("option", { value: k, selected: k === shown }, name)));
    keeps(quality, async (v) => {
      const patch = v === normal ? { animations: D.animations, performance: D.performance } : v === "off" ? { animations: "off" } : { animations: "on", performance: v };
      await saveSettings({ ...patch, fps_limit: D.fps_limit });
      Object.assign(fx, patch, { fps_limit: D.fps_limit });
    });
    const fxChip = defaultChip(names[normal], isNormal(), () => quality.set(normal));
    quality.addEventListener("settled", () => fxChip.show(isNormal()));
    const accentNow = localStorage.getItem("orbit.accent") || accents[0];
    const dots = colorDots(accents, accentNow, applyAccent);
    const keep = sw(auto.config.wake_recovery.restore_max_refresh, (v) => saveAutomation({ wake_recovery: { restore_max_refresh: v } }), t("keepMode", "Keep my resolution after sleep"));
    const card = sw(st.hardware_acceleration, async (v) => paintBanner(await saveSettings({ hardware_acceleration: v })), t("accel3d", "Use the graphics card"));

    const banner = h("div.restart-banner");
    const paintBanner = (s) => banner.replaceChildren(...(s.restart_required && s.runtime?.restart_supported ? [h("span", t("restartToApply", "Restart Orbit to use this change.")),
      h("button.btn", { onclick: () => post("/api/v1/app/restart") }, t("restartNow", "Restart now"))] : []));
    paintBanner(st);
    host.append(
      h("div.list", auto.brightness_keys_supported ? row("sun", t("brightnessKeys", "Brightness keys and popup"), t("brightnessKeysSub", "Fn keys, and how the popup looks"), () => ctx.push("brightnessKeys")) : null),
      section(t("appearance", "Look and feel"), h("div.settings-group",
        settingRow("globe", t("language", "Language"), null, lang,
          defaultChip(LANGS[windowsLang], currentLang() === windowsLang, () => { lang.value = windowsLang; setLanguage(); }, { solo: true })),
        settingRow("palette", t("accent", "Color"), null, dots, follow(dots, accentNow, accents[0], (c) => COLORS()[c])),
        settingRow("motion", t("effects", "Moving background"), t("effectsNote", "The glowing ring and dots in this window"), quality, fxChip))),
      section(t("fixes", "If something is wrong"), h("div.settings-group",
        settingRow("monitor", t("keepMode", "Keep my resolution after sleep"), t("keepModeNote", "Puts it back if Windows changes it"), keep,
          follow(keep, auto.config.wake_recovery.restore_max_refresh, auto.defaults.wake_recovery.restore_max_refresh, onOff)),
        rt.restart_supported ? settingRow("layers", t("accel3d", "Use the graphics card"), t("accel3dNote", "Turn off if this window flickers or stays black"), card,
          follow(card, st.hardware_acceleration, st.defaults.hardware_acceleration, onOff)) : null, banner)),
      section(null, h("div.list",
        row("info", t("help", "Help"), t("helpSub", "How to use Orbit"), () => ctx.push("help")),
        row("list", t("report", "Report a problem"), t("reportSub", "Save a file for whoever helps you"), () => ctx.push("report")))));
  },
};

const report = {
  title: "Report a problem",
  async render(ctx, host) {
    const { errors } = await get("/api/v1/logs/errors");
    const saved = h("div");
    host.append(lead(t("reportLead", "Something not working? Save a report file and send it to the person who helps you. It has no passwords or personal files in it.")),
      h("div.btns", h("button.btn", { onclick: async () => {
        const r = await post("/api/v1/logs/errors/export", {});
        saved.replaceChildren(h("div.saved", h("span", t("savedAt", "Saved here:"), " ", h("b", r.path)), h("button.btn.ghost", { onclick: () => copyText(r.path) }, t("copy", "Copy"))));
      } }, t("saveReport", "Save report file"))), saved,
      section(t("recentProblems", "Recent problems"), errors.length ? h("div.problems", errors.slice(-20).reverse().map((e) => h("div", h("small", new Date(e.timestamp).toLocaleString()), h("span", e.message))))
        : h("div.empty", t("noProblems", "None. Everything looks fine."))));
  },
};

const help = {
  title: "Help",
  async render(ctx, host) {
    const tips = [
      ["sun", t("tip_fn", "Change brightness"), t("tip_fn_h", "Drag the ring or the bar, or press your Fn brightness keys. The keys change the screen your mouse is on.")],
      ["monitor", t("tip_switch", "Choose a screen"), t("tip_switch_h", "Press the screen's name at the top right.")],
      ["moon", t("tip_night", "Tired eyes at night?"), t("tip_night_h", "Turn on Eye comfort, or let Day and night do it by itself.")],
      ["power", t("tip_tray", "Where is Orbit?"), t("tip_tray_h", "Closing the window keeps Orbit running next to the clock. Right-click its icon there to quit.")],
      ["info", t("tip_dark", "Brightness does nothing?"), t("tip_dark_h", "Open the menu with the buttons on the monitor and turn on DDC/CI.")],
    ];
    const a = await get("/api/v1/about");
    host.append(h("div.tips", tips.map(([icon, title, text]) => h("div.tip", h("span.ic", svg(icon)), h("div", h("b", title), h("p", text))))),
      h("p.about", `Orbit Display Studio ${a.version} · ${a.publisher}`),
      a.homepage ? h("div.btns", h("a.btn.ghost", { href: a.homepage, target: "_blank", rel: "noopener" }, t("homepage", "Website and updates"))) : null);
  },
};

export const PAGES = { comfort, picture, hdr, modes, monitor, gaming, crosshair, profiles, saveProfile, schedule, appRules, hotkeys, brightnessKeys, settings, report, help };
for (const page of Object.values(PAGES)) {
  const render = page.render;
  page.render = async (ctx, host) => { await render(ctx, host); allBack(host); };
}
export { lookName };
