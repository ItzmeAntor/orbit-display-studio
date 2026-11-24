// Sheet pages. Each page: { title, wide?, render(ctx, host) }.
import { h, svg, get, post, del, enc, toast, throttle, debounce } from "./lib.js";
import { t, LANGS, setLang, currentLang, applyStaticStrings } from "./i18n.js";
import { openLab } from "./lab.js";

const mid = (ctx) => enc(ctx.state.mon?.monitor_id || "default");
const COLORS = ["#ff6a1a", "#ffa23a", "#f7dc2e", "#5cc94a", "#a945e8", "#3aa7ff", "#ff4f8b", "#8d8d8d"];

// ------------------------------------------------------------------ building blocks
function row(icon, title, sub, onclick) {
  return h("button.row", { onclick }, h("span.ic", svg(icon)), h("span", h("b", title), sub ? h("small", sub) : null), h("span.go", svg("arrow")));
}

function section(title, ...kids) {
  return h("section", title ? h("h4", title) : null, ...kids);
}

function statBlock({ title, note, big, segments = [], footnote, boxed }) {
  const total = segments.reduce((a, s) => a + Math.max(0, s.value), 0) || 1;
  return h("div",
    h("div.stat-head", h("b", title), note ? h("small", note) : null),
    big !== undefined ? h("div.stat-big", big) : null,
    segments.length ? h("div.segbar", { role: "img", "aria-label": segments.map((s) => `${s.label} ${s.value}`).join(", ") },
      segments.map((s, i) => h("span", { style: { flexBasis: `${(Math.max(0, s.value) / total) * 100}%`, background: s.color || COLORS[i % COLORS.length], borderRight: "1.5px solid #fff" } }))) : null,
    segments.length ? h("div.legend", segments.map((s, i) => h("div", h("small", s.label), h("b", h("i", { style: { background: s.color || COLORS[i % COLORS.length] } }), s.display ?? s.value)))) : null,
    footnote ? h("p", { style: { fontWeight: 600, fontSize: "13.5px", margin: "14px 0 0" } }, footnote) : null,
    boxed ? h("div.boxed", h("small", boxed.label), h("div.stat-big", boxed.big)) : null,
  );
}

function sw(checked, onchange, label, disabled = false) {
  const b = h("button.switch", { role: "switch", "aria-checked": String(!!checked), "aria-label": label, disabled });
  let busy = false;
  b.addEventListener("click", async () => {
    if (busy) return; // ignore clicks while the previous change is still being saved
    const before = b.getAttribute("aria-checked") === "true";
    const v = !before;
    busy = true;
    b.setAttribute("aria-busy", "true");
    b.setAttribute("aria-checked", String(v));
    try {
      await onchange(v);
    } catch (e) {
      b.setAttribute("aria-checked", String(before)); // show the real state again
      toast(e?.message || t("saveFailed", "Couldn't save that change"), "err");
    } finally {
      busy = false;
      b.removeAttribute("aria-busy");
    }
  });
  return b;
}

function slider({ label, value, min = 0, max = 100, step = 1, unit = "", disabled = false, onInput, onCommit, code, note }) {
  const out = h("output", `${value ?? "—"}${unit}`);
  const inp = h("input", { type: "range", min, max, step, value: value ?? min, disabled, "aria-label": label });
  const paint = () => inp.style.setProperty("--p", `${((inp.value - min) / (max - min || 1)) * 100}%`);
  paint();
  inp.addEventListener("input", () => { out.textContent = `${inp.value}${unit}`; paint(); onInput?.(Number(inp.value)); });
  inp.addEventListener("change", () => onCommit?.(Number(inp.value)));
  return h("div.ctl", h("div.ctl-top", h("label", label, code ? " " : null, code ? h("span.code", code) : null), out), inp, note ? h("div.note", note) : null);
}

function segmented(labels, value, onpick, disabled = false) {
  const wrap = h("div.seg", { role: "group" });
  labels.forEach((lab, i) => {
    const b = h("button", { "aria-pressed": String(i === value), disabled }, lab);
    b.addEventListener("click", () => {
      for (const x of wrap.children) x.setAttribute("aria-pressed", "false");
      b.setAttribute("aria-pressed", "true");
      onpick(i);
    });
    wrap.append(b);
  });
  return wrap;
}

function kv(pairs) {
  return h("dl.kv", pairs.filter(([, v]) => v !== undefined && v !== null && v !== "").flatMap(([k, v]) => [h("dt", k), h("dd", String(v))]));
}

function warnList(res) {
  for (const w of res?.warnings || []) toast(w.message, w.level === "info" ? "" : "err", t("heads", "Heads-up"));
}

// One generic renderer for every brand-neutral control from /controls.
function controlView(ctx, c) {
  const url = `/api/v1/monitors/${mid(ctx)}/controls/${c.key}`;
  const disabled = !c.available;
  const send = async (value, background = false) => {
    try {
      const res = await post(url, { value, background }, { quiet: background });
      if (!background) warnList(res);
      if (res.sequenced) toast(t("sequenced", "Applied with a safe firmware sequence"), "ok");
      return res;
    } catch (e) { if (background) toast(e.message, "err"); }
  };
  const label = t("ctl_" + c.key, c.label);
  const note = [c.note, disabled ? t("notAvailable", "Not reported by this monitor") : ""].filter(Boolean).join(" · ");
  if (c.levels) {
    const labels = (c.labels || c.levels.map(String)).map((x) => t("lvl_" + x, x));
    return h("div.ctl", h("div.ctl-top", h("label", label, " ", h("span.code", c.code_hex))), segmented(labels, c.value ?? -1, (i) => send(i), disabled), note ? h("div.note", note) : null);
  }
  if (c.options && Object.keys(c.options).length) {
    const sel = h("select", { disabled, "aria-label": label },
      c.value === null || c.value === undefined || c.options[String(c.value)] ? null : h("option", { value: c.value }, `${c.value}`),
      Object.entries(c.options).map(([k, v]) => h("option", { value: k, selected: String(c.value) === k }, v)));
    sel.addEventListener("change", () => send(Number(sel.value)));
    return h("div.ctl", h("div.ctl-top", h("label", label, " ", h("span.code", c.code_hex))), sel, note ? h("div.note", note) : null);
  }
  const max = c.scale ? (c.max ?? 100) : (c.maximum || c.max || 100);
  const push = throttle((v) => send(v, true), 80);
  return slider({ label, value: c.value, min: c.min ?? 0, max, disabled, code: c.code_hex, note, onInput: push, onCommit: (v) => send(v, true) });
}

async function controlsFor(ctx, groups, keys) {
  const data = await get(`/api/v1/monitors/${mid(ctx)}/controls`);
  ctx.state.controls = data;
  return data.controls.filter((c) => (groups ? groups.includes(c.group) : true) && (!keys || keys.includes(c.key)));
}

function noDdcHint(ctx) {
  const m = ctx.state.mon;
  if (!m || m.ddc_supported) return null;
  return h("div.empty", m.is_internal ? t("internalHint", "Built-in panels use the system backlight and software color — open Software color below.")
    : t("ddcHint", "This monitor isn't answering DDC/CI. Enable \"DDC/CI\" in its on-screen menu, then re-detect displays."));
}

// ================================================================== PICTURE & COLOR
const picture = {
  title: "Picture & Color",
  async render(ctx, host) {
    const ctl = await controlsFor(ctx, ["picture", "color"]);
    const gains = ["red_gain", "green_gain", "blue_gain"].map((k) => ctl.find((c) => c.key === k));
    host.append(h("p.lead", t("pictureLead", "Hardware picture controls go straight to the monitor. Everything else runs through Orbit's software color pipeline, so it works on any screen.")));
    if (gains.every((g) => g && g.value !== null)) {
      host.append(statBlock({
        title: t("whiteBalance", "White balance"), note: `${t("maxEach", "max")} ${gains[0].maximum ?? 100}`,
        big: gains.map((g) => g.value).join(" / "),
        segments: [
          { label: t("red", "Red"), value: gains[0].value, color: "#ff5a4a" },
          { label: t("green", "Green"), value: gains[1].value, color: "#4fcf6a" },
          { label: t("blue", "Blue"), value: gains[2].value, color: "#4a8bff" },
        ],
        footnote: Math.max(...gains.map((g) => g.value)) - Math.min(...gains.map((g) => g.value)) <= 3 ? t("balanced", "Channels are balanced — neutral white.") : t("tinted", "Channels differ — whites are tinted."),
      }));
    }
    const hint = noDdcHint(ctx);
    if (hint) host.append(hint);
    const pic = ctl.filter((c) => c.group === "picture" && c.key !== "brightness" && c.available);
    const col = ctl.filter((c) => c.group === "color" && c.available);
    if (pic.length) host.append(section(t("picture", "Picture"), pic.map((c) => controlView(ctx, c))));
    if (col.length) host.append(section(t("color", "Color"), col.map((c) => controlView(ctx, c))));
    host.append(section(t("more", "More"), h("div.list",
      row("palette", t("softColor", "Software color"), t("softColorSub", "Gamma, temperature, gains — any display"), () => ctx.push("softColor")),
      row("moon", t("comfort", "Eye comfort"), t("comfortSub", "Low blue light on every brand"), () => ctx.push("comfort")),
      row("hdr", "HDR", t("hdrSub", "HDR switch and SDR content brightness"), () => ctx.push("hdr")),
      row("gpu", t("gpuColor", "GPU color"), t("gpuColorSub", "Digital vibrance and hue"), () => ctx.push("gpuColor")),
      row("heart", t("health", "Color pipeline health"), t("healthSub", "Find stacked filters and conflicts"), () => ctx.push("health")),
    )));
  },
};

