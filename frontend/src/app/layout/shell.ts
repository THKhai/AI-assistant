import { afterNextRender, Component, computed, DestroyRef, ElementRef, inject, signal } from '@angular/core';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Title } from '@angular/platform-browser';
import { filter } from 'rxjs';
import { Session } from '../core/session';
import { Icon } from '../shared/icon';
import { CompanionPanel } from './companion/companion';
import { navFor } from './nav';
import { frameLoop, Spring } from '../shared/spring';

const PANE_MIN = 392, PANE_DEFAULT = 680, MAIN_MIN = 676;   // MAIN_MIN = sidebar 236 + room for the page 440 (also in shell.css)

@Component({
  selector: 'app-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Icon, CompanionPanel],
  templateUrl: './shell.html',
  styleUrl: './shell.css',
})
export class Shell {
  private router = inject(Router);
  private title = inject(Title);
  readonly session = inject(Session);
  private host = inject(ElementRef);
  private destroyRef = inject(DestroyRef);
  readonly groups = computed(() => navFor(this.session.role()));
  readonly menuOpen = signal(false);
  readonly companionOpen = signal(false);   // narrow screens: the companion is a sheet
  readonly paneW = signal(Math.max(PANE_MIN, Number(localStorage.getItem('pane-w')) || PANE_DEFAULT));   // wide screens: drag its left edge
  readonly pageTitle = signal('Home');
  readonly pageIcon = signal('auto_stories');

  constructor() {
    void this.session.load();
    this.router.events.pipe(filter(e => e instanceof NavigationEnd)).subscribe(() => {
      this.menuOpen.set(false);
      const url = this.router.url.split(/[?#]/)[0];
      const item = this.groups().flatMap(g => g.items).find(i => (i.path === '/' ? url === '/' : url.startsWith(i.path)));
      this.pageTitle.set(item?.label ?? 'Home');
      this.pageIcon.set(item?.icon ?? 'auto_stories');
      this.title.setTitle(`${item?.label ?? 'Home'} · Assistant`);
    });
    afterNextRender(() => this.driftGlows());
  }

  /** The room's glows lean away from the pointer on soft springs: the page feels deep, not flat. */
  private driftGlows() {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const el = this.host.nativeElement as HTMLElement;
    const mx = new Spring(0, 0, 40, 11), my = new Spring(0, 0, 40, 11);
    const loop = frameLoop(dt => {
      el.style.setProperty('--mx', mx.step(dt).toFixed(4));
      el.style.setProperty('--my', my.step(dt).toFixed(4));
      return !(mx.resting && my.resting);
    });
    const move = (e: PointerEvent) => { mx.target = (e.clientX / innerWidth) * 2 - 1; my.target = (e.clientY / innerHeight) * 2 - 1; loop.kick(); };
    addEventListener('pointermove', move, { passive: true });
    this.destroyRef.onDestroy(() => { removeEventListener('pointermove', move); loop.stop(); });
  }

  // ── assistant panel width: grows to the left, the page keeps at least MAIN_MIN ──

  startResize(e: PointerEvent) {
    if (e.button !== 0) return;
    e.preventDefault();                                   // no text selection while dragging
    const grip = e.currentTarget as HTMLElement;
    grip.setPointerCapture(e.pointerId);
    const x0 = e.clientX, w0 = this.paneW();
    const move = (ev: PointerEvent) => this.setPane(w0 + (x0 - ev.clientX));   // dragging left widens
    const up = () => { grip.removeEventListener('pointermove', move); grip.removeEventListener('pointerup', up); this.savePane(); };
    grip.addEventListener('pointermove', move);
    grip.addEventListener('pointerup', up);
  }

  nudgePane(e: KeyboardEvent) {
    const step = e.key === 'ArrowLeft' ? 32 : e.key === 'ArrowRight' ? -32 : 0;
    if (!step) return;
    e.preventDefault();
    this.setPane(this.paneW() + step);
    this.savePane();
  }

  paneMax() { return Math.max(PANE_MIN, document.documentElement.clientWidth - MAIN_MIN); }   // clientWidth: no scrollbar

  /** On sign-out, drop the saved chat ids so the next person on this browser starts clean. */
  forgetChats() {
    Object.keys(localStorage).filter(k => k.startsWith('thurday-chat:')).forEach(k => localStorage.removeItem(k));
  }

  resetPane() { this.paneW.set(PANE_DEFAULT); localStorage.removeItem('pane-w'); }   // CSS min() still fits it to the window

  private setPane(w: number) {
    this.paneW.set(Math.round(Math.min(this.paneMax(), Math.max(PANE_MIN, w))));
  }

  private savePane() { localStorage.setItem('pane-w', String(this.paneW())); }
}
