"""Composition root: build every adapter, port and handler once and wire them.

One bus per process (web and bot share it since S4), so the per-user lock really
serialises one person's commands across Telegram and the web.
"""
from __future__ import annotations

from functools import cache

from app.bus import Bus, Caller, admin_only
from app.features.knowledge import commands as knowledge
from app.features.planner import commands as planner
from app.features.recall import commands as recall
from app.ports import llm
from app.ports.db import UnitOfWork


def not_demo(user: Caller) -> bool:
    return user.role in ("admin", "member")


def signed_in(user: Caller) -> bool:
    """A real app account (Telegram strangers come in as role 'guest' and are refused)."""
    return user.role in ("admin", "member", "demo")


def build_bus() -> Bus:
    bus = Bus(uow_factory=UnitOfWork, ports={"llm": llm.deepseek})
    # Planner v2 is per user (plan_items, goal_tasks): any account; demo stays out (LLM cost, nightly reset).
    for cmd_type, handler in planner.HANDLERS.items():
        bus.register(cmd_type, handler, allow=not_demo)
    bus.register(knowledge.Ask, knowledge.ask, allow=signed_in)                 # demo: shared sample notes + quota
    bus.register(knowledge.IngestNote, knowledge.ingest_note, allow=not_demo)
    bus.register(knowledge.ListNotes, knowledge.list_notes, allow=not_demo)
    bus.register(knowledge.IngestFolder, knowledge.ingest_folder, allow=admin_only)   # reads a server folder
    for cmd_type, handler in recall.HANDLERS.items():                       # own cards only (user_id scoped)
        bus.register(cmd_type, handler, allow=not_demo)
    return bus


@cache
def get_bus() -> Bus:
    return build_bus()