const softColor = {
  title: "Software color",
  async render(ctx, host) {
    let lut = await get(`/api/v1/monitors/${mid(ctx)}/lut`);
    host.append(h("p.lead", t("softLead", "A 256-step gamma ramp applied by the operating system. Works on laptops, TVs and monitors without DDC/CI.")));
    const curve = h("canvas.curve", { width: 600, height: 150, "aria-label": t("curve", "Transfer curve preview") });
    const draw = () => {
      const g = curve.getContext("2d"), W = curve.width, H = curve.height;
      g.clearRect(0, 0, W, H);
      g.strokeStyle = "rgba(255,255,255,.08)";
      for (let i = 1; i < 4; i++) { g.beginPath(); g.moveTo((W * i) / 4, 0); g.lineTo((W * i) / 4, H); g.stroke(); g.beginPath(); g.moveTo(0, (H * i) / 4); g.lineTo(W, (H * i) / 4); g.stroke(); }
      const k = kelvin(lut.color_temp_k), blue = lut.blue_light_filter / 100;
      const gains = [lut.red_gain * k[0], lut.green_gain * k[1] * (1 - 0.12 * blue), lut.blue_gain * k[2] * (1 - 0.55 * blue)];
      ["#ff5a4a", "#4fcf6a", "#4a8bff"].forEach((col, ch) => {
        g.strokeStyle = col; g.lineWidth = 2.2; g.beginPath();
        for (let i = 0; i <= 64; i++) {
          let x = i / 64;
          if (lut.enabled) {
            const lift = (lut.black_boost / 100) * 0.22;
            x = Math.min(1, x + lift * (1 - x) * (1 - x));
            x = Math.pow(x, 1 / lut.gamma);
            x = (x - 0.5) * (1 + (lut.contrast - 50) / 80) + 0.5;
            x = Math.max(0, Math.min(1, x * gains[ch] * (lut.brightness / 100)));
          }
          const px = (i / 64) * W, py = H - x * H;
          i ? g.lineTo(px, py) : g.moveTo(px, py);
        }
        g.stroke();
      });
    };
    const apply = throttle(() => post(`/api/v1/monitors/${mid(ctx)}/lut?async=true`, lut, { quiet: true }).catch((e) => toast(e.message, "err")), 90);
    const field = (key, label, min, max, step = 1, unit = "") => slider({
      label, value: lut[key], min, max, step, unit,
      onInput: (v) => { lut[key] = v; lut.enabled = true; enable.setAttribute("aria-checked", "true"); draw(); apply(); },
    });
    const enable = sw(lut.enabled, async (v) => { lut.enabled = v; draw(); await post(`/api/v1/monitors/${mid(ctx)}/lut`, lut); }, t("enable", "Enable"));
    host.append(h("div.ctl", h("div.ctl-top", h("label", t("enableSoft", "Software color active")), enable)), curve);
    host.append(section(t("tone", "Tone"),
      field("brightness", t("ctl_brightness", "Brightness"), 10, 120, 1, "%"),
      field("contrast", t("ctl_contrast", "Contrast"), 0, 100),
      field("gamma", t("ctl_gamma", "Gamma"), 0.4, 2.8, 0.05),
      field("black_boost", t("shadowLift", "Shadow lift"), 0, 100)));
    host.append(section(t("color", "Color"),
      field("color_temp_k", t("temperature", "Temperature"), 1900, 10000, 100, "K"),
      field("blue_light_filter", t("blueFilter", "Blue-light filter"), 0, 100, 1, "%"),
      h("div.grid3",
        field("red_gain", t("red", "Red"), 0.2, 1.5, 0.01),
        field("green_gain", t("green", "Green"), 0.2, 1.5, 0.01),
        field("blue_gain", t("blue", "Blue"), 0.2, 1.5, 0.01))));
    host.append(h("div.btns",
      h("button.btn.ghost", { onclick: async () => { await post(`/api/v1/monitors/${mid(ctx)}/lut/reset`); toast(t("resetDone", "Reset"), "ok"); ctx.rerender(); } }, t("resetIdentity", "Reset to neutral"))));
    requestAnimationFrame(draw);
  },
};

function kelvin(K) {
  const k = Math.max(1000, Math.min(12000, K)) / 100;
  const f = (v) => Math.max(0, Math.min(255, v));
  let r, g, b;
  if (k <= 66) { r = 255; g = 99.47 * Math.log(k) - 161.12; b = k <= 19 ? 0 : 138.52 * Math.log(k - 10) - 305.04; }
  else { r = 329.7 * Math.pow(k - 60, -0.1332); g = 288.12 * Math.pow(k - 60, -0.0755); b = 255; }
  const r65 = 255, g65 = 99.47 * Math.log(65) - 161.12, b65 = 138.52 * Math.log(55) - 305.04;
  const v = [f(r) / r65, f(g) / g65, f(b) / b65].map((x) => Math.max(0.25, Math.min(1, x)));
  const m = Math.max(...v);
  return v.map((x) => x / m);
}

const comfort = {
  title: "Eye comfort",
  async render(ctx, host) {
    host.append(h("p.lead", t("comfortLead", "Orbit uses the monitor's own low-blue-light mode when its vendor pack knows it, and a software tint on everything else.")));
    let level = 0, temp = 6500;
    const apply = debounce(async () => {
      const r = await post(`/api/v1/monitors/${mid(ctx)}/comfort`, { level, color_temp_k: temp });
      toast(r.method === "hardware" ? t("comfortHw", "Monitor's hardware filter set") : t("comfortSw", "Software tint applied"), r.ok ? "ok" : "err");
    }, 250);
    host.append(section(t("level", "Level"), segmented([t("lvl_Off", "Off"), t("lvl_Low", "Low"), t("lvl_Medium", "Medium"), t("lvl_High", "High"), t("lvl_Max", "Max")], 0, (i) => { level = i; apply(); })));
    host.append(slider({ label: t("temperature", "Temperature"), value: temp, min: 2700, max: 6500, step: 100, unit: "K", onCommit: (v) => { temp = v; apply(); } }));
    host.append(h("div.note", { style: { marginTop: "10px", color: "#6b6468", fontSize: "13px" } }, t("comfortTip", "Tip: Profiles & Automation → Schedule changes this automatically at sunset.")));
  },
};

const hdr = {
  title: "HDR",
  async render(ctx, host) {
    const m = ctx.state.mon;
    const sdr = await get(`/api/v1/monitors/${mid(ctx)}/sdr-brightness`).catch(() => null);
    host.append(statBlock({ title: t("sdrWhite", "SDR content white"), note: m.hdr_supported ? t("hdrCapable", "HDR capable") : t("hdrNotCapable", "HDR not reported"),
      big: sdr ? `${Math.round(sdr.nits)} nits` : "—" }));
    host.append(h("div.ctl", h("div.ctl-top", h("label", t("hdrSwitch", "High dynamic range")),
      sw(m.hdr_enabled, async (v) => {
        const r = await post(`/api/v1/monitors/${mid(ctx)}/hdr`, { enabled: v });
        toast(r.message, r.ok ? "ok" : "err");
        await ctx.loadMonitors(true);
      }, "HDR", !m.hdr_supported))));
    if (sdr?.supported !== false) {
      host.append(slider({ label: t("sdrBrightness", "SDR content brightness"), value: sdr?.level_pct ?? 0, unit: "%",
        onCommit: async (v) => { const r = await post(`/api/v1/monitors/${mid(ctx)}/sdr-brightness`, { value: v }); toast(r.message, r.ok ? "ok" : "err"); } }));
    }
    host.append(h("div.note", { style: { marginTop: "10px", color: "#6b6468", fontSize: "13px" } }, t("hdrNote", "HDR switching and SDR white level are available on Windows 10/11. Other systems manage HDR in their display settings.")));
  },
};

const gpuColor = {
  title: "GPU color",
  async render(ctx, host) {
    const c = await get(`/api/v1/monitors/${mid(ctx)}/gpu-color`);
    if (!c.attached) {
      host.append(h("div.empty", t("gpuNo", "GPU-level vibrance needs an NVIDIA GPU driving this display on Windows. Use Software color for the same effect everywhere.")));
      return;
    }
    const send = throttle((body) => post(`/api/v1/monitors/${mid(ctx)}/gpu-color`, body, { quiet: true }), 100);
    host.append(slider({ label: t("vibrance", "Digital vibrance"), value: c.digital_vibrance, onInput: (v) => send({ vibrance: v }) }));
    host.append(slider({ label: t("hue", "Hue"), value: c.hue_angle, min: 0, max: 359, unit: "°", onInput: (v) => send({ hue: v }) }));
    host.append(h("div.btns", h("button.btn.ghost", { onclick: async () => { await post(`/api/v1/monitors/${mid(ctx)}/gpu-color`, { vibrance: 50, hue: 0 }); ctx.rerender(); } }, t("neutral", "Neutral"))));
  },
};

