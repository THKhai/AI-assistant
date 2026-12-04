"""Migrations are the only schema source (no create_all), so models.py must match them.

If this fails you changed a model without a migration (or the other way round).
"""
import sqlite3

from sqlmodel import SQLModel

import src.core.models  # noqa: F401  (registers every table on SQLModel.metadata)


def test_every_model_matches_its_migrated_table(temp_db):
    with sqlite3.connect(temp_db) as conn:
        for table in SQLModel.metadata.sorted_tables:
            db_cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table.name})")}
            assert db_cols, f"table {table.name} has no migration"
            model_cols = {c.name for c in table.columns}
            assert model_cols == db_cols, (
                f"{table.name}: only in model {model_cols - db_cols}, only in DB {db_cols - model_cols}")
