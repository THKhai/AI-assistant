from __future__ import annotations
from datetime import date, datetime
from typing import Optional
from sqlmodel import Field, SQLModel


class Plan(SQLModel, table=True):
    __tablename__ = "plans"

    id: Optional[int] = Field(default=None, primary_key=True)
    module: str
    level: Optional[str] = None
    period: Optional[str] = None
    content: str  # JSON
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class Task(SQLModel, table=True):
    __tablename__ = "tasks"

    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: Optional[int] = Field(default=None, foreign_key="plans.id")
    module: str
    description: str
    status: str = Field(default="pending")
    due_date: Optional[str] = None
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class Conversation(SQLModel, table=True):
    __tablename__ = "conversations"

    id: Optional[int] = Field(default=None, primary_key=True)
    module: str
    session_type: Optional[str] = None
    session_id: str
    turn: int
    role: str
    content: str
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class KnowledgeDoc(SQLModel, table=True):
    __tablename__ = "knowledge_docs"

    id: Optional[int] = Field(default=None, primary_key=True)
    module: str
    doc_id: str = Field(unique=True)
    filepath: str
    title: Optional[str] = None
    tags: Optional[str] = None  # JSON
    indexed_at: Optional[datetime] = None
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(unique=True)
    password_hash: str
    role: str = Field(default="member")       # admin | member | demo
    status: str = Field(default="approved")   # approved | pending | rejected (migration 010)
    failed_login_count: int = Field(default=0)
    locked_until: Optional[datetime] = None
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class RevokedToken(SQLModel, table=True):
    __tablename__ = "revoked_tokens"

    id: Optional[int] = Field(default=None, primary_key=True)
    jti: str = Field(unique=True)
    expires_at: datetime
    revoked_at: Optional[datetime] = Field(default_factory=datetime.utcnow)


class RefreshToken(SQLModel, table=True):
    __tablename__ = "refresh_tokens"

    id: Optional[int] = Field(default=None, primary_key=True)
    token_hash: str = Field(unique=True)
    username: str
    expires_at: datetime
    revoked: int = Field(default=0)
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)


class TotpSecret(SQLModel, table=True):
    __tablename__ = "totp_secrets"

    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(unique=True)
    secret: str
    enabled: int = Field(default=0)
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)


# ── E0.2 butler core (migration 008) ──

class Goal(SQLModel, table=True):
    __tablename__ = "goals"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    title: str
    deadline: date  # inclusive
    total_units: int = Field(default=1)
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class GoalTask(SQLModel, table=True):
    __tablename__ = "goal_tasks"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    goal_id: Optional[int] = Field(default=None, foreign_key="goals.id")
    title: str
    est_minutes: int
    start_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    status: str = Field(default="pending")  # pending | running | done
    extended_minutes: int = Field(default=0)
    extend_count: int = Field(default=0)
    reminded_at: Optional[datetime] = None  # migration 009
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class ProgressLog(SQLModel, table=True):
    __tablename__ = "progress_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    task_id: int = Field(foreign_key="goal_tasks.id")
    minutes: int = Field(default=0)
    units_done: int = Field(default=0)
    note: Optional[str] = None
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class LlmUsage(SQLModel, table=True):
    """B4 demo quota: LLM calls per (user, day). Migration 010."""
    __tablename__ = "llm_usage"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    day: date
    count: int = Field(default=0)
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class Note(SQLModel, table=True):
    """K1: one ingested document of one user. Migration 011."""
    __tablename__ = "notes"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    kb: str = Field(default="personal")          # personal | demo
    source_type: str = Field(default="md")
    title: str
    uri: Optional[str] = None
    content_hash: str
    tags: Optional[str] = None                   # JSON
    ingested_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class NoteChunk(SQLModel, table=True):
    """K1: a passage of a note; text indexed by FTS5 (note_chunks_fts), vector in Chroma."""
    __tablename__ = "note_chunks"

    id: Optional[int] = Field(default=None, primary_key=True)
    note_id: int = Field(foreign_key="notes.id")
    user_id: int = Field(foreign_key="users.id")
    ord: int
    page: Optional[int] = None
    text: str
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class Card(SQLModel, table=True):
    """K3: a flashcard with its SM-2 state. Migration 012."""
    __tablename__ = "cards"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    note_id: Optional[int] = Field(default=None, foreign_key="notes.id")
    chunk_id: Optional[int] = Field(default=None, foreign_key="note_chunks.id")
    question: str
    answer: str
    status: str = Field(default="draft")         # draft | active | suspended
    ease: float = Field(default=2.5)
    interval_days: int = Field(default=0)
    repetitions: int = Field(default=0)
    due_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    last_reviewed_at: Optional[datetime] = None
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class Review(SQLModel, table=True):
    """K3: one graded review of a card."""
    __tablename__ = "reviews"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    card_id: int = Field(foreign_key="cards.id")
    grade: int
    reviewed_at: datetime
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)


class PlanItem(SQLModel, table=True):
    """Planner v2: a month outcome or a week focus item. Migration 013."""
    __tablename__ = "plan_items"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    level: str                      # month | week
    period: str                     # 2026-12 | 2026-W52
    title: str
    status: str = Field(default="open")   # open | done | dropped
    position: int = Field(default=0)
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    deleted: int = Field(default=0)
