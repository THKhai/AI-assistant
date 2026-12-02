import sqlite3
from pathlib import Path

from src.core import config
from src.core.logger import get_logger

log = get_logger("migrate")

MIGRATIONS_DIR = Path(config.BASE_DIR) / "data" / "migrations"


def _apply_one(conn: sqlite3.Connection, path: Path) -> bool:
    """Apply one migration atomically. Returns False if another process already applied it.

    The whole file runs in ONE transaction, and the _migrations row is inserted FIRST:
      BEGIN IMMEDIATE        -> take the write lock now (a second process waits here)
      INSERT _migrations     -> UNIQUE(filename) fails if someone else already applied it
      <migration SQL>        -> SQLite DDL is transactional, so a failure undoes everything
      COMMIT
    executescript() alone would auto-commit statement by statement, leaving half-applied
    migrations that rollback() cannot undo (B1.6 finding #3).
    """
    name = path.name.replace("'", "''")
    script = (
        "BEGIN IMMEDIATE;\n"
        f"INSERT INTO _migrations (filename) VALUES ('{name}');\n"
        f"{path.read_text(encoding='utf-8')}\n"
        "COMMIT;"
    )
    try:
        conn.executescript(script)
        return True
    except sqlite3.IntegrityError as e:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        if "_migrations.filename" in str(e):
            return False  # applied concurrently by another process: not an error
        raise
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def run(db_path: str | None = None, migrations_dir: Path | None = None) -> int:
    """Apply pending .sql files in filename order. Safe to run from several processes at once.

    Returns the number of migrations applied by THIS call.
    """
    db_path = db_path or config.SQLITE_PATH
    migrations_dir = migrations_dir or MIGRATIONS_DIR
    migrations_dir.mkdir(parents=True, exist_ok=True)
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    # timeout: wait up to 30 s for another process holding the write lock instead of failing
    conn = sqlite3.connect(db_path, timeout=30)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS _migrations (
                id         INTEGER  PRIMARY KEY AUTOINCREMENT,
                filename   TEXT     UNIQUE NOT NULL,
                applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()

        applied = {row[0] for row in conn.execute("SELECT filename FROM _migrations").fetchall()}
        pending = sorted(p for p in migrations_dir.glob("*.sql") if p.name not in applied)

        count = 0
        for path in pending:
            try:
                if _apply_one(conn, path):
                    count += 1
                    log.info(f"applied {path.name}")
                else:
                    log.info(f"skipped {path.name} (already applied by another process)")
            except Exception as e:
                log.error(f"failed {path.name}: {e}")
                raise
        return count
    finally:
        conn.close()
