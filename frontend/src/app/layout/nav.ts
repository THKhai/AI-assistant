import { Role } from '../core/models';

export interface NavItem { path: string; icon: string; label: string; roles?: Role[]; badge?: 'due'; }
export interface NavGroup { label: string; items: NavItem[]; }

const ALL: Role[] = ['admin', 'member', 'demo'];
const ACCOUNTS: Role[] = ['admin', 'member'];

/** Sidebar map. Add a feature here and in app.routes.ts. */
export const NAV: NavGroup[] = [
  { label: 'Plan', items: [
    { path: '/', icon: 'dashboard', label: 'Workspace', roles: ALL },
    { path: '/goals', icon: 'checklist', label: 'Goals & pace', roles: ALL },
  ] },
  { label: 'Remember', items: [
    { path: '/ask', icon: 'travel_explore', label: 'Ask my notes', roles: ALL },
    { path: '/notes', icon: 'edit_note', label: 'Notes', roles: ACCOUNTS },
    { path: '/recall', icon: 'style', label: 'Recall', roles: ACCOUNTS, badge: 'due' },
  ] },
  { label: 'Talk', items: [{ path: '/chat', icon: 'chat_bubble', label: 'Free chat', roles: ALL }] },
  { label: 'Account', items: [
    { path: '/account/password', icon: 'key', label: 'Password', roles: ACCOUNTS },
    { path: '/account/two-factor', icon: 'shield_lock', label: 'Two-factor', roles: ACCOUNTS },
  ] },
  { label: 'Admin', items: [
    { path: '/admin/users', icon: 'group', label: 'Users', roles: ['admin'] },
    { path: '/admin/migrations', icon: 'database', label: 'Run migrations', roles: ['admin'] },
  ] },
];

export function navFor(role: Role): NavGroup[] {
  return NAV.map(g => ({ ...g, items: g.items.filter(i => !i.roles || i.roles.includes(role)) }))
            .filter(g => g.items.length);
}
