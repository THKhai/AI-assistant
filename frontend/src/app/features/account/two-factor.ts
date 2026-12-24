import { Component, ElementRef, inject, OnInit, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, errorText } from '../../core/api';
import { Reply } from '../../core/models';
import { Icon } from '../../shared/icon';

declare const QRCode: new (el: HTMLElement, opts: object) => unknown;

@Component({
  selector: 'app-two-factor',
  imports: [FormsModule, Icon],
  templateUrl: './two-factor.html',
  styles: `
    .qr { background: #fff; display: inline-block; padding: 12px; border-radius: var(--radius); margin: 4px 0 16px; min-width: 184px; min-height: 184px; }
    .secret-key { font-family: ui-monospace, Consolas, monospace; color: var(--marker); user-select: all; font-size: 13px; word-break: break-all; }
    .code-input { max-width: 220px; }
  `,
})
export class TwoFactor implements OnInit {
  private api = inject(Api);
  readonly enabled = signal<boolean | null>(null);
  readonly secret = signal('');
  readonly alert = signal<{ kind: 'success' | 'error'; text: string } | null>(null);
  private qr = viewChild<ElementRef<HTMLElement>>('qr');
  code = ''; password = '';

  async ngOnInit() {
    const s = await this.api.get<{ enabled: boolean }>('/api/me/totp/status').catch(() => ({ enabled: false }));
    this.enabled.set(s.enabled);
  }

  async setup() {
    try {
      const r = await this.api.post<{ secret: string; uri: string }>('/api/me/totp/setup');
      this.secret.set(r.secret);
      await loadQrLib();
      setTimeout(() => { const el = this.qr()?.nativeElement; if (el) { el.innerHTML = ''; new QRCode(el, { text: r.uri, width: 160, height: 160 }); } });
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e) }); }
  }

  async enable() {
    if (!/^\d{6}$/.test(this.code.trim())) return this.alert.set({ kind: 'error', text: 'Enter the 6-digit code from your app.' });
    const r = await this.api.post<Reply>('/api/me/totp/enable', { code: this.code.trim() }).catch(e => ({ ok: false, detail: errorText(e) }) as Reply);
    if (r.ok) { this.enabled.set(true); this.secret.set(''); this.alert.set({ kind: 'success', text: 'Two-factor sign-in is on.' }); }
    else this.alert.set({ kind: 'error', text: r.detail ?? 'That code did not match. Try the newest one.' });
  }

  async disable() {
    if (!this.password) return;
    const r = await this.api.post<Reply>('/api/me/totp/disable', { password: this.password }).catch(e => ({ ok: false, detail: errorText(e) }) as Reply);
    if (r.ok) { this.enabled.set(false); this.password = ''; this.alert.set({ kind: 'success', text: 'Two-factor sign-in is off.' }); }
    else this.alert.set({ kind: 'error', text: r.detail ?? 'Incorrect password.' });
  }
}

let qrLib: Promise<void> | undefined;
function loadQrLib(): Promise<void> {
  return qrLib ??= new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = 'https://cdn.jsdelivr.net/npm/qrcodejs/qrcode.min.js';
    s.onload = () => resolve(); s.onerror = () => reject(new Error('QR library failed to load'));
    document.head.appendChild(s);
  });
}
