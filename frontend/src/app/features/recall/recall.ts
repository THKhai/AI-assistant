import { Component, ElementRef, inject, OnInit, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, errorText } from '../../core/api';
import { Card, Grade } from '../../core/models';
import { dueNow, Session } from '../../core/session';
import { days, GRADES, nextInterval } from './sm2';

type Alert = { kind: 'success' | 'error'; text: string } | null;
interface Draft { card: Card; question: string; answer: string; }

@Component({
  selector: 'app-recall',
  imports: [FormsModule, RouterLink],
  templateUrl: './recall.html',
  styleUrl: './recall.css',
})
export class Recall implements OnInit {
  private api = inject(Api);
  private session = inject(Session);
  readonly grades = GRADES;
  readonly days = days;
  readonly nextInterval = nextInterval;
  readonly due = signal<Card[]>([]);
  readonly scheduled = signal(0);
  readonly drafts = signal<Draft[]>([]);
  readonly flipped = signal(false);
  readonly alert = signal<Alert>(null);
  readonly loaded = signal(false);
  private firstGrade = viewChild<ElementRef<HTMLButtonElement>>('firstGrade');

  async ngOnInit() {
    const active = await this.session.refreshDue();
    this.scheduled.set(active.length);
    this.due.set(dueNow(active));
    const drafts = await this.api.get<Card[]>('/api/cards?status=draft').catch(() => [] as Card[]);
    this.drafts.set(drafts.map(card => ({ card, question: card.question, answer: card.answer })));
    this.loaded.set(true);
  }

  flip() {
    if (this.flipped()) return;
    this.flipped.set(true);
    setTimeout(() => this.firstGrade()?.nativeElement.focus());
  }

  async grade(card: Card, grade: Grade) {
    try {
      const saved = await this.api.post<Card>(`/api/cards/${card.id}/grade`, { grade });
      this.alert.set({ kind: 'success', text: `Next time: in ${days(saved.interval_days)}.` });
      this.due.update(list => list.slice(1));
      this.session.dueCount.set(this.due().length);
      this.flipped.set(false);
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e, 'The grade was not saved. Try again.') }); }
  }

  async keep(d: Draft) {
    try {
      await this.api.post(`/api/cards/${d.card.id}/approve`, { question: d.question.trim() || null, answer: d.answer.trim() || null });
      this.drafts.update(list => list.filter(x => x !== d));
      this.scheduled.update(n => n + 1);
      this.alert.set({ kind: 'success', text: 'Card kept. It will be asked for the first time in about an hour.' });
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e) }); }
  }

  async discard(d: Draft) {
    try {
      await this.api.post(`/api/cards/${d.card.id}/suspend`);
      this.drafts.update(list => list.filter(x => x !== d));
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e) }); }
  }
}
