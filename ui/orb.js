// The animated orb. States: idle, ready, hearing, listening, thinking, speaking, error.
// `level` (0..1) comes from the microphone while hearing and from playback while speaking.
(function () {
  const PALETTE = {
    idle:      { a: [100, 116, 139], b: [51, 65, 85] },
    ready:     { a: [56, 189, 248], b: [30, 64, 175] },
    hearing:   { a: [34, 211, 238], b: [14, 116, 144] },
    listening: { a: [56, 189, 248], b: [30, 64, 175] },
    thinking:  { a: [251, 191, 36], b: [180, 83, 9] },
    speaking:  { a: [196, 181, 253], b: [109, 40, 217] },
    error:     { a: [248, 113, 113], b: [153, 27, 27] },
  };

  class Orb {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.state = "idle";
      this.target = 0;      // incoming level
      this.level = 0;       // smoothed level
      this.color = { a: [...PALETTE.idle.a], b: [...PALETTE.idle.b] };
      this.ripples = [];
      this.t = 0;
      this.resize();
      new ResizeObserver(() => this.resize()).observe(canvas);
      requestAnimationFrame((ts) => this.frame(ts));
    }

    resize() {
      const dpr = window.devicePixelRatio || 1;
      const size = this.canvas.clientWidth || 220;
      this.canvas.width = size * dpr;
      this.canvas.height = size * dpr;
      this.size = size;
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    setState(s) { if (PALETTE[s]) this.state = s; if (s !== "hearing" && s !== "speaking" && s !== "listening") this.target = 0; }
    setLevel(v) { this.target = Math.max(0, Math.min(1, v)); }

    frame(ts) {
      this.t = ts / 1000;
      const want = PALETTE[this.state];
      for (const k of ["a", "b"]) for (let i = 0; i < 3; i++) this.color[k][i] += (want[k][i] - this.color[k][i]) * 0.08;
      this.level += (this.target - this.level) * (this.target > this.level ? 0.5 : 0.12);
      this.draw();
      requestAnimationFrame((t) => this.frame(t));
    }

    rgba(c, a) { return `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`; }

    draw() {
      const { ctx, size, t } = this;
      const cx = size / 2, cy = size / 2;
      const base = size * 0.24;
      const s = this.state;
      ctx.clearRect(0, 0, size, size);

      // Breathing and level response.
      let r = base;
      if (s === "idle") r *= 1 + 0.025 * Math.sin(t * 1.2);
      else if (s === "ready") r *= 1 + 0.04 * Math.sin(t * 2.0);
      else if (s === "thinking") r *= 1 + 0.03 * Math.sin(t * 4.0);
      else r *= 1 + 0.03 * Math.sin(t * 2.2) + 0.28 * this.level;

      // Outer glow.
      const glow = ctx.createRadialGradient(cx, cy, r * 0.6, cx, cy, r * 2.1);
      glow.addColorStop(0, this.rgba(this.color.a, s === "idle" ? 0.18 : 0.35));
      glow.addColorStop(1, this.rgba(this.color.a, 0));
      ctx.fillStyle = glow;
      ctx.beginPath(); ctx.arc(cx, cy, r * 2.1, 0, Math.PI * 2); ctx.fill();

      // Ripples while hearing the instructor.
      if ((s === "hearing" || s === "listening") && this.level > 0.08 && Math.random() < 0.15 + this.level * 0.5) {
        this.ripples.push({ r: r, a: 0.35 + this.level * 0.4 });
      }
      this.ripples = this.ripples.filter((p) => p.a > 0.02);
      for (const p of this.ripples) {
        ctx.strokeStyle = this.rgba(this.color.a, p.a);
        ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.arc(cx, cy, p.r, 0, Math.PI * 2); ctx.stroke();
        p.r += 1.6; p.a *= 0.955;
      }

      // Rotating arcs while thinking.
      if (s === "thinking") {
        ctx.lineWidth = 3;
        ctx.lineCap = "round";
        for (let i = 0; i < 3; i++) {
          const start = t * (1.6 + i * 0.5) + (i * Math.PI * 2) / 3;
          ctx.strokeStyle = this.rgba(this.color.a, 0.75 - i * 0.18);
          ctx.beginPath(); ctx.arc(cx, cy, r * (1.35 + i * 0.16), start, start + 1.1); ctx.stroke();
        }
      }

      // Core: a soft-edged blob. Its outline ripples with the voice while speaking.
      const wobble = s === "speaking" ? 0.05 + this.level * 0.16 : s === "hearing" ? this.level * 0.08 : 0.012;
      ctx.beginPath();
      const steps = 96;
      for (let i = 0; i <= steps; i++) {
        const ang = (i / steps) * Math.PI * 2;
        const d = 1
          + wobble * Math.sin(ang * 3 + t * 3.1)
          + wobble * 0.6 * Math.sin(ang * 5 - t * 2.3)
          + wobble * 0.35 * Math.sin(ang * 7 + t * 4.7);
        const x = cx + Math.cos(ang) * r * d;
        const y = cy + Math.sin(ang) * r * d;
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      const core = ctx.createRadialGradient(cx - r * 0.35, cy - r * 0.4, r * 0.1, cx, cy, r * 1.15);
      core.addColorStop(0, this.rgba([255, 255, 255], 0.9));
      core.addColorStop(0.25, this.rgba(this.color.a, 0.95));
      core.addColorStop(1, this.rgba(this.color.b, 0.95));
      ctx.fillStyle = core;
      ctx.fill();

      // Thin rim.
      ctx.strokeStyle = this.rgba(this.color.a, 0.5);
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }

  window.Orb = Orb;
})();
