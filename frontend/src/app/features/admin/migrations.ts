import { Component, inject, signal } from '@angular/core';
import { Api, errorText } from '../../core/api';
import { Reply } from '../../core/models';

@Component({
  selector: 'app-migrations',
  template: `
    <div class="page"><div class="page-inner">
      <header class="page-header"><h1 class="headline">Run migrations</h1><p>Apply any new files in data/migrations to the database. Safe to run twice.</p></header>
      <button class="btn btn-primary" type="button" (click)="run()" [disabled]="busy()">{{ busy() ? 'Running…' : 'Run migrations' }}</button>
      @if (result(); as r) { <div class="alert show" [class.success]="!r.error" [class.error]="r.error" role="status" style="margin-top:20px">{{ r.text }}</div> }
    </div></div>`,
})
export class Migrations {
  private api = inject(Api);
  readonly busy = signal(false);
  readonly result = signal<{ text: string; error: boolean } | null>(null);
  async run() {
    this.busy.set(true);
    try { const r = await this.api.post<Reply>('/api/gendb'); this.result.set({ text: r.message ?? 'Done.', error: !!r.error }); }
    catch (e) { this.result.set({ text: errorText(e), error: true }); }
    this.busy.set(false);
  }
}
