import { Component, inject, OnInit, signal } from '@angular/core';
import { Api, errorText } from '../../core/api';
import { AdminUser, Reply, Role } from '../../core/models';
import { Session } from '../../core/session';

@Component({
  selector: 'app-users',
  templateUrl: './users.html',
  styles: `
    .table-scroll { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th { text-align: left; font-size: 12.5px; font-weight: 500; color: var(--pencil); padding: 8px 12px; border-bottom: 1px solid var(--rule); }
    td { padding: 12px; border-bottom: 1px solid var(--rule); vertical-align: middle; }
    .actions { display: flex; gap: 6px; flex-wrap: wrap; }
    .date { color: var(--pencil); }
  `,
})
export class Users implements OnInit {
  private api = inject(Api);
  readonly session = inject(Session);
  readonly users = signal<AdminUser[] | null>(null);
  readonly alert = signal<{ kind: 'success' | 'error'; text: string } | null>(null);
  readonly roles: Role[] = ['member', 'admin'];
  private pendingRole = new Map<string, Role>();

  ngOnInit() { void this.load(); }

  async load() {
    try { this.users.set((await this.api.get<{ users: AdminUser[] }>('/api/admin/users')).users); }
    catch (e) { this.alert.set({ kind: 'error', text: errorText(e, 'Could not load users.') }); }
  }

  pick(u: AdminUser, role: string) { this.pendingRole.set(u.username, role as Role); }

  async run(u: AdminUser, action: 'role' | 'approve' | 'reject' | 'delete' | 'restore', done: string) {
    if (action === 'delete' && !confirm(`Delete ${u.username}? They are signed out at once.`)) return;
    const body = action === 'role' ? { role: this.pendingRole.get(u.username) ?? u.role } : {};
    try {
      const r = await this.api.post<Reply>(`/api/admin/users/${encodeURIComponent(u.username)}/${action}`, body);
      this.alert.set(r.ok ? { kind: 'success', text: `${u.username}: ${done}.` } : { kind: 'error', text: r.detail ?? 'That did not work.' });
      await this.load();
    } catch (e) { this.alert.set({ kind: 'error', text: errorText(e) }); }
  }
}
