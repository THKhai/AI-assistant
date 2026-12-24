import { afterNextRender, Component, computed, DestroyRef, effect, ElementRef, inject, signal, untracked, viewChild } from '@angular/core';
import { Companion, Line, Mode } from '../../core/companion';
import { PlanKind } from '../../core/models';
import { Session } from '../../core/session';
import { Icon } from '../../shared/icon';
import { RichTextPipe } from '../../shared/rich-text.pipe';
import type { Character } from './character';

const REDUCED = typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;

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
  private bubbleEl = viewChild<ElementRef<HTMLElement>>('bubble');

  readonly fallback = signal(false);           // no WebGL: a drawn face instead of the 3D body
  readonly shown = signal('');                 // typewriter: the part of the reply on screen
  readonly historyOpen = signal(false);
  readonly draft = signal('');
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
  private typer?: ReturnType<typeof setInterval>;
  private shownFor?: Line;

  constructor() {
    afterNextRender(() => void this.mountCharacter());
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
    effect(() => {                                       // new reply → type it out in the bubble
      const line = this.c.last();
      untracked(() => this.typeOut(line));
    });
    this.destroyRef.onDestroy(() => { clearInterval(this.typer); this.character?.dispose(); });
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
    const size = () => this.character?.resize(stage.clientWidth, stage.clientHeight);
    const ro = new ResizeObserver(size);
    ro.observe(stage);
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
      ro.disconnect(); io.disconnect();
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
      const el = this.bubbleEl()?.nativeElement;
      if (el) el.scrollTop = el.scrollHeight;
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
    this.draft.set('');
    await this.c.send(text);
    queueMicrotask(() => this.box()?.nativeElement.focus());
  }

  onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void this.send(); }
  }

  setMode(m: Mode) {
    if (this.c.mode() === 'plan') return;              // finish or save the planning chat first
    this.c.mode.set(m);
  }
}