const health = {
  title: "Color pipeline health",
  async render(ctx, host) {
    const r = await get(`/api/v1/monitors/${mid(ctx)}/color-health`);
    const badge = r.status === "healthy" ? "ok" : r.status === "warning" ? "warn" : "bad";
    host.append(h("div.stat-head", h("b", t("status", "Status")), h("span.badge." + badge, t("st_" + r.status, r.status))));
    host.append(kv([
      ["HDR", r.hdr_enabled ? t("on", "On") : t("off", "Off")],
      [t("acm", "Auto color management"), r.auto_color_management ? t("on", "On") : t("off", "Off")],
      [t("nightLight", "Night light"), r.night_light ? t("on", "On") : t("off", "Off")],
      [t("softColor", "Software color"), r.software_lut ? t("on", "On") : t("off", "Off")],
      [t("icc", "ICC profile"), r.icc_profile || "—"],
      [t("gpuColor", "GPU color"), r.gpu_color_attached ? `${r.gpu_vibrance} / ${r.gpu_hue}°` : "—"],
    ]));
    if (r.conflicts.length) host.append(section(t("conflicts", "Conflicts"), r.conflicts.map((c) => h("div.ctl", h("div.warn", c)))));
    if (r.recommendations.length) host.append(section(t("recommendations", "Recommendations"), r.recommendations.map((c) => h("div.ctl", h("div.note", c)))));
    host.append(h("div.btns", h("button.btn", { onclick: async () => { await post(`/api/v1/monitors/${mid(ctx)}/color-health/reset`); toast(t("resetDone", "Reset"), "ok"); ctx.rerender(); } }, t("resetPipeline", "Reset color pipeline"))));
  },
};

// ================================================================== GAMING & MOTION
const gaming = {
  title: "Gaming & Motion",
  async render(ctx, host) {
    const ctl = await controlsFor(ctx, ["gaming", "comfort"]);
    const m = ctx.state.mon;
    host.append(statBlock({
      title: t("motion", "Motion"), note: m.connection,
      big: `${Math.round(m.refresh_hz)} Hz`,
      segments: [
        { label: t("frameTime", "Frame time"), value: 1000 / m.refresh_hz, display: `${(1000 / m.refresh_hz).toFixed(2)} ms` },
        { label: t("persistence", "Pixel response budget"), value: 1000 / m.refresh_hz / 2, display: `${(500 / m.refresh_hz).toFixed(2)} ms` },
      ],
    }));
    const hint = noDdcHint(ctx);
    if (hint) host.append(hint);
    const avail = ctl.filter((c) => c.available);
    if (avail.length) host.append(section(t("gaming", "Gaming"), avail.map((c) => controlView(ctx, c))));
    else if (m.ddc_supported) host.append(h("div.empty", t("noGamingPack", "No gaming registers are mapped for this brand yet. Scan registers in Studio → Register lab and save a vendor pack.")));
    host.append(section(t("more", "More"), h("div.list",
      row("motion", t("motionLab", "Motion lab"), t("motionLabSub", "Pursuit, ghosting, banding, dead pixels, VRR"), () => ctx.push("motionLab")),
      row("monitor", t("displayMode", "Resolution & refresh"), t("displayModeSub", "With a 10-second safety revert"), () => ctx.push("modes")),
      row("target", t("crosshair", "Crosshair"), t("crosshairSub", "Click-through software crosshair"), () => ctx.push("crosshair")),
      row("input", t("inputAudio", "Input, audio & KVM"), t("inputAudioSub", "Switch sources, mute, dim the laptop"), () => ctx.push("inputAudio")),
      row("power", t("osdPower", "OSD & power"), t("osdPowerSub", "Button lock, OSD language, standby"), () => ctx.push("osdPower")),
    )));
  },
};

const motionLab = {
  title: "Motion lab",
  render(ctx, host) {
    host.append(h("p.lead", t("labLead", "Full-screen tests run on the display this window is on. Press Esc to exit.")));
    const tests = [
      ["pursuit", "motion", t("labPursuit", "Pursuit camera"), t("labPursuitSub", "Track the moving object to judge blur and overdrive")],
      ["ghosting", "layers", t("labGhost", "Ghosting & overshoot"), t("labGhostSub", "Bright and dark bars across grey backgrounds")],
      ["frametime", "clock", t("labFrame", "Frame pacing"), t("labFrameSub", "Live FPS and frame-time graph")],
      ["vrr", "bolt", t("labVrr", "VRR flicker stress"), t("labVrrSub", "Oscillating load to reveal VRR flicker")],
      ["pixels", "chip", t("labPixels", "Dead pixels & uniformity"), t("labPixelsSub", "Solid fields — click to cycle")],
      ["banding", "palette", t("labBanding", "Gradient banding"), t("labBandingSub", "8-bit ramps and gamma 2.2 checker")],
    ];
    host.append(h("div.list", tests.map(([k, ic, a, b]) => row(ic, a, b, () => { ctx.close(); openLab(k, ctx.state.mon); }))));
  },
};

const modes = {
  title: "Resolution & refresh",
  async render(ctx, host) {
    const m = ctx.state.mon;
    const { modes } = await get(`/api/v1/monitors/${mid(ctx)}/modes`);
    if (!modes.length) {
      host.append(h("div.empty", t("modesNA", "This platform doesn't expose display modes to Orbit (for example a Wayland session).")));
      return;
    }
    const byRes = new Map();
    for (const md of modes) {
      const key = `${md.width}×${md.height}`;
      if (!byRes.has(key)) byRes.set(key, []);
      byRes.get(key).push(md);
    }
    let res = `${m.width}×${m.height}`;
    if (!byRes.has(res)) res = byRes.keys().next().value;
    const resSel = h("select", { "aria-label": t("resolution", "Resolution") }, [...byRes.keys()].map((k) => h("option", { value: k, selected: k === res }, k)));
    const hzWrap = h("div");
    let hz = Math.round(m.refresh_hz), orient = 0;
    const paintHz = () => {
      const rates = [...new Set(byRes.get(resSel.value).map((x) => x.refresh_rate))].sort((a, b) => b - a);
      if (!rates.includes(hz)) hz = rates[0];
      hzWrap.replaceChildren(segmented(rates.map((r) => `${r} Hz`), rates.indexOf(hz), (i) => { hz = rates[i]; }));
    };
    resSel.addEventListener("change", paintHz);
    paintHz();
    host.append(section(t("resolution", "Resolution"), resSel), section(t("refresh", "Refresh rate"), hzWrap),
      section(t("orientation", "Orientation"), segmented(["0°", "90°", "180°", "270°"], 0, (i) => { orient = i; })));
    host.append(h("div.btns",
      h("button.btn", { onclick: async () => {
        const [w, hh] = resSel.value.split("×").map(Number);
        const r = await post(`/api/v1/monitors/${mid(ctx)}/mode`, { width: w, height: hh, refresh_rate: hz, orientation: orient, safety_timeout: 10 });
        toast(r.message, r.ok ? "ok" : "err");
        if (r.safety) (await import("./app.js")).showSafety(r.safety);
        await ctx.loadMonitors(true);
      } }, t("applySafely", "Apply with safety timer")),
      h("button.btn.ghost", { onclick: async () => { const r = await post(`/api/v1/monitors/${mid(ctx)}/native-max`); toast(r.message, r.ok ? "ok" : "err"); await ctx.loadMonitors(true); ctx.rerender(); } }, t("nativeMax", "Native + max refresh"))));
  },
};

const crosshair = {
  title: "Crosshair",
  async render(ctx, host) {
    let c = await get("/api/v1/crosshair");
    const prev = h("div.cross-preview");
    const draw = () => {
      const s = c.size * 2 + 20;
      const cv = h("canvas", { width: s * 2, height: s * 2, style: { width: `${s}px`, height: `${s}px` } });
      drawCrosshair(cv.getContext("2d"), c, s, s);
      prev.replaceChildren(cv);
    };
    const save = debounce(async () => { c = await post("/api/v1/crosshair", c, { quiet: true }); }, 150);
    const upd = (k) => (v) => { c[k] = v; draw(); save(); };
    host.append(h("p.lead", t("crossLead", "A click-through crosshair drawn by Orbit's desktop overlay — works on every monitor, independent of hardware aim points.")));
    host.append(h("div.ctl", h("div.ctl-top", h("label", t("showCrosshair", "Show crosshair")), sw(c.enabled, upd("enabled"), t("showCrosshair", "Show crosshair")))), prev);
    const styles = ["cross", "dot", "circle", "t", "x"];
    host.append(section(t("style", "Style"), segmented(styles.map((s) => t("cs_" + s, s)), styles.indexOf(c.style), (i) => upd("style")(styles[i]))));
    const color = h("input", { type: "color", value: c.color, "aria-label": t("colorPick", "Color"), style: { width: "64px", height: "36px", padding: 0, border: 0, background: "none" } });
    color.addEventListener("input", () => upd("color")(color.value));
    host.append(h("div.ctl", h("div.ctl-top", h("label", t("colorPick", "Color")), color)));
    host.append(slider({ label: t("size", "Size"), value: c.size, min: 6, max: 128, onInput: upd("size") }),
      slider({ label: t("thickness", "Thickness"), value: c.thickness, min: 1, max: 16, onInput: upd("thickness") }),
      slider({ label: t("gap", "Gap"), value: c.gap, min: 0, max: 40, onInput: upd("gap") }),
      slider({ label: t("opacity", "Opacity"), value: Math.round(c.opacity * 100), min: 10, max: 100, unit: "%", onInput: (v) => upd("opacity")(v / 100) }));
    draw();
  },
};

