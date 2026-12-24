import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, errorText } from '../../core/api';
import { Companion } from '../../core/companion';
import { Briefing, BoardTask, Overview, PlanItem, PlanKind } from '../../core/models';
import { Session } from '../../core/session';
import { Icon } from '../../shared/icon';

type Alert = { kind: 'success' | 'error'; text: string } | null;

/** Home: the planning board (today, this week, this month). The companion on the right fills it by talking. */
@Component({
  selector: 'app-workspace',
  imports: [FormsModule, RouterLink, Icon],
  templateUrl: './workspace.html',
  styleUrl: './workspace.css',
})
export class Workspace {
  private api = inject(Api);
  readonly session = inject(Session);
  readonly companion = inject(Companion);
  readonly board = signal<Overview | null>(null);
  readonly demoBriefing = signal<Briefing | null>(null);
  readonly failed = signal(false);
  readonly alert = signal<Alert>(null);
  readonly busy = signal(false);
  taskTitle = ''; taskMinutes = 30; taskTime = '';
  weekTitle = ''; monthTitle = '';

  readonly todayLabel = computed(() => {
    const d = this.board()?.date;
    return d ? new Date(d + 'T00:00').toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' }) : '';
  });
  readonly todayTasks = computed(() => [...(this.board()?.today.tasks ?? [])].sort(byStart));
  readonly todayDone = computed(() => this.todayTasks().filter(t => t.status === 'done').length);
  readonly weekOpen = computed(() => (this.board()?.week.items ?? []).filter(i => i.status !== 'dropped'));
  readonly monthOpen = computed(() => (this.board()?.month.items ?? []).filter(i => i.status !== 'dropped'));

  constructor() {
    effect(() => {
      this.companion.boardVersion();                 // the coach saved a plan → reload
      untracked(() => void this.load());
    });
  }

  async load() {
    const me = await this.session.load();
    if (me?.role === 'demo') {
      this.demoBriefing.set(await this.api.get<Briefing>('/api/briefing').catch(() => null));
      return;
    }
    try { this.board.set(await this.api.get<Overview>('/api/planner/overview')); this.failed.set(false); }
    catch { this.failed.set(true); }
  }

  plan(kind: PlanKind) { void this.companion.startPlanning(kind); }

  time(t: BoardTask): string { return t.start_at ? t.start_at.slice(11, 16) : ''; }

  private async act(work: () => Promise<unknown>, ok?: string) {
    this.busy.set(true);
    try { await work(); if (ok) this.alert.set({ kind: 'success', text: ok }); await this.load(); }
    catch (e) { this.alert.set({ kind: 'error', text: errorText(e) }); }
    this.busy.set(false);
  }

  addTask() {
    const title = this.taskTitle.trim();
    if (!title) return;
    const day = this.board()?.date ?? new Date().toISOString().slice(0, 10);
    const now = new Date();
    const hhmm = this.taskTime || `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
    const minutes = Math.min(480, Math.max(5, Math.round(this.taskMinutes || 30)));
    void this.act(async () => {
      await this.api.post('/api/tasks', { title, est_minutes: minutes, start_at: `${day}T${hhmm}:00` });
      this.taskTitle = ''; this.taskTime = ''; this.taskMinutes = 30;
    });
  }

  taskAction(t: BoardTask) {
    const action = t.status === 'running' ? 'done' : 'start';
    void this.act(() => this.api.post(`/api/tasks/${t.id}/${action}`), `${action === 'done' ? 'Done' : 'Started'}: ${t.title}.`);
  }

  finishTask(t: BoardTask) { void this.act(() => this.api.post(`/api/tasks/${t.id}/done`), `Done: ${t.title}.`); }

  removeTask(t: BoardTask) { void this.act(() => this.api.delete(`/api/tasks/${t.id}`), `Removed: ${t.title}.`); }

  addItem(level: 'week' | 'month') {
    const title = (level === 'week' ? this.weekTitle : this.monthTitle).trim();
    if (!title) return;
    void this.act(async () => {
      const r = await this.api.post<{ duplicate?: boolean }>('/api/planner/items', { level, title });
      if (r.duplicate) this.alert.set({ kind: 'error', text: `"${title}" is already on the list.` });
      if (level === 'week') this.weekTitle = ''; else this.monthTitle = '';
    });
  }

  toggle(i: PlanItem) {
    void this.act(() => this.api.post(`/api/planner/items/${i.id}/status`, { status: i.status === 'done' ? 'open' : 'done' }));
  }

  removeItem(i: PlanItem) { void this.act(() => this.api.delete(`/api/planner/items/${i.id}`), `Removed: ${i.title}.`); }

  late(status: string) { return status === 'behind' || status === 'overdue'; }
}

function byStart(a: BoardTask, b: BoardTask) {
  return (a.start_at ?? '').localeCompare(b.start_at ?? '') || a.id - b.id;
}
