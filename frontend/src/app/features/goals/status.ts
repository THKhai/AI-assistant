import { Component, inject, OnInit, signal } from '@angular/core';
import { Api, errorText } from '../../core/api';
import { Reply } from '../../core/models';
import { RichTextPipe } from '../../shared/rich-text.pipe';

/** Planner week summary (same text the Telegram /status command sends). */
@Component({
  selector: 'app-status',
  imports: [RichTextPipe],
  template: `
    <div class="page"><div class="page-inner">
      <header class="page-header"><h1 class="headline">Status</h1><p>This week's plans and check-ins.</p></header>
      <div class="card report" [innerHTML]="text() | richText"></div>
    </div></div>`,
  styles: `.report { white-space: pre-wrap; line-height: 1.7; }`,
})
export class Status implements OnInit {
  private api = inject(Api);
  readonly text = signal('Loading…');
  async ngOnInit() {
    try { this.text.set((await this.api.get<Reply>('/api/status')).message ?? 'No status yet.'); }
    catch (e) { this.text.set(errorText(e)); }
  }
}
