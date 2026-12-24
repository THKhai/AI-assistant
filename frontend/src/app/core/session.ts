import { computed, inject, Injectable, signal } from '@angular/core';
import { CanMatchFn } from '@angular/router';
import { Api } from './api';
import { Card, Me } from './models';

/** Who is signed in, plus app-wide counters the shell shows (due cards). */
@Injectable({ providedIn: 'root' })
export class Session {
  private api = inject(Api);
  readonly me = signal<Me | null>(null);
  readonly role = computed(() => this.me()?.role ?? 'member');
  readonly isAdmin = computed(() => this.role() === 'admin');
  readonly isDemo = computed(() => this.role() === 'demo');
  readonly dueCount = signal(0);
  private loading?: Promise<Me | null>;

  load(): Promise<Me | null> {
    this.loading ??= this.api.get<Me>('/api/me').then(me => {
      this.me.set(me);
      if (me.role !== 'demo') void this.refreshDue();
      return me;
    }).catch(() => null);
    return this.loading;
  }

  async refreshDue(): Promise<Card[]> {
    const cards = await this.api.get<Card[]>('/api/cards?status=active').catch(() => [] as Card[]);
    this.dueCount.set(dueNow(cards).length);
    return cards;
  }
}

/** Cards whose due time (naive UTC from the API) has passed. */
export function dueNow(cards: Card[], now = Date.now()): Card[] {
  return cards.filter(c => c.due_at && Date.parse(c.due_at + 'Z') <= now);
}

/** Route guard factory: hide routes from roles that cannot use them (the API enforces it too). */
export function allowRoles(...roles: Me['role'][]): CanMatchFn {
  return async () => {
    const me = await inject(Session).load();
    return !!me && roles.includes(me.role);
  };
}
