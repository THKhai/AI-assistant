import { Pipe, PipeTransform } from '@angular/core';

const esc = (s: string) => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!));

/** Assistant text → safe HTML: Telegram `*bold*` / `**bold**` become <strong>, `_italic_` <em>, `[n]` becomes a citation chip. */
@Pipe({ name: 'richText' })
export class RichTextPipe implements PipeTransform {
  transform(text: string | null | undefined): string {
    return esc(text ?? '')
      .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')                      // LLM-style **bold**
      .replace(/\*([^*\n]+)\*/g, '<strong>$1</strong>')
      .replace(/(^|[\s(])_([^_\n]+)_(?=$|[\s.,!?:;)])/gm, '$1<em>$2</em>')       // _italic_, not snake_case
      .replace(/\[(\d+)\]/g, '<span class="cite" title="Source $1">$1</span>');
  }
}

export function citedNumbers(text: string): Set<number> {
  return new Set([...text.matchAll(/\[(\d+)\]/g)].map(m => +m[1]));
}
