/** A damped spring: x chases target with real momentum, so motion overshoots and settles like a physical part. */
export class Spring {
  v = 0;
  constructor(public x = 0, public target = 0, private k = 170, private d = 18) {}
  step(dt: number): number {
    // semi-implicit Euler: stable for dt <= 1/30 s at these stiffnesses
    this.v += (this.k * (this.target - this.x) - this.d * this.v) * dt;
    this.x += this.v * dt;
    return this.x;
  }
  /** Add velocity: a nudge, a pop, a squash. */
  kick(dv: number) { this.v += dv; }
  get resting(): boolean { return Math.abs(this.v) < 1e-3 && Math.abs(this.target - this.x) < 1e-3; }
}

/** One requestAnimationFrame loop that runs while fn(dt) returns true; kick() wakes it again. */
export function frameLoop(fn: (dt: number) => boolean) {
  let id = 0, last = 0;
  const tick = (t: number) => {
    const dt = Math.min(1 / 30, (t - last) / 1000 || 1 / 60);
    last = t;
    id = fn(dt) ? requestAnimationFrame(tick) : 0;
  };
  return {
    kick() { if (!id) { last = performance.now(); id = requestAnimationFrame(tick); } },
    stop() { cancelAnimationFrame(id); id = 0; },
  };
}
