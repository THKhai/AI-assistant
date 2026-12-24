-- K1: per-user knowledge store. Replaces knowledge_docs (no user_id) for new ingests.
-- Text of every chunk lives here (FTS5 keyword search + citations); vectors live in Chroma.

CREATE TABLE IF NOT EXISTS notes (
    id            INTEGER  PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER  NOT NULL REFERENCES users(id),
    kb            TEXT     NOT NULL DEFAULT 'personal',   -- personal | demo
    source_type   TEXT     NOT NULL DEFAULT 'md',         -- md | txt | json | pdf | url | chat
    title         TEXT     NOT NULL,
    uri           TEXT,
    content_hash  TEXT     NOT NULL,
    tags          TEXT,                                   -- JSON list
    ingested_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted       INTEGER  DEFAULT 0,
    UNIQUE (user_id, content_hash)
);
CREATE INDEX IF NOT EXISTS idx_notes_user_kb ON notes(user_id, kb);

CREATE TABLE IF NOT EXISTS note_chunks (
    id          INTEGER  PRIMARY KEY AUTOINCREMENT,
    note_id     INTEGER  NOT NULL REFERENCES notes(id),
    user_id     INTEGER  NOT NULL REFERENCES users(id),
    ord         INTEGER  NOT NULL,                        -- position inside the note
    page        INTEGER,                                  -- PDF page, NULL otherwise
    text        TEXT     NOT NULL,
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    deleted     INTEGER  DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_note_chunks_note ON note_chunks(note_id);

-- Keyword index (BM25) over chunk text, kept in sync by triggers.
CREATE VIRTUAL TABLE IF NOT EXISTS note_chunks_fts USING fts5(
    text, content='note_chunks', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS note_chunks_ai AFTER INSERT ON note_chunks BEGIN
    INSERT INTO note_chunks_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS note_chunks_ad AFTER DELETE ON note_chunks BEGIN
    INSERT INTO note_chunks_fts(note_chunks_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TRIGGER IF NOT EXISTS note_chunks_au AFTER UPDATE OF text ON note_chunks BEGIN
    INSERT INTO note_chunks_fts(note_chunks_fts, rowid, text) VALUES ('delete', old.id, old.text);
    INSERT INTO note_chunks_fts(rowid, text) VALUES (new.id, new.text);
END;
