import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, errorText } from '../../core/api';
import { Card, IngestResult, Note } from '../../core/models';
import { Icon } from '../../shared/icon';

type Alert = { kind: 'success' | 'error'; text: string } | null;

@Component({
  selector: 'app-notes',
  imports: [FormsModule, RouterLink, Icon],
  templateUrl: './notes.html',
  styleUrl: './notes.css',
})
export class Notes implements OnInit {
  private api = inject(Api);
  readonly notes = signal<Note[] | null>(null);
  readonly loadError = signal(false);
  readonly alert = signal<Alert>(null);
  readonly saving = signal(false);
  readonly writing = signal<number | null>(null);
  title = ''; text = ''; tags = '';

  ngOnInit() { void this.load(); }

  async load() {
    try { this.notes.set(await this.api.get<Note[]>('/api/notes')); this.loadError.set(false); }
    catch { this.loadError.set(true); }
  }

  tagList(raw: string | null): string[] {
    if (!raw) return [];
    try { return (JSON.parse(raw) as string[]).map(String); } catch { return raw.split(',').map(t => t.trim()).filter(Boolean); }
  }

  /** "2026-12-24, #docker #ops, 3 cards" */
  meta(n: Note): string {
    const tags = this.tagList(n.tags).map(t => '#' + t).join(' ');
    return [n.created_at.slice(0, 10), tags, n.cards ? `${n.cards} card${n.cards > 1 ? 's' : ''}` : ''].filter(Boolean).join(', ');
  }

  async save() {
    const title = this.title.trim(), text = this.text.trim();
    if (!title || !text) return;
    this.saving.set(true);
    try {
      const tags = this.tags.split(',').map(t => t.trim()).filter(Boolean);
      const r = await this.api.post<IngestResult>('/api/notes', { title, text, tags });
      this.alert.set({ kind: 'success', text: r.duplicate
        ? 'You already saved this text. Nothing changed.'
        : `Saved. ${r.chunks} passage${r.chunks > 1 ? 's' : ''} ready to search.` });
      if (!r.duplicate) { this.title = ''; this.text = ''; this.tags = ''; }
      await this.load();
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e, 'The note was not saved. Try again.') }); }
    this.saving.set(false);
  }

  async makeCards(note: Note) {
    this.writing.set(note.id);
    try {
      const cards = await this.api.post<Card[]>(`/api/notes/${note.id}/cards`, { max_cards: 5 });
      this.alert.set(cards.length
        ? { kind: 'success', text: `${cards.length} draft card${cards.length > 1 ? 's' : ''} written. Check them in Recall before they are asked.` }
        : { kind: 'error', text: 'No card could be written from this note.' });
      await this.load();
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e, 'Could not write cards. Try again.') }); }
    this.writing.set(null);
  }
}
