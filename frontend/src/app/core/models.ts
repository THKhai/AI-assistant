// Shapes returned by the FastAPI backend. Keep in sync with app/features/* and src/web/app.py.
export type Role = 'admin' | 'member' | 'demo';

export interface Me { username: string; role: Role; totp_enabled: boolean; }

export interface Source { n: number; title: string; uri: string | null; page: number | null; chunk_id: number; }
export interface AskResult { message: string; answer: string; sources: Source[]; }

export interface Note { id: number; title: string; source_type: string; tags: string | null; created_at: string; chunks: number; cards: number; }
export interface IngestResult { note_id: number; chunks: number; duplicate: boolean; }

export type CardStatus = 'draft' | 'active' | 'suspended';
export type Grade = 'again' | 'hard' | 'good' | 'easy';
export interface Card {
  id: number; note_id: number | null; question: string; answer: string; status: CardStatus;
  ease: number; interval_days: number; repetitions: number; due_at: string | null;
}

export type PaceStatus = 'done' | 'on_track' | 'behind' | 'overdue';
export interface GoalPace { goal_id: number; title: string; units_done: number; total_units: number; days_left: number; status: PaceStatus; }
export interface Task { id: number; title: string; status: 'pending' | 'running' | 'done'; est_minutes: number; extended_minutes: number; start_at?: string | null; }
export interface Briefing { goals: GoalPace[]; tasks: Task[]; }

export interface AdminUser { username: string; role: Role; status: string; deleted: number; created_at: string | null; }

/** Server message with optional error flag (planner, chat, status, gendb). */
export interface Reply { message?: string; error?: boolean; detail?: string; session_id?: string; ok?: boolean; }

// ── Planner v2 (/api/planner/*) ──
export type PlanKind = 'daily' | 'evening' | 'weekly' | 'monthly';
export interface PlanItem { id: number; level: 'month' | 'week'; period: string; title: string; status: 'open' | 'done' | 'dropped'; }
export interface BoardTask { id: number; title: string; status: 'pending' | 'running' | 'done'; est_minutes: number; extended_minutes: number; start_at: string | null; }
export interface Overview {
  date: string;
  month: { period: string; items: PlanItem[] };
  week: { period: string; items: PlanItem[] };
  today: { tasks: BoardTask[] };
  tomorrow: { tasks: BoardTask[] };
  goals: GoalPace[];
  session: { kind: PlanKind; history: { role: 'user' | 'assistant'; content: string }[] } | null;
}
export interface PlanReply { kind: PlanKind | null; message: string; saved?: number; }
