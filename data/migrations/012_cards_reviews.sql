-- K3: flashcards generated from notes, scheduled with SM-2, reviewed over Telegram / web.
CREATE TABLE IF NOT EXISTS cards (
    id                INTEGER  PRIMARY KEY AUTOINCREMENT,
    user_id           INTEGER  NOT NULL REFERENCES users(id),
    note_id           INTEGER  REFERENCES notes(id),
    chunk_id          INTEGER  REFERENCES note_chunks(id),
    question          TEXT     NOT NULL,
    answer            TEXT     NOT NULL,
    status            TEXT     NOT NULL DEFAULT 'draft',   -- draft | active | suspended
    ease              REAL     NOT NULL DEFAULT 2.5,
    interval_days     INTEGER  NOT NULL DEFAULT 0,
    repetitions       INTEGER  NOT NULL DEFAULT 0,
    due_at            DATETIME,
    sent_at           DATETIME,                            -- asked on Telegram, waiting for a grade
    last_reviewed_at  DATETIME,
    created_at        DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at        DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted           INTEGER  DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_cards_due ON cards(user_id, status, due_at);

CREATE TABLE IF NOT EXISTS reviews (
    id           INTEGER  PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER  NOT NULL REFERENCES users(id),
    card_id      INTEGER  NOT NULL REFERENCES cards(id),
    grade        INTEGER  NOT NULL,                        -- 0..5 (SM-2)
    reviewed_at  DATETIME NOT NULL,
    created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted      INTEGER  DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_reviews_user ON reviews(user_id, reviewed_at);
