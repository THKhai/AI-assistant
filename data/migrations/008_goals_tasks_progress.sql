-- E0.2 butler core: goals with a deadline, timed tasks, progress logs.
-- Every row carries user_id so owner / approved users / demo data stay isolated (B4).
-- Tasks live in `goal_tasks`: the legacy `tasks` table (plans → tasks) is still used
-- by the old planner and /status; it is retired in a later slice.

CREATE TABLE IF NOT EXISTS goals (
    id           INTEGER  PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER  NOT NULL REFERENCES users(id),
    title        TEXT     NOT NULL,
    deadline     DATE     NOT NULL,                 -- YYYY-MM-DD, inclusive
    total_units  INTEGER  NOT NULL DEFAULT 1 CHECK (total_units > 0),  -- chapters, parts…
    created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted      INTEGER  DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_goals_user ON goals(user_id, deleted);

CREATE TABLE IF NOT EXISTS goal_tasks (
    id                INTEGER  PRIMARY KEY AUTOINCREMENT,
    user_id           INTEGER  NOT NULL REFERENCES users(id),
    goal_id           INTEGER  REFERENCES goals(id),  -- NULL = task without a goal
    title             TEXT     NOT NULL,
    est_minutes       INTEGER  NOT NULL CHECK (est_minutes > 0),
    start_at          DATETIME,                       -- planned start (UTC)
    started_at        DATETIME,                       -- actual start (UTC), set by start_task
    status            TEXT     NOT NULL DEFAULT 'pending'
                               CHECK (status IN ('pending', 'running', 'done')),
    extended_minutes  INTEGER  NOT NULL DEFAULT 0,
    extend_count      INTEGER  NOT NULL DEFAULT 0,
    created_at        DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at        DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted           INTEGER  DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_goal_tasks_user ON goal_tasks(user_id, status, deleted);
CREATE INDEX IF NOT EXISTS ix_goal_tasks_goal ON goal_tasks(goal_id);

CREATE TABLE IF NOT EXISTS progress_logs (
    id          INTEGER  PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER  NOT NULL REFERENCES users(id),
    task_id     INTEGER  NOT NULL REFERENCES goal_tasks(id),
    minutes     INTEGER  NOT NULL DEFAULT 0 CHECK (minutes >= 0),
    units_done  INTEGER  NOT NULL DEFAULT 0 CHECK (units_done >= 0),
    note        TEXT,
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted     INTEGER  DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_progress_logs_task ON progress_logs(task_id);
CREATE INDEX IF NOT EXISTS ix_progress_logs_user ON progress_logs(user_id, deleted);
