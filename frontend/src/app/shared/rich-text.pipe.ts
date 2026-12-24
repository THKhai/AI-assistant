import { Pipe, PipeTransform } from '@angular/core';

const esc = (s: string) => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!));

/** Assistant text → safe HTML: Telegram `*bold*` becomes <strong>, `[n]` becomes a citation chip. */
@Pipe({ name: 'richText' })
export class RichTextPipe implements PipeTransform {
  transform(text: string | null | undefined): string {
    return esc(text ?? '')
      .replace(/\*([^*\n]+)\*/g, '<strong>$1</strong>')
      .replace(/\[(\d+)\]/g, '<span class="cite" title="Source $1">$1</span>');
  }
}

export function citedNumbers(text: string): Set<number> {
  return new Set([...text.matchAll(/\[(\d+)\]/g)].map(m => +m[1]));
}
