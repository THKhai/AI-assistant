import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, errorText } from '../../core/api';
import { Reply } from '../../core/models';

@Component({
  selector: 'app-password',
  imports: [FormsModule],
  template: `
    <div class="page"><div class="page-inner">
      <header class="page-header"><h1 class="headline">Password</h1><p>Changing it signs out your other sessions.</p></header>
      <form class="card" (ngSubmit)="save()">
        @if (alert(); as a) { <div class="alert show" [class.success]="a.kind === 'success'" [class.error]="a.kind === 'error'" role="status">{{ a.text }}</div> }
        <div class="form-group">
          <label class="label" for="pw-current">Current password</label>
          <input class="text-field" type="password" id="pw-current" name="current" autocomplete="current-password" required [(ngModel)]="current">
        </div>
        <div class="form-group">
          <label class="label" for="pw-new">New password</label>
          <input class="text-field" type="password" id="pw-new" name="next" autocomplete="new-password" required minlength="8" [(ngModel)]="next">
          <p class="field-help">At least 8 characters.</p>
        </div>
        <div class="form-group">
          <label class="label" for="pw-confirm">Repeat new password</label>
          <input class="text-field" type="password" id="pw-confirm" name="confirm" autocomplete="new-password" required [(ngModel)]="confirm">
        </div>
        <button class="btn btn-primary" type="submit">Change password</button>
      </form>
    </div></div>`,
})
export class Password {
  private api = inject(Api);
  readonly alert = signal<{ kind: 'success' | 'error'; text: string } | null>(null);
  current = ''; next = ''; confirm = '';

  async save() {
    if (!this.current || !this.next || !this.confirm) return;
    if (this.next !== this.confirm) return this.alert.set({ kind: 'error', text: 'New passwords do not match.' });
    if (this.next.length < 8) return this.alert.set({ kind: 'error', text: 'Password must be at least 8 characters.' });
    try {
      const r = await this.api.post<Reply>('/api/me/password', { current_password: this.current, new_password: this.next });
      if (r.ok) { this.alert.set({ kind: 'success', text: 'Password changed. Other sessions have been signed out.' }); this.current = this.next = this.confirm = ''; }
      else this.alert.set({ kind: 'error', text: r.detail ?? 'The password was not changed.' });
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e, 'The password was not changed.') }); }
  }
}
