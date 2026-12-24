import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Session } from '../../core/session';
import { Icon } from '../../shared/icon';

interface Shortcut { path: string; icon: string; label: string; hint: string; }

@Component({
  selector: 'app-home',
  imports: [RouterLink, Icon],
  template: `
    <div class="page home">
      <section class="page-inner welcome">
        <h1 class="headline">Good to see you, {{ session.me()?.username ?? 'there' }}.</h1>
        <p>{{ session.isDemo()
          ? 'This demo has sample notes and goals, reset every night. Ask the notes something, or check the goals.'
          : 'Ask your notes, review what is due, or plan the day.' }}</p>
        <div class="chips">
          @for (s of shortcuts(); track s.path) {
            <a class="chip" [routerLink]="s.path"><app-icon [name]="s.icon" /><span>{{ s.label }}<small>{{ s.hint }}</small></span></a>
          }
        </div>
      </section>
    </div>`,
  styles: `
    .home { display: flex; flex-direction: column; }
    .welcome { margin-block: auto; width: 100%; }
    .headline { font-size: clamp(34px, 5vw, 48px); margin-bottom: 12px; }
    p { color: var(--graphite); font-size: 16px; max-width: 52ch; margin-bottom: 28px; }
    .chips { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); border-top: 1px solid var(--rule); }
    .chip {
      display: flex; gap: 12px; align-items: flex-start; padding: 16px 12px 16px 2px;
      border-bottom: 1px solid var(--rule); color: var(--paper); text-decoration: none; font-weight: 500; font-size: 14.5px; line-height: 1.35;
    }
    .chip app-icon { color: var(--marker); margin-top: 1px; }
    .chip small { display: block; margin-top: 3px; font-weight: 400; color: var(--pencil); font-size: 13px; }
    .chip:hover small { color: var(--graphite); }
  `,
})
export class Home {
  readonly session = inject(Session);
  readonly shortcuts = computed<Shortcut[]>(() => {
    if (this.session.isDemo()) return [
      { path: '/ask', icon: 'travel_explore', label: 'Ask the sample notes', hint: 'Answers cite the note they came from' },
      { path: '/goals', icon: 'checklist', label: 'Am I on track?', hint: 'Goals against their deadlines' },
    ];
    const base: Shortcut[] = [
      { path: '/ask', icon: 'travel_explore', label: 'Ask my notes', hint: 'Answers cite the note they came from' },
      { path: '/recall', icon: 'style', label: 'Review cards', hint: 'A few minutes, spaced over days' },
      { path: '/notes', icon: 'edit_note', label: 'Save a note', hint: 'Paste something worth keeping' },
    ];
    return this.session.isAdmin() ? [...base, { path: '/plan/daily', icon: 'today', label: 'Plan my day', hint: 'A short planning chat' }] : base;
  });
}
