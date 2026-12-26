import { computed, inject, Injectable, signal } from '@angular/core';
import { Api, errorText } from './api';
import { AskResult, Overview, PlanKind, PlanReply, Reply, Source } from './models';
import { dueNow, Session } from './session';
import { citedNumbers } from '../shared/rich-text.pipe';

export type Mood = 'idle' | 'listening' | 'thinking' | 'talking' | 'happy';
export type Mode = 'chat' | 'ask' | 'plan';
export interface Line { role: 'user' | 'assistant' | 'error'; text: string; sources?: Source[]; }

const KIND_LABEL: Record<PlanKind, string> = { daily: 'Planning today', evening: 'Evening check-in', weekly: 'Planning the week', monthly: 'Planning the month' };

/** The assistant's voice: one conversation shared by the character, the speech bubble and every page. */
@Injectable({ providedIn: 'root' })
export class Companion {
  private api = inject(Api);
  private session = inject(Session);

  readonly lines = signal<Line[]>([]);
  readonly mode = signal<Mode>('chat');
  readonly planKind = signal<PlanKind | null>(null);
  readonly busy = signal(false);
  readonly mood = signal<Mood>('idle');
  readonly boardVersion = signal(0);          // bumps when a plan is saved: the workspace reloads
  readonly typing = signal(false);            // the user is typing: the character listens
  readonly last = computed(() => [...this.lines()].reverse().find(l => l.role !== 'user') ?? null);
  readonly planLabel = computed(() => (this.planKind() ? KIND_LABEL[this.planKind()!] : ''));
  private chatId: string = crypto.randomUUID();     // replaced by the saved one once we know who is signed in
  private greeted = false;
  private happyTimer?: ReturnType<typeof setTimeout>;

  /** Morning brief built from data already on hand: no LLM call, so it costs nothing and never waits. */
  async greet(): Promise<void> {
    if (this.greeted) return;
    this.greeted = true;
    const me = await this.session.load();
    if (!me) return;
    const resumed = await this.restoreChat(me.username);   // picking up an earlier chat: no greeting after it
    const hour = new Date().getHours();
    const hello = hour < 11 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
    if (me.role === 'demo') {
      if (resumed) return;
      this.say(`${hello}! I'm Thurday, your assistant. Ask me about the sample notes, or just chat.`);
      return;
    }
    try {
      const [o, cards] = await Promise.all([this.api.get<Overview>('/api/planner/overview'), this.session.refreshDue()]);
      if (o.session) {                         // a planning chat is still open (maybe started on Telegram)
        this.mode.set('plan');
        this.planKind.set(o.session.kind);
        this.lines.set(o.session.history.map(h => ({ role: h.role, text: h.content })));
        this.mood.set('talking');
        return;
      }
      if (resumed) return;
      const open = o.today.tasks.filter(t => t.status !== 'done');
      const due = dueNow(cards).length;
      const parts = [
        open.length ? `${open.length} task${open.length > 1 ? 's' : ''} left today` : o.today.tasks.length ? 'everything on today\'s list done' : 'nothing planned for today yet',
        due ? `${due} card${due > 1 ? 's' : ''} to review` : '',
        o.goals.some(g => g.status === 'behind' || g.status === 'overdue') ? 'one goal is falling behind' : '',
      ].filter(Boolean);
      const tip = open.length ? '' : ' Want to plan the day together?';
      this.say(`${hello}, ${me.username}. You have ${parts.join(', ')}.${tip}`);
    } catch {
      this.say(`${hello}, ${me.username}. What shall we work on?`);
    }
  }

  /** One chat per user per browser: reload keeps the conversation, another account gets its own. */
  private async restoreChat(username: string): Promise<boolean> {
    const key = `thurday-chat:${username}`;
    const saved = localStorage.getItem(key);
    if (saved) this.chatId = saved; else localStorage.setItem(key, this.chatId);
    try {
      const turns = await this.api.get<{ role: 'user' | 'assistant'; content: string }[]>(`/api/chat/history?session_id=${encodeURIComponent(this.chatId)}`);
      if (turns.length) this.lines.set(turns.map(t => ({ role: t.role, text: t.content })));
      return turns.length > 0;
    } catch { return false; /* no history is fine: start fresh */ }
  }

  private say(text: string, extra: Partial<Line> = {}) {
    this.lines.update(l => [...l, { role: 'assistant', text, ...extra }]);
    this.mood.set('talking');
  }

  /** Called by the bubble when its typewriter finishes. */
  doneTalking() {
    if (this.mood() === 'talking') this.mood.set('idle');
  }

  private celebrate() {
    this.mood.set('happy');
    clearTimeout(this.happyTimer);
    this.happyTimer = setTimeout(() => this.mood() === 'happy' && this.mood.set('idle'), 2200);
  }

  async startPlanning(kind: PlanKind) {
    if (this.busy()) return;
    this.mode.set('plan');
    this.planKind.set(kind);
    this.lines.set([]);
    await this.run(async () => {
      const r = await this.api.post<PlanReply>('/api/planner/start', { kind });
      this.say(r.message);
    });
  }

  async finishPlanning() {
    await this.run(async () => this.afterPlan(await this.api.post<PlanReply>('/api/planner/done')));
  }

  private afterPlan(r: PlanReply) {
    this.mode.set('chat');
    this.planKind.set(null);
    this.say(r.message);
    if (r.saved) { this.boardVersion.update(v => v + 1); this.celebrate(); }
  }

  async send(text: string) {
    text = text.trim();
    if (!text || this.busy()) return;
    this.lines.update(l => [...l, { role: 'user', text }]);
    await this.run(async () => {
      const mode = this.mode();
      if (mode === 'plan') {
        const r = await this.api.post<PlanReply>('/api/planner/reply', { text });
        if (r.saved !== undefined) this.afterPlan(r);
        else { if (!r.kind) { this.mode.set('chat'); this.planKind.set(null); } this.say(r.message); }
      } else if (mode === 'ask') {
        const r = await this.api.post<AskResult>('/api/ask', { question: text });
        const cited = citedNumbers(r.answer);
        this.say(r.answer, { sources: cited.size ? r.sources.filter(s => cited.has(s.n)) : r.sources });
      } else {
        const r = await this.api.post<Reply>('/api/chat', { message: text, session_id: this.chatId });
        if (r.error) this.fail(r.message ?? 'No reply.'); else this.say(r.message ?? 'No reply.');
      }
    });
  }

  private fail(text: string) {
    this.lines.update(l => [...l, { role: 'error', text }]);
    this.mood.set('idle');
  }

  private async run(work: () => Promise<void>) {
    this.busy.set(true);
    this.mood.set('thinking');
    try { await work(); } catch (e) { this.fail(errorText(e)); }
    this.busy.set(false);
  }
}
