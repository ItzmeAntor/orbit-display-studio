// Cinematic particle scene: a glowing helix of light flowing into a burning ring.
// Pure Canvas2D with additive sprites, adaptive quality, and reduced-motion support.

const TAU = Math.PI * 2;

function sprite(size, stops) {
  const c = document.createElement("canvas");
  c.width = c.height = size;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  for (const [o, col] of stops) grad.addColorStop(o, col);
  g.fillStyle = grad;
  g.fillRect(0, 0, size, size);
  return c;
}

function rng(seed) {
  let s = seed >>> 0;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}

function hexToRgb(hex) {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export class Scene {
  constructor(canvas) {
    this.c = canvas;
    this.g = canvas.getContext("2d", { alpha: false });
    this.t = 0;
    this.last = 0;
    this.running = false;
    this.intensity = 0.7;
    this.target = 0.7;
    this.speed = 1;
    this.quality = 1;
    this.frameAvg = 16;
    this.anchor = { x: 0.2, y: 0.5, r: 120 };
    this.reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.setAccent("#ff7a1a");
    this.seed();
    this.resize = this.resize.bind(this);
    this.frame = this.frame.bind(this);
    new ResizeObserver(this.resize).observe(canvas);
    document.addEventListener("visibilitychange", () => (document.hidden ? this.stop() : this.start()));
    this.resize();
  }

  setAccent(hex) {
    const [r, g, b] = hexToRgb(hex);
    this.rgb = [r, g, b];
    const warm = `rgba(${r},${g},${b},`;
    this.sWarm = sprite(64, [[0, "rgba(255,250,235,1)"], [0.18, warm + "0.95)"], [0.45, warm + "0.35)"], [1, warm + "0)"]]);
    this.sHot = sprite(64, [[0, "rgba(255,255,255,1)"], [0.25, "rgba(255,226,170,0.9)"], [0.6, warm + "0.25)"], [1, warm + "0)"]]);
    this.sCool = sprite(64, [[0, "rgba(220,210,255,0.9)"], [0.3, "rgba(120,110,200,0.55)"], [1, "rgba(80,70,160,0)"]]);
    this.sBokeh = sprite(128, [[0, warm + "0.55)"], [0.55, warm + "0.18)"], [1, warm + "0)"]]);
    this.sDust = sprite(16, [[0, "rgba(255,236,210,1)"], [1, "rgba(255,236,210,0)"]]);
  }

  setAnchor(x, y, r) {
    this.anchor = { x, y, r };
    if (this.reduced) this.draw(0);
  }

  setIntensity(v) {
    this.target = Math.max(0.05, Math.min(1, v));
    if (this.reduced) {
      this.intensity = this.target;
      this.draw(0);
    }
  }

  setSpeed(hz) {
    this.speed = Math.max(0.5, Math.min(2.2, (hz || 60) / 90));
  }

  seed() {
    const R = rng(7);
    this.strand = Array.from({ length: 1100 }, () => ({ t: R(), n: (R() - 0.5) * 0.22, k: (R() - 0.5) * 0.004, s: 0.35 + R() * 0.9, w: R() }));
    this.halo = Array.from({ length: 520 }, () => ({ t: R(), a: R() * TAU, d: 0.25 + R() * 1.6, s: 0.2 + R() * 0.6, w: R() }));
    this.rungs = Array.from({ length: 26 }, (_, i) => ({ t: (i + 0.5) / 26 }));
    this.ring = Array.from({ length: 1000 }, () => ({ a: R() * TAU, d: (R() + R() + R()) / 3 - 0.35, s: 0.25 + R() * 0.9, f: R() * TAU, hot: R() < 0.12 }));
    this.tendrils = Array.from({ length: 90 }, () => ({ a: R() * TAU, l: 0.08 + R() * 0.25, c: (R() - 0.5) * 1.4, f: R() * TAU }));
    this.bokeh = Array.from({ length: 16 }, () => ({ x: R(), y: R(), r: 30 + R() * 110, v: (R() - 0.5) * 0.004, a: 0.08 + R() * 0.25 }));
    this.dust = Array.from({ length: 170 }, () => ({ x: R(), y: R(), s: 0.6 + R() * 2.2, v: 0.002 + R() * 0.01, f: R() * TAU }));
  }

  resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
    const { width, height } = this.c.getBoundingClientRect();
    this.W = Math.max(1, width);
    this.H = Math.max(1, height);
    this.c.width = Math.round(this.W * dpr);
    this.c.height = Math.round(this.H * dpr);
    this.g.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.draw(0);
  }

  start() {
    if (this.running || this.reduced) return;
    this.running = true;
    this.last = performance.now();
    requestAnimationFrame(this.frame);
  }

  stop() {
    this.running = false;
  }

  frame(now) {
    if (!this.running) return;
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    const t0 = performance.now();
    this.draw(dt);
    const cost = performance.now() - t0;
    this.frameAvg = this.frameAvg * 0.95 + cost * 0.05;
    if (this.frameAvg > 11 && this.quality > 0.35) this.quality -= 0.02;
    else if (this.frameAvg < 6 && this.quality < 1) this.quality += 0.01;
    requestAnimationFrame(this.frame);
  }

  axis(t) {
    // Quadratic Bézier from the top-right corner into the ring.
    const { W, H } = this;
    const a = this.anchor;
    const narrow = W < 860 || H > W * 1.05;
    const p0 = narrow ? [W * 1.04, -H * 0.03] : [W * 0.93, -H * 0.12];
    const p1 = narrow ? [W * 0.86, Math.max(a.y * 0.55, H * 0.12)] : [W * 0.6, H * 0.6];
    const p2 = [a.x + a.r * 0.15, a.y + a.r * 0.05];
    const u = 1 - t;
    const x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0];
    const y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1];
    const dx = 2 * u * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0]);
    const dy = 2 * u * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1]);
    const len = Math.hypot(dx, dy) || 1;
    return [x, y, -dy / len, dx / len, dx / len, dy / len];
  }

  helixScale() {
    // Tie helix thickness to the smaller side so it never balloons into loops on tall/narrow windows.
    return Math.min(this.H, this.W * 0.72);
  }

  helixPoint(t, strand, extra = 0) {
    const [x, y, nx, ny, tx, ty] = this.axis(t);
    const R = this.helixScale() * (0.12 - 0.085 * t);
    const phi = t * (this.W < 860 ? 2.2 : 3.4) * TAU + this.t * 0.32 * this.speed + strand * Math.PI;
    const c = Math.cos(phi), d = Math.sin(phi);
    return { x: x + nx * c * R + tx * extra, y: y + ny * c * R + ty * extra, depth: d, R };
  }

  draw(dt) {
    const g = this.g, W = this.W, H = this.H;
    if (!W || !H) return;
    this.t += dt;
    this.intensity += (this.target - this.intensity) * Math.min(1, dt * 4 || 1);
    const I = this.intensity, q = this.quality;
    const [r, gg, b] = this.rgb;

    // backdrop
    g.globalCompositeOperation = "source-over";
    g.fillStyle = "#0b090b";
    g.fillRect(0, 0, W, H);
    let grad = g.createRadialGradient(W * 0.9, H * 0.2, 0, W * 0.9, H * 0.2, W * 0.6);
    grad.addColorStop(0, `rgba(${r},${gg},${b},${0.22 + I * 0.12})`);
    grad.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, W, H);
    grad = g.createRadialGradient(W * 0.18, H * 0.95, 0, W * 0.18, H * 0.95, W * 0.45);
    grad.addColorStop(0, `rgba(${Math.min(255, r + 20)},${gg},${b * 0.6},${0.18 + I * 0.1})`);
    grad.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, W, H);

    g.globalCompositeOperation = "lighter";
    for (const k of this.bokeh) {
      k.x += k.v * dt * 6;
      if (k.x > 1.15) k.x = -0.15;
      if (k.x < -0.15) k.x = 1.15;
      const s = k.r * (0.8 + I * 0.4);
      g.globalAlpha = k.a * (0.6 + I * 0.5);
      g.drawImage(this.sBokeh, k.x * W - s, k.y * H - s, s * 2, s * 2);
    }

    // helix strands
    const pulse = (this.t * 0.11 * this.speed) % 1;
    const nStrand = Math.floor(this.strand.length * q);
    for (let i = 0; i < nStrand; i++) {
      const p = this.strand[i];
      for (let sIdx = 0; sIdx < 2; sIdx++) {
        const pt = this.helixPoint(p.t, sIdx, p.k * W);
        const front = (pt.depth + 1) / 2;
        const scale = (1.05 - p.t * 0.6) * (0.55 + front * 0.6);
        const size = (3.2 + p.s * 4.2) * scale * (0.8 + I * 0.4);
        const near = Math.exp(-Math.pow((p.t - pulse) * 14, 2));
        const jitterN = p.n * pt.R * 0.35;
        const [, , nx, ny] = this.axis(p.t);
        const x = pt.x + nx * jitterN, y = pt.y + ny * jitterN;
        g.globalAlpha = Math.min(1, (0.16 + front * 0.62) * (0.55 + I * 0.55) + near * 0.8);
        const spr = near > 0.4 || (front > 0.75 && p.w > 0.8) ? this.sHot : front < 0.32 && p.w > 0.55 ? this.sCool : this.sWarm;
        g.drawImage(spr, x - size, y - size, size * 2, size * 2);
      }
    }
    // base-pair rungs
    for (const rung of this.rungs) {
      const a = this.helixPoint(rung.t, 0), c = this.helixPoint(rung.t, 1);
      const steps = Math.max(4, Math.floor(16 * q));
      for (let j = 0; j <= steps; j++) {
        const f = j / steps;
        const x = a.x + (c.x - a.x) * f, y = a.y + (c.y - a.y) * f;
        const depth = a.depth + (c.depth - a.depth) * f;
        const size = (2.2 + (1 - rung.t) * 3) * (0.7 + (depth + 1) * 0.25);
        g.globalAlpha = (0.12 + ((depth + 1) / 2) * 0.35) * (0.6 + I * 0.5);
        g.drawImage(j % 3 ? this.sWarm : this.sCool, x - size, y - size, size * 2, size * 2);
      }
    }
    // scattered halo
    const nHalo = Math.floor(this.halo.length * q);
    for (let i = 0; i < nHalo; i++) {
      const h = this.halo[i];
      const [x, y] = this.axis(h.t);
      const R = this.helixScale() * (0.12 - 0.085 * h.t) * h.d;
      const a = h.a + this.t * 0.05;
      const size = (1.4 + h.s * 3) * (1.1 - h.t * 0.6);
      g.globalAlpha = (0.15 + 0.35 * Math.abs(Math.sin(this.t * 1.3 + h.w * 9))) * (0.5 + I * 0.5);
      g.drawImage(this.sDust, x + Math.cos(a) * R - size, y + Math.sin(a) * R - size, size * 2, size * 2);
    }

    // ring (black core first)
    const A = this.anchor;
    g.globalCompositeOperation = "source-over";
    g.globalAlpha = 1;
    grad = g.createRadialGradient(A.x, A.y, 0, A.x, A.y, A.r * 1.02);
    grad.addColorStop(0, "rgba(0,0,0,1)");
    grad.addColorStop(0.86, "rgba(4,3,4,0.98)");
    grad.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = grad;
    g.beginPath();
    g.arc(A.x, A.y, A.r * 1.02, 0, TAU);
    g.fill();

    g.globalCompositeOperation = "lighter";
    const nRing = Math.floor(this.ring.length * (0.4 + 0.6 * q));
    const flare = 0.55 + I * 0.75;
    for (let i = 0; i < nRing; i++) {
      const p = this.ring[i];
      const flick = 0.5 + 0.5 * Math.sin(this.t * (2.2 + p.s * 3) + p.f);
      const wob = Math.sin(p.a * 7 + this.t * 1.7) * 0.025 + Math.sin(p.a * 13 - this.t * 2.3) * 0.015;
      const rad = A.r * (1 + (p.d + wob) * 0.32 * flare);
      const ang = p.a + this.t * 0.04;
      const size = (1.6 + p.s * 4) * (0.7 + flick * 0.6) * (0.8 + I * 0.5);
      g.globalAlpha = Math.min(1, (0.25 + flick * 0.6) * (0.45 + I * 0.7));
      g.drawImage(p.hot ? this.sHot : this.sWarm, A.x + Math.cos(ang) * rad - size, A.y + Math.sin(ang) * rad - size, size * 2, size * 2);
    }
    // tendrils of flame
    for (const td of this.tendrils) {
      const life = 0.5 + 0.5 * Math.sin(this.t * 2.6 + td.f);
      const L = A.r * td.l * life * flare;
      const steps = 7;
      for (let j = 0; j < steps; j++) {
        const f = j / steps;
        const ang = td.a + this.t * 0.04 + td.c * f * 0.25;
        const rad = A.r * 1.02 + L * f;
        const size = (3.4 - f * 2.6) * (0.8 + I * 0.4);
        g.globalAlpha = (1 - f) * 0.55 * life * (0.5 + I * 0.6);
        g.drawImage(this.sWarm, A.x + Math.cos(ang) * rad - size, A.y + Math.sin(ang) * rad - size, size * 2, size * 2);
      }
    }

    // drifting dust
    for (const d of this.dust) {
      d.y -= d.v * dt;
      if (d.y < -0.02) d.y = 1.02;
      const tw = 0.4 + 0.6 * Math.abs(Math.sin(this.t * 0.8 + d.f));
      g.globalAlpha = 0.35 * tw;
      g.drawImage(this.sDust, d.x * W - d.s, d.y * H - d.s, d.s * 2, d.s * 2);
    }
    g.globalAlpha = 1;
    g.globalCompositeOperation = "source-over";
  }
}
