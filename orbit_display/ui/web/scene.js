// Cinematic particle scene: a glowing helix of light flowing into a burning ring.
// Pure Canvas2D with additive sprites, adaptive quality, and reduced-motion support.

const TAU = Math.PI * 2;
const K_WARM = 0, K_HOT = 1, K_COOL = 2, K_DUST = 3, K_BOKEH = 4;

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
    // GPU path first (one draw call per layer); Canvas 2D is the automatic fallback.
    this.gl = new URLSearchParams(location.search).get("renderer") === "2d" ? null : this.initGL(canvas);
    this.g = this.gl ? null : canvas.getContext("2d", { alpha: false });
    this.renderer = this.gl ? "webgl" : "canvas2d";
    this.capacity = 6000;
    this.buf = new Float32Array(this.capacity * 5);
    this.count = 0;
    this.splitA = 0;
    this.dpr = 1;
    this.t = 0;
    this.last = 0;
    this.running = false;
    this.intensity = 0.7;
    this.target = 0.7;
    this.speed = 1;
    this.quality = 1;
    this.frameAvg = 0;
    this.samples = 0;
    this.anchor = { x: 0.2, y: 0.5, r: 120 };
    this.static = matchMedia("(prefers-reduced-motion: reduce)").matches; // no animation loop at all
    this.tier = "high";
    this.maxQuality = 1;
    this.minQuality = 0.35;
    this.dprCap = 1.75;
    this.fpsCap = 0;          // 0 = display refresh
    this.lastDraw = 0;
    this.frames = 0;
    this.fpsWindow = performance.now();
    this.fps = 0;
    this.pendingStatic = 0;
    this.setAccent("#ff7a1a");
    this.seed();
    this.resize = this.resize.bind(this);
    this.loopGen = 0;
    this.holds = new Set();   // reasons not to animate right now
    this.rafId = 0;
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

  /** Apply a performance tier: high | balanced | low, an fps limit and whether to animate. */
  configure({ tier = "high", fpsLimit = 0, animate = true } = {}) {
    this.tier = tier;
    const presets = {
      high: { max: 1, min: 0.35, dpr: 1.75, cap: 0 },
      balanced: { max: 0.55, min: 0.3, dpr: 1, cap: 30 },
      low: { max: 0.32, min: 0.32, dpr: 1, cap: 24 },
    };
    const p = presets[tier] || presets.high;
    this.maxQuality = p.max;
    this.minQuality = p.min;
    this.quality = Math.min(this.quality, p.max);
    if (tier !== "high") this.quality = p.max;
    this.fpsCap = fpsLimit > 0 ? (p.cap ? Math.min(p.cap, fpsLimit) : fpsLimit) : p.cap;
    const dprChanged = this.dprCap !== p.dpr;
    this.dprCap = p.dpr;
    this.static = !animate;
    if (dprChanged) this.resize();
    if (this.static) {
      this.stop();
      this.redraw();
    } else {
      this.start();
    }
  }

  /** One-off repaint for static mode (coalesced to one frame). */
  redraw() {
    if (this.pendingStatic) return;
    this.pendingStatic = requestAnimationFrame(() => {
      this.pendingStatic = 0;
      this.intensity = this.target;
      this.draw(0);
    });
  }

  stats() {
    return { renderer: this.renderer, particles: this.count, fps: this.fps, cost: this.frameAvg, quality: this.quality, tier: this.tier, target: this.fpsCap || 60, running: this.running, static: this.static };
  }

  setAnchor(x, y, r) {
    this.anchor = { x, y, r };
    if (this.static) this.redraw();
  }

  setIntensity(v) {
    this.target = Math.max(0.05, Math.min(1, v));
    if (this.static) this.redraw();
  }

  setSpeed(hz) {
    this.speed = Math.max(0.5, Math.min(2.2, (hz || 60) / 90));
  }

  seed() {
    const R = rng(7);
    this.strand = Array.from({ length: 800 }, () => ({ t: R(), n: (R() - 0.5) * 0.22, k: (R() - 0.5) * 0.004, s: 0.35 + R() * 0.9, w: R() }));
    this.halo = Array.from({ length: 400 }, () => ({ t: R(), a: R() * TAU, d: 0.25 + R() * 1.6, s: 0.2 + R() * 0.6, w: R() }));
    this.rungs = Array.from({ length: 26 }, (_, i) => ({ t: (i + 0.5) / 26 }));
    this.ring = Array.from({ length: 720 }, () => ({ a: R() * TAU, d: (R() + R() + R()) / 3 - 0.35, s: 0.25 + R() * 0.9, f: R() * TAU, hot: R() < 0.12 }));
    this.tendrils = Array.from({ length: 64 }, () => ({ a: R() * TAU, l: 0.08 + R() * 0.25, c: (R() - 0.5) * 1.4, f: R() * TAU }));
    this.bokeh = Array.from({ length: 16 }, () => ({ x: R(), y: R(), r: 30 + R() * 110, v: (R() - 0.5) * 0.004, a: 0.08 + R() * 0.25 }));
    this.dust = Array.from({ length: 170 }, () => ({ x: R(), y: R(), s: 0.6 + R() * 2.2, v: 0.002 + R() * 0.01, f: R() * TAU }));
  }

  resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, this.dprCap || 1.75);
    const { width, height } = this.c.getBoundingClientRect();
    this.W = Math.max(1, width);
    this.H = Math.max(1, height);
    this.c.width = Math.round(this.W * dpr);
    this.c.height = Math.round(this.H * dpr);
    this.dpr = dpr;
    if (this.g) this.g.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.draw(0);
  }

  start() {
    if (this.running || this.static || document.hidden || this.holds.size) return;
    this.running = true;
    this.last = performance.now();
    this.fpsWindow = this.last;
    this.frames = 0;
    const gen = ++this.loopGen; // a frame from an older loop must never keep running
    this.rafId = requestAnimationFrame((now) => this.frame(now, gen));
  }

  /** Pause while nobody can see the scene (window in the tray, a sheet in front of it). */
  hold(reason, on) {
    on ? this.holds.add(reason) : this.holds.delete(reason);
    this.holds.size ? this.stop() : this.start();
  }

  stop() {
    this.running = false;
    this.loopGen++;
    if (this.rafId) cancelAnimationFrame(this.rafId);
    this.rafId = 0;
    this.fps = 0;
  }

  frame(now, gen) {
    if (!this.running || gen !== this.loopGen) return;
    this.rafId = requestAnimationFrame((t) => this.frame(t, gen));
    // Frame-rate cap: skip display refreshes until the next slot.
    if (this.fpsCap && now - this.lastDraw < 1000 / this.fpsCap - 1.5) return;
    this.lastDraw = now;
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    const t0 = performance.now();
    this.draw(dt);
    const cost = performance.now() - t0;
    this.samples++;
    const k = this.samples < 20 ? 1 / this.samples : 0.05; // true average first, then smooth
    this.frameAvg = this.frameAvg * (1 - k) + cost * k;
    if (this.frameAvg > 11 && this.quality > this.minQuality) this.quality = Math.max(this.minQuality, this.quality - 0.02);
    else if (this.frameAvg < 6 && this.quality < this.maxQuality) this.quality = Math.min(this.maxQuality, this.quality + 0.01);
    this.frames++;
    if (now - this.fpsWindow >= 1000) {
      this.fps = (this.frames * 1000) / (now - this.fpsWindow);
      this.frames = 0;
      this.fpsWindow = now;
    }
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

  /** Helix geometry only changes on resize / anchor moves: cache it instead of recomputing every frame. */
  geometry() {
    const A = this.anchor;
    const key = `${this.W}|${this.H}|${A.x.toFixed(1)}|${A.y.toFixed(1)}|${A.r.toFixed(1)}`;
    if (this.geoKey === key) return this.geo;
    const turns = (this.W < 860 ? 2.2 : 3.4) * TAU;
    const scale = this.helixScale();
    const strand = new Float32Array(this.strand.length * 8);
    this.strand.forEach((p, i) => {
      const [x, y, nx, ny, tx, ty] = this.axis(p.t);
      strand.set([x, y, nx, ny, tx, ty, scale * (0.12 - 0.085 * p.t), p.t * turns], i * 8);
    });
    const halo = new Float32Array(this.halo.length * 3);
    this.halo.forEach((h, i) => {
      const [x, y] = this.axis(h.t);
      halo.set([x, y, scale * (0.12 - 0.085 * h.t) * h.d], i * 3);
    });
    this.geo = { strand, halo };
    this.geoKey = key;
    return this.geo;
  }

  helixPoint(t, strand, extra = 0) {
    const [x, y, nx, ny, tx, ty] = this.axis(t);
    const R = this.helixScale() * (0.12 - 0.085 * t);
    const phi = t * (this.W < 860 ? 2.2 : 3.4) * TAU + this.t * 0.32 * this.speed + strand * Math.PI;
    const c = Math.cos(phi), d = Math.sin(phi);
    return { x: x + nx * c * R + tx * extra, y: y + ny * c * R + ty * extra, depth: d, R };
  }

  // ------------------------------------------------------------------ simulation -> particle list
  emit(kind, x, y, size, alpha) {
    if (alpha <= 0.004 || size <= 0.05) return;
    let i = this.count;
    if (i >= this.capacity) return;
    const b = this.buf;
    i *= 5;
    b[i] = x; b[i + 1] = y; b[i + 2] = size; b[i + 3] = alpha > 1 ? 1 : alpha; b[i + 4] = kind;
    this.count++;
  }

  draw(dt) {
    const W = this.W, H = this.H;
    if (!W || !H) return;
    this.t += dt;
    this.intensity += (this.target - this.intensity) * Math.min(1, dt * 4 || 1);
    const I = this.intensity, q = this.quality;
    this.count = 0;

    // ---- layer A (additive, behind the ring core)
    for (const k of this.bokeh) {
      k.x += k.v * dt * 6;
      if (k.x > 1.15) k.x = -0.15;
      if (k.x < -0.15) k.x = 1.15;
      this.emit(K_BOKEH, k.x * W, k.y * H, k.r * (0.8 + I * 0.4), k.a * (0.6 + I * 0.5));
    }
    const geo = this.geometry();
    const G = geo.strand;
    const pulse = (this.t * 0.11 * this.speed) % 1;
    const spin = this.t * 0.32 * this.speed;
    const nStrand = Math.floor(this.strand.length * q);
    const glow = 0.8 + I * 0.4, alphaK = 0.55 + I * 0.55;
    for (let i = 0; i < nStrand; i++) {
      const p = this.strand[i];
      const o = i * 8;
      const x0 = G[o], y0 = G[o + 1], nx = G[o + 2], ny = G[o + 3], R = G[o + 6];
      const shiftX = G[o + 4] * p.k * W, shiftY = G[o + 5] * p.k * W;
      const jitter = p.n * R * 0.35;
      const dp = (p.t - pulse) * 14;
      const near = Math.exp(-dp * dp);
      for (let s = 0; s < 2; s++) {
        const phi = G[o + 7] + spin + s * Math.PI;
        const c = Math.cos(phi), depth = Math.sin(phi);
        const front = (depth + 1) / 2;
        const size = (3.2 + p.s * 4.2) * (1.05 - p.t * 0.6) * (0.55 + front * 0.6) * glow;
        const off = c * R + jitter;
        const kind = near > 0.4 || (front > 0.75 && p.w > 0.8) ? K_HOT : front < 0.32 && p.w > 0.55 ? K_COOL : K_WARM;
        this.emit(kind, x0 + nx * off + shiftX, y0 + ny * off + shiftY, size, (0.16 + front * 0.62) * alphaK + near * 0.8);
      }
    }
    const steps = Math.max(4, Math.floor(16 * q));
    for (const rung of this.rungs) {
      const a = this.helixPoint(rung.t, 0), c = this.helixPoint(rung.t, 1);
      for (let j = 0; j <= steps; j++) {
        const f = j / steps;
        const depth = a.depth + (c.depth - a.depth) * f;
        this.emit(j % 3 ? K_WARM : K_COOL, a.x + (c.x - a.x) * f, a.y + (c.y - a.y) * f,
          (2.2 + (1 - rung.t) * 3) * (0.7 + (depth + 1) * 0.25), (0.12 + ((depth + 1) / 2) * 0.35) * (0.6 + I * 0.5));
      }
    }
    const nHalo = Math.floor(this.halo.length * q);
    const HG = geo.halo;
    for (let i = 0; i < nHalo; i++) {
      const h = this.halo[i];
      const R = HG[i * 3 + 2], a = h.a + this.t * 0.05;
      this.emit(K_DUST, HG[i * 3] + Math.cos(a) * R, HG[i * 3 + 1] + Math.sin(a) * R, (1.4 + h.s * 3) * (1.1 - h.t * 0.6),
        (0.15 + 0.35 * Math.abs(Math.sin(this.t * 1.3 + h.w * 9))) * (0.5 + I * 0.5));
    }
    this.splitA = this.count;

    // ---- layer B (additive, in front of the ring core)
    const A = this.anchor;
    const nRing = Math.floor(this.ring.length * (0.4 + 0.6 * q));
    const flare = 0.55 + I * 0.75;
    for (let i = 0; i < nRing; i++) {
      const p = this.ring[i];
      const flick = 0.5 + 0.5 * Math.sin(this.t * (2.2 + p.s * 3) + p.f);
      const wob = Math.sin(p.a * 7 + this.t * 1.7) * 0.025 + Math.sin(p.a * 13 - this.t * 2.3) * 0.015;
      const rad = A.r * (1 + (p.d + wob) * 0.32 * flare);
      const ang = p.a + this.t * 0.04;
      this.emit(p.hot ? K_HOT : K_WARM, A.x + Math.cos(ang) * rad, A.y + Math.sin(ang) * rad,
        (1.6 + p.s * 4) * (0.7 + flick * 0.6) * (0.8 + I * 0.5), (0.25 + flick * 0.6) * (0.45 + I * 0.7));
    }
    for (const td of this.tendrils) {
      const life = 0.5 + 0.5 * Math.sin(this.t * 2.6 + td.f);
      const L = A.r * td.l * life * flare;
      for (let j = 0; j < 6; j++) {
        const f = j / 6;
        const ang = td.a + this.t * 0.04 + td.c * f * 0.25;
        const rad = A.r * 1.02 + L * f;
        this.emit(K_WARM, A.x + Math.cos(ang) * rad, A.y + Math.sin(ang) * rad, (3.4 - f * 2.6) * (0.8 + I * 0.4), (1 - f) * 0.55 * life * (0.5 + I * 0.6));
      }
    }
    for (const d of this.dust) {
      d.y -= d.v * dt;
      if (d.y < -0.02) d.y = 1.02;
      this.emit(K_DUST, d.x * W, d.y * H, d.s, 0.35 * (0.4 + 0.6 * Math.abs(Math.sin(this.t * 0.8 + d.f))));
    }

    if (this.gl) this.renderGL(I);
    else this.render2D(I);
  }

  // ------------------------------------------------------------------ Canvas 2D fallback
  render2D(I) {
    const g = this.g, W = this.W, H = this.H, [r, gg, b] = this.rgb;
    g.globalCompositeOperation = "source-over";
    g.globalAlpha = 1;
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
    const sprites = [this.sWarm, this.sHot, this.sCool, this.sDust, this.sBokeh];
    const buf = this.buf;
    const paint = (from, to) => {
      g.globalCompositeOperation = "lighter";
      for (let i = from; i < to; i++) {
        const o = i * 5, s = buf[o + 2];
        g.globalAlpha = buf[o + 3];
        g.drawImage(sprites[buf[o + 4]], buf[o] - s, buf[o + 1] - s, s * 2, s * 2);
      }
    };
    paint(0, this.splitA);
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
    paint(this.splitA, this.count);
    g.globalAlpha = 1;
    g.globalCompositeOperation = "source-over";
  }

  // ------------------------------------------------------------------ WebGL (GPU, one draw call per layer)
  initGL(canvas) {
    const gl = canvas.getContext("webgl", { alpha: false, antialias: false, premultipliedAlpha: true, preserveDrawingBuffer: false, powerPreference: "default" });
    if (!gl) return null;
    const compile = (type, src) => {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));
      return sh;
    };
    const link = (vs, fs) => {
      const p = gl.createProgram();
      gl.attachShader(p, compile(gl.VERTEX_SHADER, vs));
      gl.attachShader(p, compile(gl.FRAGMENT_SHADER, fs));
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
      return p;
    };
    try {
      const pts = link(`
        attribute vec2 a_pos; attribute float a_size; attribute float a_alpha; attribute float a_kind;
        uniform vec2 u_res; uniform float u_dpr; uniform float u_maxPt;
        varying float v_alpha; varying float v_kind;
        void main() {
          gl_Position = vec4(a_pos / u_res * 2.0 - 1.0, 0.0, 1.0) * vec4(1.0, -1.0, 1.0, 1.0);
          gl_PointSize = min(a_size * 2.0 * u_dpr, u_maxPt);
          v_alpha = a_alpha; v_kind = a_kind;
        }`, `
        precision mediump float;
        uniform vec3 u_acc;
        varying float v_alpha; varying float v_kind;
        void main() {
          float d = length(gl_PointCoord - 0.5) * 2.0;
          if (d > 1.0) discard;
          vec3 c; float a;
          if (v_kind < 0.5) {            // warm
            c = mix(vec3(1.0, 0.98, 0.92), u_acc, smoothstep(0.0, 0.18, d));
            a = d < 0.18 ? mix(1.0, 0.95, d / 0.18) : d < 0.45 ? mix(0.95, 0.35, (d - 0.18) / 0.27) : mix(0.35, 0.0, (d - 0.45) / 0.55);
          } else if (v_kind < 1.5) {     // hot
            c = d < 0.25 ? mix(vec3(1.0), vec3(1.0, 0.886, 0.667), d / 0.25) : mix(vec3(1.0, 0.886, 0.667), u_acc, smoothstep(0.25, 0.6, d));
            a = d < 0.25 ? mix(1.0, 0.9, d / 0.25) : d < 0.6 ? mix(0.9, 0.25, (d - 0.25) / 0.35) : mix(0.25, 0.0, (d - 0.6) / 0.4);
          } else if (v_kind < 2.5) {     // cool
            c = mix(vec3(0.86, 0.82, 1.0), vec3(0.47, 0.43, 0.78), smoothstep(0.0, 0.3, d));
            a = d < 0.3 ? mix(0.9, 0.55, d / 0.3) : mix(0.55, 0.0, (d - 0.3) / 0.7);
          } else if (v_kind < 3.5) {     // dust
            c = vec3(1.0, 0.925, 0.82); a = 1.0 - d;
          } else {                       // bokeh
            c = u_acc; a = d < 0.55 ? mix(0.55, 0.18, d / 0.55) : mix(0.18, 0.0, (d - 0.55) / 0.45);
          }
          a *= v_alpha;
          gl_FragColor = vec4(c * a, a);
        }`);
      const bg = link(`
        attribute vec2 a_pos; varying vec2 v_uv;
        void main() { v_uv = a_pos * 0.5 + 0.5; v_uv.y = 1.0 - v_uv.y; gl_Position = vec4(a_pos, 0.0, 1.0); }`, `
        precision mediump float;
        uniform vec2 u_res; uniform vec3 u_acc; uniform float u_i; uniform vec3 u_disk;
        varying vec2 v_uv;
        void main() {
          vec2 p = v_uv * u_res;
          vec3 col = vec3(0.043, 0.035, 0.043);
          float d1 = clamp(distance(p, vec2(u_res.x * 0.9, u_res.y * 0.2)) / (u_res.x * 0.6), 0.0, 1.0);
          col = mix(col, u_acc, (0.22 + u_i * 0.12) * (1.0 - d1));
          float d2 = clamp(distance(p, vec2(u_res.x * 0.18, u_res.y * 0.95)) / (u_res.x * 0.45), 0.0, 1.0);
          col = mix(col, vec3(min(1.0, u_acc.r + 0.08), u_acc.g, u_acc.b * 0.6), (0.18 + u_i * 0.1) * (1.0 - d2));
          gl_FragColor = vec4(col, 1.0);
        }`);
      const disk = link(`
        attribute vec2 a_pos; uniform vec3 u_disk; uniform vec2 u_res; varying vec2 v_local;
        void main() {
          v_local = a_pos;
          vec2 px = u_disk.xy + a_pos * u_disk.z * 1.02;
          gl_Position = vec4(px / u_res * 2.0 - 1.0, 0.0, 1.0) * vec4(1.0, -1.0, 1.0, 1.0);
        }`, `
        precision mediump float; varying vec2 v_local;
        void main() {
          float d = length(v_local);
          if (d > 1.0) discard;
          float a = d < 0.86 ? 1.0 : mix(0.98, 0.0, (d - 0.86) / 0.14);
          gl_FragColor = vec4(vec3(0.0), a);
        }`);
      this.glp = {
        pts, bg, disk,
        buf: gl.createBuffer(),
        quad: (() => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW); return b; })(),
        maxPt: gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE)[1] || 256,
      };
      canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.glLost = true; }, false);
      canvas.addEventListener("webglcontextrestored", () => { this.glLost = false; this.gl = this.initGL(canvas); this.resize(); }, false);
      return gl;
    } catch (err) {
      console.warn("Orbit: WebGL renderer unavailable, using Canvas 2D", err);
      return null;
    }
  }

  renderGL(I) {
    const gl = this.gl, P = this.glp;
    if (this.glLost) return;
    const W = this.W, H = this.H, dpr = this.dpr, acc = this.rgb.map((v) => v / 255);
    gl.viewport(0, 0, this.c.width, this.c.height);
    gl.disable(gl.DEPTH_TEST);

    // background
    gl.disable(gl.BLEND);
    gl.useProgram(P.bg);
    gl.bindBuffer(gl.ARRAY_BUFFER, P.quad);
    let loc = gl.getAttribLocation(P.bg, "a_pos");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    gl.uniform2f(gl.getUniformLocation(P.bg, "u_res"), W, H);
    gl.uniform3fv(gl.getUniformLocation(P.bg, "u_acc"), acc);
    gl.uniform1f(gl.getUniformLocation(P.bg, "u_i"), I);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.disableVertexAttribArray(loc);

    // particles
    gl.enable(gl.BLEND);
    gl.useProgram(P.pts);
    gl.bindBuffer(gl.ARRAY_BUFFER, P.buf);
    gl.bufferData(gl.ARRAY_BUFFER, this.buf.subarray(0, this.count * 5), gl.DYNAMIC_DRAW);
    const attrs = [["a_pos", 2, 0], ["a_size", 1, 8], ["a_alpha", 1, 12], ["a_kind", 1, 16]].map(([n, size, off]) => {
      const l = gl.getAttribLocation(P.pts, n);
      gl.enableVertexAttribArray(l);
      gl.vertexAttribPointer(l, size, gl.FLOAT, false, 20, off);
      return l;
    });
    gl.uniform2f(gl.getUniformLocation(P.pts, "u_res"), W, H);
    gl.uniform1f(gl.getUniformLocation(P.pts, "u_dpr"), dpr);
    gl.uniform1f(gl.getUniformLocation(P.pts, "u_maxPt"), P.maxPt);
    gl.uniform3fv(gl.getUniformLocation(P.pts, "u_acc"), acc);
    gl.blendFunc(gl.ONE, gl.ONE); // additive, like canvas "lighter"
    gl.drawArrays(gl.POINTS, 0, this.splitA);

    // ring core (normal blending, between the layers)
    for (const l of attrs) gl.disableVertexAttribArray(l);
    gl.useProgram(P.disk);
    gl.bindBuffer(gl.ARRAY_BUFFER, P.quad);
    loc = gl.getAttribLocation(P.disk, "a_pos");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    gl.uniform3f(gl.getUniformLocation(P.disk, "u_disk"), this.anchor.x, this.anchor.y, this.anchor.r);
    gl.uniform2f(gl.getUniformLocation(P.disk, "u_res"), W, H);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.disableVertexAttribArray(loc);

    // front layer
    gl.useProgram(P.pts);
    gl.bindBuffer(gl.ARRAY_BUFFER, P.buf);
    for (const [n, size, off] of [["a_pos", 2, 0], ["a_size", 1, 8], ["a_alpha", 1, 12], ["a_kind", 1, 16]]) {
      const l = gl.getAttribLocation(P.pts, n);
      gl.enableVertexAttribArray(l);
      gl.vertexAttribPointer(l, size, gl.FLOAT, false, 20, off);
    }
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.drawArrays(gl.POINTS, this.splitA, this.count - this.splitA);
    for (const l of attrs) gl.disableVertexAttribArray(l);
  }
}