export function drawCrosshair(g, c, cx, cy) {
  g.save();
  g.scale(2, 2);
  g.globalAlpha = c.opacity;
  g.strokeStyle = g.fillStyle = c.color;
  g.lineWidth = c.thickness;
  g.lineCap = "round";
  g.shadowColor = "rgba(0,0,0,.6)";
  g.shadowBlur = 2;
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
  g.restore();
}

const inputAudio = {
  title: "Input, audio & KVM",
  async render(ctx, host) {
    const ctl = await controlsFor(ctx, ["input", "audio"]);
    const hint = noDdcHint(ctx);
    if (hint) host.append(hint);
    for (const c of ctl.filter((x) => x.available)) host.append(controlView(ctx, c));
    let src = "hdmi1", mute = false, dim = 20;
    const sources = [["dp1", "DisplayPort 1"], ["dp2", "DisplayPort 2"], ["hdmi1", "HDMI 1"], ["hdmi2", "HDMI 2"], ["usbc", "USB-C"], ["vga", "VGA"]];
    const sel = h("select", { "aria-label": t("kvmTarget", "Switch to") }, sources.map(([k, v]) => h("option", { value: k, selected: k === src }, v)));
    sel.addEventListener("change", () => (src = sel.value));
    host.append(section(t("kvm", "KVM switch"),
      h("p.lead", t("kvmLead", "Switch the monitor to another computer in one step, optionally muting it and dimming this laptop's screen.")),
      sel,
      h("div.ctl", h("div.ctl-top", h("label", t("muteToo", "Mute monitor speakers")), sw(mute, (v) => (mute = v), t("muteToo", "Mute")))),
      slider({ label: t("dimLaptop", "Dim built-in screen to"), value: dim, unit: "%", onInput: (v) => (dim = v) }),
      h("div.btns", h("button.btn", { onclick: async () => {
        const r = await post(`/api/v1/monitors/${mid(ctx)}/kvm`, { input_source: src, mute_audio: mute, dim_internal_pct: dim });
        toast(`${r.input_label}: ${r.ddc_message}`, r.ok ? "ok" : "err");
      } }, t("switchNow", "Switch now")))));
  },
};

const osdPower = {
  title: "OSD & power",
  async render(ctx, host) {
    const ctl = await controlsFor(ctx, ["osd", "power"]);
    const hint = noDdcHint(ctx);
    if (hint) host.append(hint);
    for (const c of ctl.filter((x) => x.available && x.key !== "power")) host.append(controlView(ctx, c));
    host.append(section(t("power", "Power"), h("div.btns",
      h("button.btn.ghost", { onclick: async () => { if (confirmBox(t("screenOffQ", "Turn this monitor's panel off? Move the mouse or press a key to wake it."))) await post(`/api/v1/monitors/${mid(ctx)}/controls/power`, { value: 4, confirm: true }); } }, t("screenOff", "Turn panel off")),
      h("button.btn.ghost", { onclick: async () => { const r = await post(`/api/v1/monitors/${mid(ctx)}/save`); toast(r.message, r.ok ? "ok" : "err"); } }, t("saveNvram", "Save to monitor memory")))));
    host.append(section(t("resets", "Resets"), h("div.btns",
      ["picture", "gaming", "display"].map((s) => h("button.btn.ghost", { onclick: async () => { const r = await post(`/api/v1/monitors/${mid(ctx)}/reset`, { scope: s }); toast(r.actions.join(", ") || t("nothing", "Nothing to reset"), "ok"); } }, t("reset_" + s, `Reset ${s}`))),
      h("button.btn.danger", { onclick: async () => { if (confirmBox(t("factoryQ", "Factory-reset this monitor? Every OSD setting returns to defaults."))) { const r = await post(`/api/v1/monitors/${mid(ctx)}/reset`, { scope: "all", confirm: true }); toast(r.actions.join(", "), "ok"); } } }, t("factory", "Factory reset")))));
  },
};

function confirmBox(msg) {
  // Native confirm keeps this dependency-free; used only for destructive actions.
  return window.confirm(msg);
}

// ================================================================== PROFILES & AUTOMATION
const profiles = {
  title: "Profiles & Automation",
  wide: true,
  async render(ctx, host) {
    const { profiles } = await get("/api/v1/profiles");
    host.append(h("p.lead", t("profilesLead", "Profiles speak in brand-neutral terms (overdrive, low blue light…), so one look works on Acer, Dell, LG, Samsung and anything else. Unsupported parts fall back to software.")));
    const applyTo = h("select", { "aria-label": t("applyTo", "Apply to"), style: { maxWidth: "260px" } },
      h("option", { value: ctx.state.mon?.monitor_id }, `${t("thisDisplay", "This display")} · ${ctx.state.mon?.friendly_name || ""}`),
      h("option", { value: "all" }, t("allDisplays", "All displays")));
    host.append(h("div.btns", { style: { margin: "0 0 14px" } }, applyTo,
      h("button.btn", { onclick: () => ctx.push("saveProfile") }, t("saveCurrent", "Save current look")),
      h("button.btn.ghost", { onclick: () => ctx.push("importProfile") }, t("import", "Import"))));
    host.append(h("div.tiles", profiles.map((p) => h("div.tile", { style: { "--c": p.accent } },
      h("div", h("b", p.name), h("small", p.description)),
      h("div.tile-foot",
        h("button.chip", { onclick: async () => {
          const r = await post(`/api/v1/profiles/${enc(p.name)}/apply`, { monitor_id: applyTo.value });
          const list = r.monitors || [r];
          const skipped = list.flatMap((x) => x.skipped || []);
          toast(skipped.length ? `${t("appliedWithSkips", "Applied; skipped")} ${skipped.length}` : t("applied", "Applied"), "ok", p.name);
          ctx.refreshAll();
        } }, t("apply", "Apply")),
        h("button.mini-btn", { "aria-label": t("export", "Export"), onclick: async () => {
          const data = await get(`/api/v1/profiles/${enc(p.name)}`);
          const a = h("a", { href: URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })), download: `${p.name}.orbit.json` });
          a.click();
        } }, svg("download")),
        p.builtin ? null : h("button.mini-btn", { "aria-label": t("delete", "Delete"), onclick: async () => { if (confirmBox(`${t("deleteQ", "Delete")} “${p.name}”?`)) { await del(`/api/v1/profiles/${enc(p.name)}`); ctx.rerender(); } } }, svg("trash")))))));
    host.append(section(t("automation", "Automation"), h("div.list",
      row("clock", t("schedule", "Day & night schedule"), t("scheduleSub", "Brightness and blue light by time of day"), () => ctx.push("schedule")),
      row("layers", t("appRules", "Per-app profiles"), t("appRulesSub", "Switch looks when a game or app is in front"), () => ctx.push("appRules")),
      row("bolt", t("hotkeys", "Hotkeys & recovery"), t("hotkeysSub", "Global shortcuts, re-apply after sleep"), () => ctx.push("hotkeys")),
      row("link", t("integrations", "Integrations"), t("integrationsSub", "Home Assistant, Stream Deck, webhooks"), () => ctx.push("integrations")))));
  },
};

const saveProfile = {
  title: "Save current look",
  render(ctx, host) {
    const name = h("input", { type: "text", placeholder: t("profileName", "Profile name"), maxlength: 80, autofocus: true });
    const desc = h("input", { type: "text", placeholder: t("description", "Description (optional)") });
    const color = h("input", { type: "color", value: "#ff7a1a", style: { width: "64px", height: "36px", border: 0, padding: 0 } });
    host.append(h("p.lead", t("saveLead", "Orbit captures this display's controls, software color, mode, GPU color and crosshair.")),
      h("div.list", name, desc, h("div.ctl-top", h("label", t("tileColor", "Tile color")), color)),
      h("div.btns", h("button.btn", { onclick: async () => {
        if (!name.value.trim()) return toast(t("nameNeeded", "Give the profile a name"), "err");
        await post("/api/v1/profiles", { name: name.value.trim(), description: desc.value, accent: color.value, capture: true, monitor_id: ctx.state.mon?.monitor_id });
        toast(t("saved", "Saved"), "ok", name.value.trim());
        ctx.pop();
      } }, t("save", "Save"))));
  },
};

