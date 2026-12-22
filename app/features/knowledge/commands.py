"""Knowledge commands (S3). Bridge to the legacy RAG glue in src/bot/router.py until S6."""
from __future__ import annotations

from pydantic import Field

from app.bus import Command, Context
from src.bot import router as legacy


class Ask(Command):
    question: str = Field(min_length=1, max_length=2000)


class Ingest(Command):
    pass


def ask(cmd: Ask, ctx: Context) -> str:
    return legacy.handle_ask(cmd.question, ctx.user.id)              # embeddings + DeepSeek: slow


def ingest(cmd: Ingest, ctx: Context) -> str:
    return legacy.handle_ingest()                                    # embeds every file: very slow


HANDLERS = {Ask: ask, Ingest: ingest}
