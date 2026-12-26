import { afterNextRender, Component, computed, DestroyRef, effect, ElementRef, inject, signal, untracked, viewChild } from '@angular/core';
import { Companion, Line, Mode } from '../../core/companion';
import { PlanKind } from '../../core/models';
import { Session } from '../../core/session';
import { Icon } from '../../shared/icon';
import { RichTextPipe } from '../../shared/rich-text.pipe';
import { frameLoop, Spring } from '../../shared/spring';
import type { Character } from './character';

const REDUCED = typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;
const TAIL = 26;                        // px the balloon's tail reaches out toward the box (down when stacked, left when split)
const SPLIT = 520;                      // companion width at which the box moves to the left of the balloon (matches the CSS container query)
const RADIUS = 24;
const SPARK_COLORS = ['#f6c1a8', '#ec93ad', '#b98ad8', '#5fd4e6', '#f1ece7'];
const clamp = (v: number, lo = -1, hi = 1) => Math.min(hi, Math.max(lo, v));

/** Rounded rectangle plus a curved tail whose tip sits `tip` px off its rest point: one outline, so the tail has no seam.
 *  side 'down': tail from the bottom centre (box below). side 'left': tail from the left edge near the head (box to the left). */
export function balloonPath(w: number, h: number, tip: number, side: 'down' | 'left' = 'down', headY = h * 0.38): string {
  const r = RADIUS, b = 15, cx = w / 2, tx = cx + tip, L = TAIL;
  if (side === 'left') {
    const y0 = clamp(headY, r + b + 4, h - r - b - 4), ty = y0 + tip;
    return `M${r},0 H${w - r} A${r},${r} 0 0 1 ${w},${r} V${h - r} A${r},${r} 0 0 1 ${w - r},${h} `
      + `H${r} A${r},${r} 0 0 1 0,${h - r} V${y0 + b} `
      + `C${-L * 0.35},${y0 + b * 0.4} ${-L * 0.7},${ty + 4} ${-L},${ty} `
      + `C${-L * 0.6},${ty - 6} ${-L * 0.3},${y0 - b * 0.2} 0,${y0 - b} `
      + `V${r} A${r},${r} 0 0 1 ${r},0 Z`;
  }
  return `M${r},0 H${w - r} A${r},${r} 0 0 1 ${w},${r} V${h - r} A${r},${r} 0 0 1 ${w - r},${h} `
    + `H${cx + b} C${cx + b * 0.4},${h + L * 0.35} ${tx + 4},${h + L * 0.7} ${tx},${h + L} `
    + `C${tx - 6},${h + L * 0.6} ${cx - b * 0.2},${h + L * 0.3} ${cx - b},${h} `
    + `H${r} A${r},${r} 0 0 1 0,${h - r} V${r} A${r},${r} 0 0 1 ${r},0 Z`;
}

interface Spark { el: HTMLElement; x: number; y: number; vx: number; vy: number; age: number; life: number; }

/** Right-hand panel: the 3D assistant, its speech bubble and the input. Lives in the shell, on every page. */
@Component({
  selector: 'app-companion',
  imports: [Icon, RichTextPipe],
  templateUrl: './companion.html',
  styleUrl: './companion.css',
})
export class CompanionPanel {
  readonly c = inject(Companion);
  readonly session = inject(Session);
  private destroyRef = inject(DestroyRef);
  private stage = viewChild.required<ElementRef<HTMLElement>>('stage');
  private canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('canvas');
  private box = viewChild<ElementRef<HTMLTextAreaElement>>('box');
  private root = viewChild.required<ElementRef<HTMLElement>>('root');
  private balloon = viewChild.required<ElementRef<HTMLElement>>('balloon');
  private shapeSvg = viewChild.required<ElementRef<SVGSVGElement>>('shapeSvg');
  private outline = viewChild.required<ElementRef<SVGPathElement>>('outline');
  private log = viewChild.required<ElementRef<HTMLElement>>('log');
  private sendBtn = viewChild.required<ElementRef<HTMLElement>>('sendBtn');
  private fx = viewChild.required<ElementRef<HTMLElement>>('fx');

  readonly fallback = signal(false);           // no WebGL: a drawn face instead of the 3D body
  readonly shown = signal('');                 // typewriter: the part of the reply on screen
  readonly draft = signal('');
  readonly moodLabel = computed(() => ({ idle: 'online', listening: 'listening', thinking: 'thinking', talking: 'speaking', happy: 'happy' })[this.c.mood()]);
  readonly modes = computed<{ key: Mode; label: string }[]>(() => [
    { key: 'chat', label: 'Chat' },
    { key: 'ask', label: 'Ask notes' },
  ]);
  readonly plans: { kind: PlanKind; label: string }[] = [
    { kind: 'daily', label: 'Today' }, { kind: 'evening', label: 'Check in' },
    { kind: 'weekly', label: 'Week' }, { kind: 'monthly', label: 'Month' },
  ];
  readonly placeholder = computed(() =>
    this.c.mode() === 'plan' ? 'Answer the coach, or /done to save' : this.c.mode() === 'ask' ? 'Ask your notes' : 'Say something');

