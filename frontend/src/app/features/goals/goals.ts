import { Component, inject, OnInit, signal } from '@angular/core';
import { Api, errorText } from '../../core/api';
import { Briefing, GoalPace, Task } from '../../core/models';
import { Session } from '../../core/session';

const PACE_LABEL: Record<string, string> = { done: 'done', on_track: 'on track', behind: 'behind', overdue: 'overdue' };

@Component({
  selector: 'app-goals',
  templateUrl: './goals.html',
  styles: `
    .pace { width: 120px; height: 4px; border-radius: 2px; background: var(--rule); overflow: hidden; }
    .pace > i { display: block; height: 100%; background: var(--sage); border-radius: 2px; }
    .pace.behind > i { background: var(--coral); }
    @media (max-width: 760px) { .pace { width: 80px; } }
  `,
})
export class Goals implements OnInit {
  private api = inject(Api);
  readonly session = inject(Session);
  readonly briefing = signal<Briefing | null>(null);
  readonly failed = signal(false);
  readonly alert = signal<{ kind: 'success' | 'error'; text: string } | null>(null);
  readonly label = (g: GoalPace) => PACE_LABEL[g.status] ?? g.status;
  readonly late = (g: GoalPace) => g.status === 'behind' || g.status === 'overdue';
  readonly pct = (g: GoalPace) => (g.total_units ? Math.round((100 * g.units_done) / g.total_units) : 0);

  ngOnInit() { void this.load(); }

  async load() {
    try { this.briefing.set(await this.api.get<Briefing>('/api/briefing')); }
    catch { this.failed.set(true); }
  }

  async act(t: Task) {
    const action = t.status === 'running' ? 'done' : 'start';
    try {
      const saved = await this.api.post<Task>(`/api/tasks/${t.id}/${action}`);
      this.alert.set({ kind: 'success', text: `${action === 'done' ? 'Done' : 'Started'}: ${saved.title}.` });
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e) }); }
    await this.load();
  }
}