const importProfile = {
  title: "Import profile",
  render(ctx, host) {
    const file = h("input", { type: "file", accept: ".json,application/json" });
    const text = h("textarea", { placeholder: '{"name": "My look", "settings": {"overdrive": 1}}' });
    file.addEventListener("change", async () => { text.value = await file.files[0].text(); });
    host.append(h("p.lead", t("importLead", "Import an Orbit profile or an Acer Display Studio export.")), file, h("div", { style: { height: "10px" } }), text,
      h("div.btns", h("button.btn", { onclick: async () => {
        let data;
        try { data = JSON.parse(text.value); } catch { return toast(t("badJson", "That isn't valid JSON"), "err"); }
        const p = await post("/api/v1/profiles/import", { profile: data });
        toast(t("imported", "Imported"), "ok", p.name);
        ctx.pop();
      } }, t("import", "Import"))));
  },
};

async function automationConfig() {
  return get("/api/v1/automation");
}
async function patchAutomation(patch) {
  return post("/api/v1/automation", patch);
}

function engineSwitch(st, ctx) {
  return h("div.ctl", h("div.ctl-top", h("label", t("engine", "Automation engine")),
    sw(st.running, async (v) => { await post(`/api/v1/automation/${v ? "start" : "stop"}`); toast(v ? t("engineOn", "Automation running") : t("engineOff", "Automation stopped"), "ok"); ctx.rerender(); }, t("engine", "Automation engine"))),
    h("div.note", st.running ? t("engineRunning", "Running in the background while Orbit is open (or in the tray).") : t("engineStopped", "Rules below only run while the engine is on.")));
}

const schedule = {
  title: "Day & night schedule",
  async render(ctx, host) {
    const st = await automationConfig();
    const sc = st.config.schedule;
    host.append(engineSwitch(st, ctx));
    host.append(h("div.ctl", h("div.ctl-top", h("label", t("scheduleOn", "Use schedule")), sw(sc.enabled, (v) => patchAutomation({ schedule: { enabled: v } }), t("scheduleOn", "Use schedule")))));
    const timeInput = (key) => {
      const i = h("input", { type: "text", value: sc[key], pattern: "\\d{1,2}:\\d{2}", style: { maxWidth: "110px" }, "aria-label": key });
      i.addEventListener("change", () => patchAutomation({ schedule: { [key]: i.value } }));
      return i;
    };
    for (const phase of ["day", "evening", "night"]) {
      const p = sc[phase];
      host.append(section(t("ph_" + phase, phase),
        h("div.ctl-top", h("label", t("starts", "Starts")), timeInput(phase === "day" ? "day_start" : phase === "evening" ? "evening_start" : "night_start")),
        slider({ label: t("ctl_brightness", "Brightness"), value: p.brightness, unit: "%", onCommit: (v) => patchAutomation({ schedule: { [phase]: { brightness: v } } }) }),
        h("div.ctl", h("div.ctl-top", h("label", t("ctl_low_blue_light", "Low blue light"))), segmented(["0", "1", "2", "3", "4"], p.low_blue_light, (i) => patchAutomation({ schedule: { [phase]: { low_blue_light: i } } }))),
        slider({ label: t("temperature", "Temperature"), value: p.color_temp_k, min: 2700, max: 6500, step: 100, unit: "K", onCommit: (v) => patchAutomation({ schedule: { [phase]: { color_temp_k: v } } }) })));
    }
    host.append(h("div.btns", h("button.btn.ghost", { onclick: async () => { const r = await post("/api/v1/automation/schedule/evaluate", { force: true }); toast(`${t("ph_" + r.phase, r.phase)} · ${r.brightness}%`, "ok"); } }, t("applyNow", "Apply current phase now"))));
  },
};

const appRules = {
  title: "Per-app profiles",
  async render(ctx, host) {
    const st = await automationConfig();
    const cfg = st.config.app_rules;
    const { profiles } = await get("/api/v1/profiles");
    host.append(engineSwitch(st, ctx));
    host.append(h("div.ctl", h("div.ctl-top", h("label", t("appRulesOn", "Switch profiles per app")), sw(cfg.enabled, (v) => patchAutomation({ app_rules: { enabled: v } }), t("appRulesOn", "Per-app")))));
    const rules = cfg.rules.map((r) => ({ ...r }));
    const list = h("div");
    const profSel = (val, on) => {
      const s = h("select", {}, profiles.map((p) => h("option", { value: p.name, selected: p.name === val }, p.name)));
      s.addEventListener("change", () => on(s.value));
      return s;
    };
    const save = debounce(() => patchAutomation({ app_rules: { rules } }), 300);
    const paint = () => {
      list.replaceChildren(...rules.map((r, i) => {
        const app = h("input", { type: "text", value: r.app || r.exe || "", placeholder: "game.exe / vlc / Photoshop" });
        app.addEventListener("input", () => { r.app = app.value; save(); });
        return h("div.ctl", h("div.grid2", app, profSel(r.profile, (v) => { r.profile = v; save(); })),
          h("div.ctl-top", sw(r.enabled !== false, (v) => { r.enabled = v; save(); }, t("enabled", "Enabled")),
            h("button.btn.ghost", { onclick: () => { rules.splice(i, 1); save(); paint(); } }, t("remove", "Remove"))));
      }));
    };
    paint();
    const def = profSel(cfg.default_profile, (v) => patchAutomation({ app_rules: { default_profile: v } }));
    host.append(section(t("rules", "Rules"), list, h("div.btns", h("button.btn.ghost", { onclick: () => { rules.push({ app: "", profile: profiles[0]?.name, enabled: true }); paint(); } }, t("addRule", "Add rule")))),
      section(t("fallbackProfile", "When no rule matches"), def),
      h("div.note", { style: { marginTop: "12px", color: "#6b6468", fontSize: "13px" } }, `${t("frontApp", "App in front right now")}: ${(await post("/api/v1/automation/app-rules/evaluate", {}, { quiet: true }).catch(() => ({}))).app || "—"}`));
  },
};