  private character?: Character;
  // physics: balloon tilt, pop, tail tip, glass glare. Stiff enough to feel springy, damped enough to settle in ~0.6 s
  private rx = new Spring(0, 0, 120, 14);
  private ry = new Spring(0, 0, 120, 14);
  private pop = new Spring(1, 1, 260, 13);
  private tip = new Spring(0, 0, 90, 8);
  private gx = new Spring(0, 0, 50, 12);
  private sparks: Spark[] = [];
  private size = { w: 0, h: 0 };
  private side: 'down' | 'left' = 'down';
  private headY = 0;                    // split layout: where her head is, in balloon coordinates
  private loop = frameLoop(dt => this.frame(dt));
  private typer?: ReturnType<typeof setInterval>;
  private shownFor?: Line;

  constructor() {
    afterNextRender(() => { void this.mountCharacter(); this.mountBalloon(); });
    void this.c.greet();

    effect(() => {                                       // the body follows the mood
      const mood = this.c.mood();
      this.character?.setMood(mood);
    });
    effect(() => {                                       // listening while the user types
      const typing = this.draft().length > 0;
      untracked(() => {
        if (this.c.busy()) return;
        const m = this.c.mood();
        if (typing && m === 'idle') this.c.mood.set('listening');
        if (!typing && m === 'listening') this.c.mood.set('idle');
      });
    });
    effect(() => {                                       // new reply → type it out in the balloon, and the balloon pops
      const line = this.c.last();
      untracked(() => {
        if (line && this.shownFor && line !== this.shownFor) this.bump(1.7, (Math.random() - 0.5) * 260);
        this.typeOut(line);
      });
    });
    effect(() => {                                       // keep the newest words in view
      this.c.lines(); this.shown(); this.c.busy();
      requestAnimationFrame(() => { const el = this.log().nativeElement; el.scrollTop = el.scrollHeight; });   // after the DOM has the new text
    });
    this.destroyRef.onDestroy(() => { clearInterval(this.typer); this.character?.dispose(); this.loop.stop(); });
  }

