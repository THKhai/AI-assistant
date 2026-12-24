import { Component, ElementRef, inject, signal, viewChild } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { Api, errorText } from '../../core/api';
import { AskResult, Reply, Source } from '../../core/models';
import { Session } from '../../core/session';
import { Icon } from '../../shared/icon';
import { citedNumbers, RichTextPipe } from '../../shared/rich-text.pipe';

type Mode = 'ask' | 'chat';
interface Message { role: 'user' | 'assistant' | 'error'; text: string; sources?: Source[]; }

const INTRO: Record<Mode, { title: string; text: (demo: boolean) => string }> = {
  ask: { title: 'What do you want to remember?', text: demo => demo
    ? 'Ask about the sample notes. Every answer points to the note it came from.'
    : 'Ask in your own words. Every answer points to the note it came from, and says so when your notes do not cover it.' },
  chat: { title: 'Free chat', text: () => 'Talk through anything. This chat does not search your notes.' },
};

/** Full-page chat for two backends: notes Q&A (/api/ask) and free chat (/api/chat). Planning lives in the companion. */
@Component({
  selector: 'app-conversation',
  imports: [Icon, RichTextPipe],
  templateUrl: './conversation.html',
  styleUrl: './conversation.css',
})
export class Conversation {
  private api = inject(Api);
  private route = inject(ActivatedRoute);
  readonly session = inject(Session);
  readonly mode: Mode = this.route.snapshot.data['mode'];
  readonly intro = INTRO[this.mode];
  readonly messages = signal<Message[]>([]);
  readonly busy = signal(false);
  readonly draft = signal('');
  private chatSession = crypto.randomUUID();
  private scroller = viewChild<ElementRef<HTMLElement>>('scroller');
  private inputBox = viewChild<ElementRef<HTMLTextAreaElement>>('box');

  private push(m: Message) {
    this.messages.update(list => [...list, m]);
    queueMicrotask(() => { const el = this.scroller()?.nativeElement; if (el) el.scrollTop = el.scrollHeight; });
  }

  async send() {
    const text = this.draft().trim();
    if (!text || this.busy()) return;
    this.draft.set(''); this.push({ role: 'user', text }); this.busy.set(true);
    try {
      if (this.mode === 'ask') {
        const r = await this.api.post<AskResult>('/api/ask', { question: text });
        const cited = citedNumbers(r.answer);
        this.push({ role: 'assistant', text: r.answer, sources: cited.size ? r.sources.filter(s => cited.has(s.n)) : r.sources });
      } else {
        const r = await this.api.post<Reply>('/api/chat', { message: text, session_id: this.chatSession });
        this.push({ role: r.error ? 'error' : 'assistant', text: r.message ?? 'No reply.' });
      }
    } catch (e) { this.push({ role: 'error', text: errorText(e) }); }
    this.busy.set(false);
    queueMicrotask(() => this.inputBox()?.nativeElement.focus());
  }

  onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void this.send(); }
  }
}