const hotkeys = {
  title: "Hotkeys & recovery",
  async render(ctx, host) {
    const st = await automationConfig();
    const hk = st.config.hotkeys;
    host.append(engineSwitch(st, ctx));
    if (!st.hotkeys_supported) host.append(h("div.empty", t("hotkeysNA", "Global hotkeys are built in on Windows. On macOS and Linux, bind the CLI (for example: orbit-display --brightness +10) in your system keyboard settings.")));
    host.append(h("div.ctl", h("div.ctl-top", h("label", t("hotkeysOn", "Global hotkeys")), sw(hk.enabled, (v) => patchAutomation({ hotkeys: { enabled: v } }), t("hotkeysOn", "Global hotkeys"), !st.hotkeys_supported))));
    const binds = hk.bindings.map((b) => ({ ...b }));
    const save = debounce(() => patchAutomation({ hotkeys: { bindings: binds } }), 400);
    host.append(section(t("bindings", "Bindings"), binds.map((b) => {
      const combo = h("input", { type: "text", value: b.combo, "aria-label": t("combo", "Shortcut") });
      combo.addEventListener("keydown", (e) => {
        if (["Tab", "Escape"].includes(e.key)) return;
        e.preventDefault();
        const parts = [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Win"].filter(Boolean);
        const k = e.key.length === 1 ? e.key.toUpperCase() : { ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right" }[e.key] || e.key;
        if (!["Control", "Alt", "Shift", "Meta"].includes(e.key)) { combo.value = [...parts, k].join("+"); b.combo = combo.value; save(); }
      });
      const desc = `${t("act_" + b.action, b.action)}${b.params?.profile ? " · " + b.params.profile : b.params?.delta ? ` · ${b.params.delta > 0 ? "+" : ""}${b.params.delta}` : ""}`;
      return h("div.ctl", h("div.grid2", h("div", h("b", desc)), combo));
    })));
    const wr = st.config.wake_recovery;
    host.append(section(t("wakeRecovery", "After sleep or a cable replug"),
      h("div.ctl", h("div.ctl-top", h("label", t("reapply", "Re-apply the last profile")), sw(wr.reapply_last_profile, (v) => patchAutomation({ wake_recovery: { reapply_last_profile: v } }), t("reapply", "Re-apply")))),
      h("div.ctl", h("div.ctl-top", h("label", t("restoreMax", "Restore native max refresh")), sw(wr.restore_max_refresh, (v) => patchAutomation({ wake_recovery: { restore_max_refresh: v } }), t("restoreMax", "Restore")))),
      h("div.btns", h("button.btn.ghost", { onclick: async () => { await post("/api/v1/automation/recover", { delay_sec: 0 }); toast(t("recovered", "Displays recovered"), "ok"); } }, t("recoverNow", "Run recovery now")))));
  },
};

const integrations = {
  title: "Integrations",
  async render(ctx, host) {
    const st = await automationConfig();
    const ha = await get("/api/v1/integrations/home-assistant");
    const sd = await get("/api/v1/integrations/stream-deck");
    host.append(section("Home Assistant", h("textarea", { readonly: true, value: ha.yaml }), h("div.btns", h("button.btn.ghost", { onclick: () => { navigator.clipboard.writeText(ha.yaml); toast(t("copied", "Copied"), "ok"); } }, t("copy", "Copy")))));
    host.append(section(t("macroPads", "Stream Deck & macro pads"), h("div.list", sd.presets.map((p) => h("div.row", { style: { gridTemplateColumns: "1fr auto" } },
      h("span", h("b", p.label), h("small", `${p.method} ${p.url}`), h("small", { style: { display: "block", fontFamily: "var(--mono)" } }, p.cli)),
      h("button.btn.ghost", { onclick: () => { navigator.clipboard.writeText(p.cli); toast(t("copied", "Copied"), "ok"); } }, t("copy", "Copy")))))));
    const wh = st.config.webhooks;
    const urls = h("textarea", { value: (wh.urls || []).join("\n"), placeholder: "https://example.com/hook", style: { minHeight: "80px" } });
    host.append(section(t("webhooks", "Webhooks"),
      h("div.ctl", h("div.ctl-top", h("label", t("sendWebhooks", "Send events")), sw(wh.enabled, (v) => patchAutomation({ webhooks: { enabled: v } }), t("sendWebhooks", "Send events")))),
      urls, h("div.btns", h("button.btn.ghost", { onclick: async () => { await patchAutomation({ webhooks: { urls: urls.value.split(/\s+/).filter(Boolean) } }); toast(t("saved", "Saved"), "ok"); } }, t("save", "Save")))));
  },
};

// ================================================================== STUDIO (help menu)
const studio = {
  title: "Studio",
  async render(ctx, host) {
    const a = ctx.state.about || (await get("/api/v1/about"));
    host.append(statBlock({
      title: "Orbit Display Studio", note: `v${a.version} · ${a.publisher} · ${a.platform.platform}`,
      big: `${ctx.state.monitors.length} ${t("displays", "displays")}`,
      segments: [
        { label: "DDC/CI", value: ctx.state.monitors.filter((m) => m.ddc_supported).length, color: "#ff6a1a" },
        { label: t("builtIn", "Built-in"), value: ctx.state.monitors.filter((m) => m.is_internal).length, color: "#ffa23a" },
        { label: t("softwareOnly", "Software only"), value: ctx.state.monitors.filter((m) => !m.is_internal && !m.ddc_supported).length, color: "#a945e8" },
      ],
      footnote: a.demo ? t("demoNote", "Demo mode — monitors are simulated.") : (a.platform.notes || [])[0],
    }));
    host.append(section(t("tools", "Tools"), h("div.list",
      row("scan", t("vcpLab", "Register lab"), t("vcpLabSub", "Scan, read and write raw VCP registers"), () => ctx.push("vcpLab")),
      row("box", t("vendors", "Vendor packs"), `${a.vendor_packs} ${t("packs", "packs")} · ${t("vendorsSub", "teach Orbit any brand")}`, () => ctx.push("vendors")),
      row("gpu", "GPU", t("gpuSub", "Adapters, telemetry and pipeline"), () => ctx.push("gpu")),
      row("code", t("apiServer", "REST API"), t("apiServerSub", "Local API, docs and request log"), () => ctx.push("server")),
      row("list", t("logs", "Diagnostics"), t("logsSub", "Error log and export bundle"), () => ctx.push("logs")),
      row("gear", t("settings", "Settings"), t("settingsSub", "Performance, GPU, animations, language"), () => ctx.push("settings")),
      row("info", t("about", "About & shortcuts"), t("aboutSub", "Version, platform, keyboard"), () => ctx.push("about")))));
  },
};

const vcpLab = {
  title: "Register lab",
  wide: true,
  async render(ctx, host) {
    const m = ctx.state.mon;
    if (!m?.ddc_supported) { host.append(noDdcHint(ctx) || h("div.empty", "DDC/CI unavailable")); return; }
    const out = h("div");
    const start = h("input", { type: "text", value: "0x00", style: { maxWidth: "90px" }, "aria-label": t("from", "From") });
    const end = h("input", { type: "text", value: "0xFF", style: { maxWidth: "90px" }, "aria-label": t("to", "To") });
    const scanBtn = h("button.btn", { onclick: () => scan() }, t("scan", "Scan"));
    host.append(h("p.lead", t("vcpLead", "Every register the monitor answers. Vendor registers are marked; writes are checked against the vendor pack's firmware rules first.")),
      h("div.btns", { style: { alignItems: "center" } }, start, end, scanBtn,
        h("button.btn.ghost", { onclick: async () => { const r = await post(`/api/v1/monitors/${mid(ctx)}/save`); toast(r.message, r.ok ? "ok" : "err"); } }, t("saveNvram", "Save to monitor memory"))), out);
    const scan = async () => {
      scanBtn.disabled = true;
      out.replaceChildren(h("div.empty", t("scanning", "Scanning… this takes a few seconds on real hardware.")));
      try {
        const r = await get(`/api/v1/monitors/${mid(ctx)}/vcp?start=${enc(start.value)}&end=${enc(end.value)}`);
        const cats = {};
        for (const x of r.readings) cats[x.category] = (cats[x.category] || 0) + 1;
        const seg = Object.entries(cats).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ label: k, value: v }));
        const table = h("table.vcp", h("thead", h("tr", ["Code", t("name", "Name"), t("value", "Value"), "Max", ""].map((x) => h("th", x)))),
          h("tbody", r.readings.map((x) => {
            const inp = h("input", { type: "text", value: x.current, disabled: x.access === "ro", "aria-label": `0x${x.code_hex}` });
            const write = async () => {
              const conf = await get(`/api/v1/monitors/${mid(ctx)}/vcp/${x.code_hex}/conflicts?value=${enc(inp.value)}`);
              for (const w of conf.warnings) toast(w.message, w.level === "info" ? "" : "err", x.code_hex);
              if (conf.destructive && !confirmBox(`${x.name}: ${t("destructiveQ", "this is destructive. Continue?")}`)) return;
              const res = await post(`/api/v1/monitors/${mid(ctx)}/vcp/${x.code_hex}`, { value: Number(inp.value), confirm_destructive: conf.destructive, verify: true });
              toast(res.message, res.ok ? "ok" : "err");
            };
            return h("tr", h("td", h("span.code", x.code_hex)), h("td", x.name, x.caution ? h("span.badge.warn", { style: { marginLeft: "6px" } }, x.vendor) : null, x.label ? h("small", { style: { display: "block", color: "#6b6468" } }, x.label) : null),
              h("td", inp), h("td", x.maximum), h("td", x.access === "ro" ? h("span.badge", "read-only") : h("button.btn.ghost", { onclick: write }, t("write", "Write"))));
          })));
        out.replaceChildren(statBlock({ title: t("registers", "Registers"), note: `${r.probed} ${t("probed", "probed")} · ${Math.round(r.duration_ms)} ms`, big: `${r.supported_count} ${t("supported", "supported")}`, segments: seg, footnote: `${r.vendor_count} ${t("vendorRegs", "manufacturer registers (0xE0–0xFF)")}` }),
          h("div", { style: { height: "14px" } }), h("div.scroll", table),
          h("div.btns", h("button.btn.ghost", { onclick: () => ctx.push("vendorEditor", { readings: r.readings }) }, t("makePack", "Turn this scan into a vendor pack"))));
      } finally { scanBtn.disabled = false; }
    };
    scan();
  },
};

const vendors = {
  title: "Vendor packs",
  async render(ctx, host) {
    const { vendors, errors } = await get("/api/v1/vendors");
    host.append(h("p.lead", t("vendorsLead", "Vendor packs map brand-neutral controls onto each manufacturer's registers and firmware rules. Add your own as JSON — no code needed.")));
    if (errors.length) host.append(h("div.ctl", errors.map((e) => h("div.warn", e))));
    host.append(h("div.list", vendors.map((v) => row(v.source === "user" ? "upload" : "box", v.name,
      `${v.pnp_codes.join(", ") || "—"} · ${v.control_count} ${t("controls", "controls")} · ${v.register_count} ${t("registers", "registers")}${v.source !== "builtin" ? " · " + t("src_" + v.source, v.source) : ""}`,
      () => ctx.push("vendorDetail", { id: v.vendor_id })))));
    host.append(h("div.btns", h("button.btn", { onclick: () => ctx.push("vendorEditor", {}) }, t("newPack", "New vendor pack"))));
  },
};

const vendorDetail = {
  title: (p) => p.id,
  async render(ctx, host) {
    const v = await get(`/api/v1/vendors/${enc(ctx.params.id)}`);
    host.append(kv([[t("name", "Name"), v.name], ["PNP", v.pnp_codes.join(", ")], [t("source", "Source"), v.source], [t("verified", "Verified on"), v.verified_models.join(", ")], [t("input", "Input register"), v.input_code]]));
    if (v.notes) host.append(h("p.lead", { style: { marginTop: "12px" } }, v.notes));
    host.append(section(t("controls", "Controls"), h("table.vcp", h("tbody", v.controls.map((c) => h("tr", h("td", c.label), h("td", h("span.code", c.code_hex)), h("td", (c.labels || []).join(" · ") || (c.scale ? `${c.scale[0]}–${c.scale[1]}` : "")) ))))));
    if (v.rules.length) host.append(section(t("rulesFw", "Firmware rules"), v.rules.map((r) => h("div.ctl", h("div.ctl-top", h("label", r.code_hex), h("span.badge." + (r.level === "info" ? "ok" : "warn"), r.level)), h("div.note", r.message)))));
    if (v.source === "user") host.append(h("div.btns", h("button.btn.danger", { onclick: async () => { if (confirmBox(t("deleteQ", "Delete") + "?")) { await del(`/api/v1/vendors/${enc(v.vendor_id)}`); ctx.pop(); } } }, t("delete", "Delete"))));
  },
};

