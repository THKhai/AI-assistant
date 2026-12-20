-- B4: sign-up approval + demo accounts + demo LLM quota.
-- status: approved (can log in) | pending (signed up, waiting for owner) | rejected
ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'approved';

-- One row per (user, day): how many LLM calls a demo account made. Global cap = SUM(count) for the day.
CREATE TABLE IF NOT EXISTS llm_usage (
    id          INTEGER  PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER  NOT NULL REFERENCES users(id),
    day         DATE     NOT NULL,
    count       INTEGER  NOT NULL DEFAULT 0,
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted     INTEGER  DEFAULT 0,
    UNIQUE (user_id, day)
);
CREATE INDEX IF NOT EXISTS idx_llm_usage_day ON llm_usage(day);
