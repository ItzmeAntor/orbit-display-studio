// Full-screen motion & panel test lab (pursuit, ghosting, frame pacing, VRR, pixels, banding).
import { h } from "./lib.js";
import { t } from "./i18n.js";

let raf = 0;

export function openLab(kind, mon) {
  const host = document.getElementById("lab");
  const cv = h("canvas");
  const g = cv.getContext("2d");
  const speed = h("select", { "aria-label": t("speed", "Speed") }, [240, 480, 960, 1440, 1920].map((v) => h("option", { value: v, selected: v === 960 }, `${v} px/s`)));
  const fpsOut = h("output", "— fps");
  const pick = h("select", { "aria-label": t("test", "Test") }, [
    ["pursuit", t("labPursuit", "Pursuit camera")], ["ghosting", t("labGhost", "Ghosting & overshoot")], ["frametime", t("labFrame", "Frame pacing")],
    ["vrr", t("labVrr", "VRR flicker stress")], ["pixels", t("labPixels", "Dead pixels & uniformity")], ["banding", t("labBanding", "Gradient banding")],
  ].map(([k, v]) => h("option", { value: k, selected: k === kind }, v)));
  const exit = h("button.btn-dark", { onclick: close }, t("exit", "Exit (Esc)"));
  const hud = h("div.lab-hud", pick, speed, fpsOut, exit);
  host.replaceChildren(cv, hud);
  host.hidden = false;
  host.requestFullscreen?.().catch(() => {});

  let W = 0, H = 0, dpr = 1;
  const size = () => {
    dpr = window.devicePixelRatio || 1;
    W = host.clientWidth; H = host.clientHeight;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
  };
  size();
  window.addEventListener("resize", size);

  let idle;
  const wake = () => { host.classList.remove("idle"); clearTimeout(idle); idle = setTimeout(() => host.classList.add("idle"), 2200); };
  host.addEventListener("pointermove", wake);
  wake();

  let pixelIdx = 0;
  const fields = ["#ff0000", "#00ff00", "#0000ff", "#ffffff", "#000000", "#808080", "#00ffff", "#ff00ff", "#ffff00"];
  cv.addEventListener("click", () => (pixelIdx = (pixelIdx + 1) % fields.length));

  const frames = [];
  let last = performance.now(), x = 0, vrrPhase = 0;

  function draw(now) {
    const dt = now - last;
    last = now;
    frames.push(dt);
    if (frames.length > 240) frames.shift();
    const avg = frames.reduce((a, b) => a + b, 0) / frames.length;
    fpsOut.textContent = `${(1000 / avg).toFixed(1)} fps · ${avg.toFixed(2)} ms`;
    const mode = pick.value;
    const v = Number(speed.value);

    if (mode === "pursuit" || mode === "ghosting") {
      x = (x + (v * dt) / 1000) % (W + 200);
      const bands = mode === "ghosting" ? ["#000000", "#404040", "#808080", "#c0c0c0", "#ffffff"] : ["#1c1c1c", "#1c1c1c", "#1c1c1c"];
      const bh = H / bands.length;
      bands.forEach((c, i) => { g.fillStyle = c; g.fillRect(0, i * bh, W, bh); });
      for (let i = 0; i < bands.length; i++) {
        const y = i * bh + bh / 2;
        if (mode === "pursuit") {
          g.fillStyle = "#2a2a2a";
          for (let k = 0; k < W; k += 32) g.fillRect(k, y - 70, 16, 140);
          drawUfo(g, x - 100, y);
        } else {
          g.fillStyle = i < 2 ? "#ffffff" : "#000000";
          g.fillRect(x - 100, y - bh * 0.28, 60, bh * 0.56);
          g.fillStyle = "#ff7a1a";
          g.fillRect(x - 20, y - bh * 0.1, 10, bh * 0.2);
        }
      }
      label(`${mode === "pursuit" ? t("labPursuitTip", "Follow the object with your eyes — sharper means less blur") : t("labGhostTip", "Trails = ghosting · bright halos = overdrive overshoot")} · ${v} px/s · ${Math.round(mon?.refresh_hz || 0)} Hz`);
    } else if (mode === "frametime") {
      g.fillStyle = "#0b0b0c"; g.fillRect(0, 0, W, H);
      const target = 1000 / (mon?.refresh_hz || 60);
      const gy = (ms) => H * 0.85 - (ms / (target * 3)) * H * 0.7;
      g.strokeStyle = "rgba(255,255,255,.15)"; g.setLineDash([6, 6]);
      [target, target * 2].forEach((m) => { g.beginPath(); g.moveTo(0, gy(m)); g.lineTo(W, gy(m)); g.stroke(); });
      g.setLineDash([]); g.strokeStyle = "#ff7a1a"; g.lineWidth = 2; g.beginPath();
      frames.forEach((f, i) => { const px = (i / 239) * W; i ? g.lineTo(px, gy(f)) : g.moveTo(px, gy(f)); });
      g.stroke();
      const jitter = Math.sqrt(frames.reduce((a, f) => a + (f - avg) ** 2, 0) / frames.length);
      label(`${t("target", "Target")} ${target.toFixed(2)} ms · ${t("jitter", "Jitter")} ±${jitter.toFixed(2)} ms`);
    } else if (mode === "vrr") {
      vrrPhase += dt / 1000;
      const busy = (Math.sin(vrrPhase * 1.3) * 0.5 + 0.5) * 18;
      const end = performance.now() + busy;
      while (performance.now() < end) { /* deliberate load swing to sweep the VRR range */ }
      const gray = 40;
      g.fillStyle = `rgb(${gray},${gray},${gray})`; g.fillRect(0, 0, W, H);
      g.fillStyle = "#ffffff";
      g.fillRect((Math.sin(vrrPhase * 2) * 0.4 + 0.5) * W - 40, H / 2 - 40, 80, 80);
      label(t("labVrrTip", "Watch the dark grey field: brightness pumping while the frame rate swings is VRR flicker"));
    } else if (mode === "pixels") {
      g.fillStyle = fields[pixelIdx]; g.fillRect(0, 0, W, H);
      label(t("labPixelsTip", "Click to cycle colors · look for stuck or dead pixels and uneven glow"), fields[pixelIdx] === "#ffffff" || fields[pixelIdx] === "#ffff00" || fields[pixelIdx] === "#00ffff" || fields[pixelIdx] === "#00ff00" ? "#000" : "#fff");
    } else if (mode === "banding") {
      const rows = [[255, 255, 255], [255, 0, 0], [0, 255, 0], [0, 0, 255]];
      const rh = H / (rows.length + 1);
      rows.forEach((c, i) => {
        const grad = g.createLinearGradient(0, 0, W, 0);
        grad.addColorStop(0, "#000"); grad.addColorStop(1, `rgb(${c.join(",")})`);
        g.fillStyle = grad; g.fillRect(0, i * rh, W, rh);
      });
      const y0 = rows.length * rh, cell = 4;
      for (let px = 0; px < W; px += cell * 2) {
        for (let py = y0; py < H; py += cell * 2) {
          g.fillStyle = "#000"; g.fillRect(px, py, cell, cell); g.fillRect(px + cell, py + cell, cell, cell);
          g.fillStyle = "#fff"; g.fillRect(px + cell, py, cell, cell); g.fillRect(px, py + cell, cell, cell);
        }
      }
      g.fillStyle = "rgb(186,186,186)";
      g.fillRect(W / 2 - 80, y0 + rh * 0.2, 160, rh * 0.6);
      label(t("labBandingTip", "Ramps should be smooth · the centre patch blends into the checker at gamma 2.2"));
    }
    raf = requestAnimationFrame(draw);
  }

  function label(text, color = "#fff") {
    g.font = "600 15px system-ui, sans-serif";
    g.fillStyle = color;
    g.globalAlpha = 0.85;
    g.fillText(text, 24, 36);
    g.globalAlpha = 1;
  }

  function close() {
    cancelAnimationFrame(raf);
    window.removeEventListener("resize", size);
    document.removeEventListener("keydown", onKey);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    host.hidden = true;
    host.replaceChildren();
  }
  function onKey(e) { if (e.key === "Escape") close(); }
  document.addEventListener("keydown", onKey);
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && !host.hidden) size(); }, { once: true });
  raf = requestAnimationFrame(draw);
}

function drawUfo(g, x, y) {
  g.fillStyle = "#7fd3ff";
  g.beginPath(); g.ellipse(x + 50, y - 12, 22, 18, 0, Math.PI, 0); g.fill();
  g.fillStyle = "#c9c9c9";
  g.beginPath(); g.ellipse(x + 50, y, 50, 14, 0, 0, Math.PI * 2); g.fill();
  g.fillStyle = "#ffcc33";
  for (let i = 0; i < 5; i++) { g.beginPath(); g.arc(x + 14 + i * 18, y + 2, 4, 0, Math.PI * 2); g.fill(); }
}
