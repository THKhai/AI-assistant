"""Unit of Work: one SQLModel Session per command, one commit, rollback otherwise.

C# view: a scoped DbContext; `commit()` ≈ `SaveChanges()`. No Repository layer on
top: the Session already is one (ARCHITECTURE_TARGET.md section 5).
"""
from __future__ import annotations

from sqlmodel import Session

from src.core.db import get_engine


class UnitOfWork:
    def __init__(self, engine=None):
        self._engine = engine            # None → the app's engine, looked up on enter (tests swap it)
        self.session: Session | None = None
        self._committed = False

    def __enter__(self) -> "UnitOfWork":
        self.session = Session(self._engine or get_engine())
        self._committed = False
        return self

    def commit(self) -> None:
        self.session.commit()
        self._committed = True

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if not self._committed:
                self.session.rollback()   # error or forgotten commit: nothing half-written
        finally:
            self.session.close()