const vendorEditor = {
  title: "Vendor pack",
  render(ctx, host) {
    const m = ctx.state.mon;
    const regs = (ctx.params.readings || []).filter((x) => x.code >= 0xe0).map((x) => ({ code: x.code_hex, name: x.name, max: x.maximum }));
    const tpl = {
      vendor_id: (m?.vendor_id && m.vendor_id !== "generic" ? m.vendor_id + "-custom" : (m?.manufacturer_code || "brand").toLowerCase() + "-custom"),
      name: `${m?.vendor_name || "My brand"} (custom)`,
      pnp_codes: [m?.manufacturer_code || "XXX"],
      notes: `Created from a register scan of ${m?.friendly_name || "a monitor"}.`,
      registers: regs,
      controls: [{ key: "overdrive", code: "0xE7", levels: [0, 1, 2], labels: ["Off", "Normal", "Fast"] }],
    };
    const ta = h("textarea", { style: { minHeight: "320px" } });
    ta.value = JSON.stringify(tpl, null, 2);
    host.append(h("p.lead", t("editorLead", "Edit the JSON, then save. Control keys: overdrive, adaptive_sync, low_blue_light, black_equalizer, dynamic_contrast, low_latency, crosshair_hw, picture_mode, input… See docs/VENDOR_PACKS.md.")), ta,
      h("div.btns", h("button.btn", { onclick: async () => {
        let data;
        try { data = JSON.parse(ta.value); } catch { return toast(t("badJson", "That isn't valid JSON"), "err"); }
        const v = await post("/api/v1/vendors", data);
        toast(t("saved", "Saved"), "ok", v.name);
        await ctx.loadMonitors(true);
        ctx.pop();
      } }, t("save", "Save"))));
  },
};

const gpu = {
  title: "GPU",
  async render(ctx, host) {
    const [{ adapters }, pipe] = await Promise.all([get("/api/v1/gpu/adapters"), get("/api/v1/gpu/pipeline")]);
    const hw = adapters.filter((a) => !a.is_software);
    if (hw.length) {
      host.append(statBlock({ title: t("vram", "Video memory"), note: pipe.primary_gpu || "",
        big: `${(hw.reduce((a, x) => a + (x.dedicated_vram_mb || 0), 0) / 1024).toFixed(1)} GB`,
        segments: hw.map((a) => ({ label: a.name, value: a.dedicated_vram_mb || 1, display: `${((a.dedicated_vram_mb || 0) / 1024).toFixed(1)} GB` })) }));
    }
    const spark = h("canvas.spark", { width: 600, height: 90 });
    const temp = h("div.stat-big", "—");
    host.append(section(t("telemetry", "Live telemetry"), temp, spark));
    host.append(section(t("pipeline", "Pipeline"), kv(Object.entries(pipe).map(([k, v]) => [k.replace(/_/g, " "), typeof v === "boolean" ? (v ? "✓" : "—") : v]))));
    const hist = [];
    const tick = async () => {
      if (!spark.isConnected) return;
      const tel = await get("/api/v1/gpu/telemetry", { quiet: true }).catch(() => ({}));
      if (tel.available) {
        temp.textContent = `${tel.temperature_c ?? "—"} °C · ${tel.utilization_pct ?? "—"} %`;
        hist.push(tel.utilization_pct ?? 0);
        if (hist.length > 60) hist.shift();
        const g = spark.getContext("2d");
        g.clearRect(0, 0, 600, 90);
        g.strokeStyle = "#ff7a1a"; g.lineWidth = 2.5; g.beginPath();
        hist.forEach((v, i) => { const x = (i / 59) * 600, y = 86 - (v / 100) * 80; i ? g.lineTo(x, y) : g.moveTo(x, y); });
        g.stroke();
      } else temp.textContent = t("noTelemetry", "Telemetry unavailable on this system");
      setTimeout(tick, 1500);
    };
    tick();
  },
};

const server = {
  title: "REST API",
  async render(ctx, host) {
    const st = await get("/api/v1/server");
    host.append(statBlock({ title: t("server", "Server"), note: st.auth_enabled ? t("keyOn", "API key required") : t("keyOff", "No API key"), big: st.base_url,
      boxed: { label: t("requests", "Requests served"), big: String(st.requests) } }));
    host.append(h("div.btns", h("a.btn", { href: "/docs", target: "_blank", rel: "noopener" }, t("openDocs", "Open API docs")), h("a.btn.ghost", { href: "/openapi.json", target: "_blank", rel: "noopener" }, "openapi.json")));
    const { requests } = await get("/api/v1/logs/api?limit=40");
    host.append(section(t("recent", "Recent requests"), h("div.scroll", h("table.vcp", h("tbody", requests.slice().reverse().map((r) => h("tr", h("td", h("span.code", r.method)), h("td", r.path), h("td", String(r.status)), h("td", `${r.ms} ms`))))))));
    host.append(h("p.lead", { style: { marginTop: "14px" } }, t("serverNote", "Run headless with: orbit-display --api-only --port 8421 --api-key YOUR_SECRET")));
  },
};

const logs = {
  title: "Diagnostics",
  async render(ctx, host) {
    const [{ errors, log_file }, perf] = await Promise.all([get("/api/v1/logs/errors?limit=200"), get("/api/v1/perf")]);
    host.append(statBlock({ title: t("hwWrites", "Hardware writes"), note: `${perf.writer.avg_write_ms} ms ${t("avg", "avg")}`, big: String(perf.ddc.writes),
      segments: [
        { label: t("reads", "Reads"), value: perf.ddc.reads }, { label: t("cacheHits", "Cache hits"), value: perf.ddc.cache_hits },
        { label: t("coalesced", "Coalesced"), value: perf.writer.coalesced }, { label: t("retries", "Retries"), value: perf.ddc.retries },
        { label: t("failures", "Failures"), value: perf.ddc.failures, color: "#ef4444" }] }));
    host.append(h("div.btns", h("button.btn", { onclick: async () => { const r = await post("/api/v1/logs/errors/export", {}); toast(r.path, "ok", t("exported", "Exported")); } }, t("exportBundle", "Export diagnostics bundle"))));
    host.append(h("p.lead", { style: { marginTop: "10px" } }, log_file));
    host.append(section(t("errors", "Errors"), errors.length ? h("div.scroll", h("table.vcp", h("tbody", errors.slice().reverse().map((e) => h("tr", h("td", new Date(e.timestamp).toLocaleTimeString()), h("td", h("span.code", e.source)), h("td", e.message, e.detail ? h("small", { style: { display: "block", color: "#6b6468" } }, e.detail) : null))))))
      : h("div.empty", t("noErrors", "No errors recorded."))));
  },
};

// ------------------------------------------------------------------ settings (basic + advanced)
async function loadSettings() {
  return get("/api/v1/settings");
}

let saveChain = Promise.resolve();
function saveSettings(patch) {
  // Queue saves so fast taps can't overlap or finish out of order.
  const run = saveChain.then(async () => {
    const st = await post("/api/v1/settings", patch);
    localStorage.setItem("orbit.settings", JSON.stringify(st));
    (await import("./perf.js")).updatePerf(st);
    return st;
  });
  saveChain = run.catch(() => {});
  return run;
}

/** One friendly settings row: icon · title + description · control on the right. */
function settingRow(icon, title, desc, control, extra) {
  return h("div.setting", h("span.ic", svg(icon)), h("div.setting-text", h("b", title), desc ? h("small", desc) : null, extra || null), control || null);
}

function restartBanner(st, ctx) {
  const box = h("div.restart-banner");
  const paint = (s) => {
    box.replaceChildren();
    if (!s.restart_required) return;
    if (s.runtime?.restart_supported) {
      box.append(h("span", t("restartToApply", "Restart Orbit to apply this change.")),
        h("button.btn", { onclick: async () => { await post("/api/v1/app/restart"); toast(t("restarting", "Restarting Orbit…"), "ok"); } }, t("restartNow", "Restart now")));
    } else {
      box.append(h("span", t("reopenToApply", "Close and reopen Orbit to apply this change.")));
    }
  };
  paint(st);
  return { box, paint };
}