  private async mountCharacter() {
    const { Character, webglAvailable } = await import('./character');
    if (!webglAvailable()) { this.fallback.set(true); return; }
    try {
      this.character = new Character(this.canvas().nativeElement, REDUCED);
    } catch {
      this.fallback.set(true);
      return;
    }
    this.character.setMood(this.c.mood());
    const stage = this.stage().nativeElement;
    let pending = 0;                                    // coalesce a drag's many resize events into one per frame
    const canvas = this.canvas().nativeElement;           // size from the canvas: in the split layout it is shorter than the box
    const size = () => { pending = 0; this.character?.resize(canvas.clientWidth, canvas.clientHeight); };
    const ro = new ResizeObserver(() => { if (!pending) pending = requestAnimationFrame(size); });
    ro.observe(canvas);
    size();
    // draw only while the panel is on screen and the tab is visible
    let onScreen = true;
    const sync = () => (onScreen && !document.hidden ? this.character?.start() : this.character?.stop());
    const io = new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; sync(); });
    io.observe(stage);
    document.addEventListener('visibilitychange', sync);
    const look = (e: PointerEvent) => this.character?.setPointer((e.clientX / innerWidth) * 2 - 1, (e.clientY / innerHeight) * 2 - 1);
    addEventListener('pointermove', look, { passive: true });
    sync();
    this.destroyRef.onDestroy(() => {
      ro.disconnect(); io.disconnect(); cancelAnimationFrame(pending);
      document.removeEventListener('visibilitychange', sync);
      removeEventListener('pointermove', look);
    });
  }

  private typeOut(line: Line | null) {
    clearInterval(this.typer);
    if (!line || line === this.shownFor) return;
    this.shownFor = line;
    if (REDUCED || line.role === 'error') { this.shown.set(line.text); this.c.doneTalking(); return; }
    const text = line.text;
    const step = Math.max(1, Math.ceil(text.length / 160));   // long replies type faster, never over ~4 s
    let i = 0;
    this.shown.set('');
    this.typer = setInterval(() => {
      i = Math.min(text.length, i + step);
      this.shown.set(text.slice(0, i));
      if (i >= text.length) { clearInterval(this.typer); this.c.doneTalking(); }
    }, 24);
  }

  /** Click the bubble: show the whole reply now. */
  skip() {
    const line = this.c.last();
    if (!line || this.shown() === line.text) return;
    clearInterval(this.typer);
    this.shown.set(line.text);
    this.c.doneTalking();
  }

  async send() {
    const text = this.draft();
    if (!text.trim()) return;
    this.throwSparks();
    this.bump(-1.3, 0);                                   // squash as the words go in
    this.draft.set('');
    await this.c.send(text);
    queueMicrotask(() => this.box()?.nativeElement.focus());
  }

  onInput(value: string) {
    this.draft.set(value);
    if (!REDUCED) { this.ry.kick((Math.random() - 0.5) * 14); this.loop.kick(); }   // each keystroke jiggles the glass a little
  }

  onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void this.send(); }
  }

  setMode(m: Mode) {
    if (this.c.mode() === 'plan') return;              // finish or save the planning chat first
    this.c.mode.set(m);
  }

  // ── balloon physics ──

  private mountBalloon() {
    const balloon = this.balloon().nativeElement;
    const root = this.root().nativeElement;
    const ro = new ResizeObserver(() => {
      this.size = { w: balloon.clientWidth, h: balloon.clientHeight };
      this.side = root.clientWidth >= SPLIT ? 'left' : 'down';
      const cv = this.canvas().nativeElement.getBoundingClientRect();
      this.headY = cv.top + cv.height * 0.32 - balloon.getBoundingClientRect().top;   // head ≈ upper third of her frame
      balloon.style.transformOrigin = this.side === 'left' ? `${-TAIL}px ${this.headY}px` : '';   // swing from the tail tip
      const svg = this.shapeSvg().nativeElement;
      svg.setAttribute('width', String(this.size.w));
      svg.setAttribute('height', String(this.size.h + TAIL));
      this.drawOutline();
    });
    ro.observe(balloon);
    ro.observe(root);
    ro.observe(this.stage().nativeElement);
    if (REDUCED) { this.destroyRef.onDestroy(() => ro.disconnect()); return; }

    const move = (e: PointerEvent) => {
      const r = this.root().nativeElement.getBoundingClientRect();
      const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
      const nx = clamp((e.clientX - (r.left + r.width / 2)) / (r.width / 2));
      const ny = clamp((e.clientY - (r.top + r.height / 2)) / (r.height / 2));
      this.ry.target = inside ? nx * 3.5 : 0;           // the glass leans toward the hand, only when it is near
      this.rx.target = inside ? -ny * 2.5 : 0;
      this.tip.target = this.side === 'left'
        ? clamp((e.clientY / innerHeight) * 2 - 1) * 12               // box on the left: the tail tip rides up and down
        : clamp((e.clientX / innerWidth) * 2 - 1) * 14;               // she turns her head; the tail follows
      this.gx.target = (e.clientX / innerWidth) * 2 - 1;
      this.loop.kick();
    };
    addEventListener('pointermove', move, { passive: true });
    this.destroyRef.onDestroy(() => { ro.disconnect(); removeEventListener('pointermove', move); });
  }

  private drawOutline() {
    const { w, h } = this.size;
    if (w < RADIUS * 2 + 32) return;
    this.outline().nativeElement.setAttribute('d', balloonPath(w, h, this.tip.x, this.side, this.headY));
  }

  /** Give the balloon a push: dv on its scale (pop or squash), dt on the tail tip. */
  private bump(dv: number, dt: number) {
    if (REDUCED) return;
    this.pop.kick(dv);
    this.tip.kick(dt);
    this.loop.kick();
  }

  private frame(dt: number): boolean {
    const root = this.root().nativeElement.style;
    root.setProperty('--rx', `${this.rx.step(dt).toFixed(3)}deg`);
    root.setProperty('--ry', `${this.ry.step(dt).toFixed(3)}deg`);
    root.setProperty('--s', this.pop.step(dt).toFixed(4));
    root.setProperty('--gx', this.gx.step(dt).toFixed(4));
    const tipMoving = !this.tip.resting;
    this.tip.step(dt);
    if (tipMoving) this.drawOutline();

    // sparks: plain ballistics with air drag, fading as they fall
    const g = 1100, drag = 1.6;
    this.sparks = this.sparks.filter(p => {
      p.age += dt;
      if (p.age >= p.life) { p.el.remove(); return false; }
      p.vx -= p.vx * drag * dt;
      p.vy += (g - p.vy * drag) * dt;
      p.x += p.vx * dt; p.y += p.vy * dt;
      const k = 1 - p.age / p.life;
      p.el.style.transform = `translate3d(${p.x.toFixed(1)}px, ${p.y.toFixed(1)}px, 0) scale(${(0.4 + 0.6 * k).toFixed(3)})`;
      p.el.style.opacity = k.toFixed(3);
      return true;
    });

    const springs = [this.rx, this.ry, this.pop, this.tip, this.gx];
    return this.sparks.length > 0 || springs.some(sp => !sp.resting);
  }

  private throwSparks() {
    if (REDUCED) return;
    const root = this.root().nativeElement.getBoundingClientRect();
    const b = this.sendBtn().nativeElement.getBoundingClientRect();
    const x0 = b.left + b.width / 2 - root.left, y0 = b.top + b.height / 2 - root.top;
    const layer = this.fx().nativeElement;
    for (let i = 0; i < 18; i++) {
      const el = document.createElement('i');
      el.className = 'spark';
      el.style.setProperty('--c', SPARK_COLORS[i % SPARK_COLORS.length]);
      layer.appendChild(el);
      const a = -Math.PI / 2 + (Math.random() - 0.5) * 1.9;     // a fan aimed up into the balloon
      const speed = 320 + Math.random() * 380;
      this.sparks.push({ el, x: x0, y: y0, vx: Math.cos(a) * speed - 120, vy: Math.sin(a) * speed, age: 0, life: 0.7 + Math.random() * 0.45 });
    }
    this.loop.kick();
  }
}
