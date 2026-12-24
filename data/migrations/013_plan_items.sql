-- Planner v2: month outcomes and week focus items, per user. Days stay in goal_tasks.
-- Replaces the legacy plans/tasks tables (no user_id) for new plans; those stay readable, unused.
CREATE TABLE IF NOT EXISTS plan_items (
    id          INTEGER  PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER  NOT NULL REFERENCES users(id),
    level       TEXT     NOT NULL,                     -- month | week
    period      TEXT     NOT NULL,                     -- 2026-12 | 2026-W52
    title       TEXT     NOT NULL,
    status      TEXT     NOT NULL DEFAULT 'open',      -- open | done | dropped
    position    INTEGER  NOT NULL DEFAULT 0,
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted     INTEGER  DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_plan_items_period ON plan_items(user_id, level, period);