const settings = {
  title: "Settings",
  async render(ctx, host) {
    const { perf } = await import("./perf.js");
    let st = await loadSettings();
    const rt = st.runtime || {};
    const native = !!rt.restart_supported;
    host.append(h("p.lead", t("settingsLead", "Make Orbit look and run the way you like. Everything here is safe to change.")));

    // 3D acceleration
    const banner = restartBanner(st, ctx);
    const gpuSwitch = sw(st.hardware_acceleration, async (v) => {
      st = await saveSettings({ hardware_acceleration: v });
      banner.paint(st);
    }, t("accel3d", "3D acceleration"), !native);
    // Reduce animations
    const motionSwitch = sw(perf.motionReduced, async (v) => {
      st = await saveSettings({ animations: v ? "off" : "on" });
      toast(v ? t("animsOff", "Animations reduced") : t("animsOn", "Animations on"), "ok");
    }, t("reduceAnim", "Reduce animations"));

    const group1 = h("div.settings-group",
      settingRow("layers", t("accel3d", "3D acceleration"),
        native ? t("accel3dDesc", "Uses your graphics card for the glowing 3D effects. Turn off on older PCs or if the window flickers.")
          : t("hwBrowser", "In a web browser, hardware acceleration is controlled by the browser's own settings."),
        gpuSwitch),
      banner.box,
      settingRow("motion", t("reduceAnim", "Reduce animations"),
        t("reduceAnimDesc", "Stops moving effects and shows a still background. Easier on the eyes and the battery."), motionSwitch));
    host.append(section(t("appearance", "Display & motion"), group1));

    // Language & accent
    const lang = h("select.compact", { "aria-label": t("language", "Language") }, Object.entries(LANGS).map(([k, v]) => h("option", { value: k, selected: k === currentLang() }, v)));
    lang.addEventListener("change", () => { localStorage.setItem("orbit.lang", lang.value); setLang(lang.value); applyStaticStrings(); ctx.refreshAll(); ctx.rerender(); });
    const current = localStorage.getItem("orbit.accent") || "#ff7a1a";
    const accents = ["#ff7a1a", "#f43f5e", "#a855f7", "#22d3ee", "#22c55e", "#eab308"];
    const swatches = h("div.swatches", accents.map((c) => {
      const b = h("button.swatch", { "aria-label": c, "aria-pressed": String(c === current), style: { background: c } });
      b.addEventListener("click", async () => {
        (await import("./app.js")).applyAccent(c);
        for (const x of swatches.children) x.setAttribute("aria-pressed", String(x === b));
      });
      return b;
    }));
    host.append(section(t("personalize", "Personalize"), h("div.settings-group",
      settingRow("globe", t("language", "Language"), null, lang),
      settingRow("palette", t("accent", "Accent color"), null, swatches))));

    // Admin status
    const adminOk = rt.admin;
    host.append(section(t("security", "Permissions"), h("div.settings-group",
      settingRow(adminOk ? "check" : "info", t("adminTitle", "Administrator access"),
        adminOk ? t("adminOn", "Running as administrator — full hardware control is available.")
          : rt.admin_required ? t("adminOff", "Not running as administrator. Reopen Orbit and click Yes in the Windows prompt.")
            : t("adminNA", "Not needed on this system: hardware access is granted by your OS permissions."),
        h("span.badge." + (adminOk ? "ok" : rt.admin_required ? "warn" : ""), adminOk ? t("yes", "Yes") : t("no", "No"))))));

    // Advanced
    host.append(h("div.list", { style: { marginTop: "18px" } },
      row("gear", t("advanced", "Advanced settings"), t("advancedSub", "Performance mode, frame rate, live stats, diagnostics"), () => ctx.push("advanced"))));
  },
};

const TIER_INFO = {
  auto: ["Auto", "Picks the best mode for this PC and steps down by itself if it starts to stutter."],
  high: ["High", "Full 3D scene at your display's refresh rate, live blur and animated cards."],
  balanced: ["Balanced", "Lighter scene capped at 30 fps, lower-resolution canvas, no animated card blur."],
  low: ["Low", "Light animation at 24 fps with fewer particles and no blur. Lowest CPU, GPU and battery use. For a still background, turn on Reduce animations."],
};

const advanced = {
  title: "Advanced settings",
  async render(ctx, host) {
    const { perf } = await import("./perf.js");
    let st = await loadSettings();
    const rt = st.runtime || {};
    const save = async (patch) => { st = await saveSettings(patch); paintStatus(); };

    const modes = ["auto", "high", "balanced", "low"];
    const modeNote = h("div.note");
    const paintNote = () => { modeNote.textContent = t("tierDesc_" + st.performance, TIER_INFO[st.performance][1]); };
    paintNote();
    host.append(section(t("performance", "Performance mode"),
      segmented(modes.map((m) => t("tier_" + m, TIER_INFO[m][0])), modes.indexOf(st.performance), (i) => save({ performance: modes[i] }).then(paintNote)),
      modeNote));

    const live = h("div.boxed");
    host.append(live);
    const paintStatus = () => {
      const hw = perf.hw || {};
      const s = ctx.scene.stats();
      live.replaceChildren(
        h("div.stat-head", h("b", t("runningNow", "Running now")), h("span.badge." + (perf.tier === "high" ? "ok" : perf.tier === "balanced" ? "warn" : ""), t("tier_" + perf.tier, TIER_INFO[perf.tier][0]))),
        kv([
          [t("animation", "Animation"), s.static ? t("stillImage", "Still image (no animation loop)") : `${Math.round(s.fps) || "…"} fps${s.target !== 60 ? ` · ${t("cap", "cap")} ${s.target}` : ""}`],
          [t("frameCost", "Frame cost"), s.static ? "—" : `${s.cost.toFixed(2)} ms · ${s.particles} ${t("particles", "particles")}`],
          [t("renderer", "Renderer"), `${s.renderer === "webgl" ? "WebGL" : "Canvas 2D"} · ${hw.software ? t("softwareCpu", "software (CPU)") : "GPU"} · ${hw.renderer || "?"}`],
          [t("engine", "Engine"), rt.gpu_flags || "—"],
          [t("thisPc", "This PC"), `${hw.cores || "?"} ${t("cores", "CPU cores")}${hw.memory ? ` · ${hw.memory}+ GB` : ""}${hw.battery ? ` · ${t("battery", "battery")} ${Math.round(hw.battery.level * 100)}%${hw.battery.charging ? " (charging)" : ""}` : ""}`],
          [t("autoPick", "Auto would pick"), `${t("tier_" + (hw.tier || "high"), TIER_INFO[hw.tier || "high"][0])} — ${perf.autoReason || hw.reason || ""}`],
        ]));
    };
    paintStatus();
    const timer = setInterval(() => (live.isConnected ? paintStatus() : clearInterval(timer)), 1000);

    const anim = ["system", "on", "off"];
    host.append(section(t("animations", "Animations"),
      segmented([t("anim_system", "Follow system"), t("anim_on", "On"), t("anim_off", "Off")], anim.indexOf(st.animations), (i) => save({ animations: anim[i] }))));

    const fps = [0, 60, 30];
    host.append(section(t("fpsLimit", "Frame-rate limit"),
      segmented([t("fps_display", "Match display"), "60 fps", "30 fps"], fps.indexOf(Number(st.fps_limit)), (i) => save({ fps_limit: fps[i] })),
      h("div.note", t("fpsNote", "Lower limits save power on laptops and keep fans quiet."))));

    host.append(section(t("tools", "Tools"), h("div.list",
      row("list", t("logs", "Diagnostics"), t("logsSub", "Error log and export bundle"), () => ctx.push("logs")),
      row("code", t("apiServer", "REST API"), t("apiServerSub", "Local API, docs and request log"), () => ctx.push("server")))));

    host.append(h("div.btns", h("button.btn.ghost", { onclick: async () => {
      st = await saveSettings({ performance: "auto", animations: "system", fps_limit: 0, hardware_acceleration: true });
      toast(t("defaultsRestored", "Settings restored to defaults"), "ok");
      ctx.rerender();
    } }, t("resetDefaults", "Reset to defaults"))));
  },
};

const about = {
  title: "About & shortcuts",
  async render(ctx, host) {
    const a = await get("/api/v1/about");
    host.append(statBlock({ title: "Orbit Display Studio", note: a.copyright || "", big: `v${a.version}` }));
    host.append(kv([[t("publisher", "Publisher"), a.publisher], [t("version", "Version"), a.version], [t("platform", "Platform"), a.platform.platform], ["DDC/CI", a.platform.ddc], [t("display", "Display"), a.platform.display], ["GPU", a.platform.gpu], [t("dataFolder", "Data folder"), a.home]]));
    if (a.platform.notes?.length) host.append(section(t("notes", "Notes"), a.platform.notes.map((n) => h("div.ctl", h("div.note", n)))));
    host.append(section(t("keyboard", "Keyboard"), kv([
      ["← → ↑ ↓", t("kbBright", "Adjust brightness when the ring or ruler is focused (Shift = ×10)")],
      ["Home / End", t("kbEnds", "Brightness 0 / 100")], ["Esc", t("kbEsc", "Back / close sheet")],
      [t("mouseWheel", "Mouse wheel"), t("kbWheel", "Over the ring or ruler adjusts brightness")]])));
    if (a.homepage) host.append(h("div.btns", h("a.btn.ghost", { href: a.homepage, target: "_blank", rel: "noopener" }, t("homepage", "Project page & updates"))));
    host.append(h("p.lead", { style: { marginTop: "16px" } }, t("license", "Open source under the MIT license. Not affiliated with any monitor manufacturer; brand names identify compatible hardware only.")));
  },
};

export const PAGES = {
  picture, softColor, comfort, hdr, gpuColor, health,
  gaming, motionLab, modes, crosshair, inputAudio, osdPower,
  profiles, saveProfile, importProfile, schedule, appRules, hotkeys, integrations,
  studio, vcpLab, vendors, vendorDetail, vendorEditor, gpu, server, logs, settings, advanced, about,
};
