import { Routes } from '@angular/router';
import { allowRoles } from './core/session';

// One lazy chunk per feature: a new feature = a folder + one line here.
export const routes: Routes = [
  { path: '', title: 'Home', loadComponent: () => import('./features/home/home').then(m => m.Home) },
  { path: 'ask', title: 'Ask my notes', data: { mode: 'ask' }, loadComponent: () => import('./features/conversation/conversation').then(m => m.Conversation) },
  { path: 'chat', title: 'Free chat', data: { mode: 'chat' }, loadComponent: () => import('./features/conversation/conversation').then(m => m.Conversation) },
  { path: 'plan/:kind', title: 'Planning', data: { mode: 'planner' }, canMatch: [allowRoles('admin')], loadComponent: () => import('./features/conversation/conversation').then(m => m.Conversation) },
  { path: 'status', title: 'Status', canMatch: [allowRoles('admin')], loadComponent: () => import('./features/goals/status').then(m => m.Status) },
  { path: 'notes', title: 'Notes', canMatch: [allowRoles('admin', 'member')], loadComponent: () => import('./features/notes/notes').then(m => m.Notes) },
  { path: 'recall', title: 'Recall', canMatch: [allowRoles('admin', 'member')], loadComponent: () => import('./features/recall/recall').then(m => m.Recall) },
  { path: 'goals', title: 'Goals & pace', loadComponent: () => import('./features/goals/goals').then(m => m.Goals) },
  { path: 'account/password', title: 'Password', canMatch: [allowRoles('admin', 'member')], loadComponent: () => import('./features/account/password').then(m => m.Password) },
  { path: 'account/two-factor', title: 'Two-factor', canMatch: [allowRoles('admin', 'member')], loadComponent: () => import('./features/account/two-factor').then(m => m.TwoFactor) },
  { path: 'admin/users', title: 'Users', canMatch: [allowRoles('admin')], loadComponent: () => import('./features/admin/users').then(m => m.Users) },
  { path: 'admin/migrations', title: 'Run migrations', canMatch: [allowRoles('admin')], loadComponent: () => import('./features/admin/migrations').then(m => m.Migrations) },
  { path: '**', redirectTo: '' },
];
