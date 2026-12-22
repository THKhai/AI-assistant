"""Command bus: the single entry point every adapter (Telegram, web, CLI, MCP, clock) calls.

dispatch() runs, in order: permission check → per-user lock → one log line →
Unit of Work → handler in a worker thread (commit on success, rollback on error).
Handlers are plain sync functions `handle(cmd, ctx) -> OutDTO` and never commit.
The bus knows nothing about HTTP or Telegram; adapters map domain errors themselves.

C# view: MediatR `IRequest` + `IPipelineBehavior`; `asyncio.to_thread` ≈ `Task.Run`.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel

from app.ports.db import UnitOfWork
from src.core.logger import get_logger

log = get_logger("bus")


class Command(BaseModel):
    """Base class for every command: one pydantic model per action, e.g. MarkDone(task_id=12)."""


@dataclass(frozen=True)
class Caller:
    id: int
    role: str = "member"               # admin | member | demo


@dataclass
class Context:
    user: Caller
    uow: UnitOfWork
    ports: dict[str, Any] = field(default_factory=dict)


class Forbidden(PermissionError):
    """The caller's role may not run this command."""


Handler = Callable[[Command, Context], Any]
Allow = Callable[[Caller], bool]


def anyone(_: Caller) -> bool:
    return True


def admin_only(user: Caller) -> bool:
    return user.role == "admin"


class Bus:
    def __init__(self, uow_factory: Callable[[], UnitOfWork] = UnitOfWork, ports: dict | None = None):
        self._uow_factory = uow_factory
        self._routes: dict[type[Command], tuple[Handler, Allow]] = {}
        # shortcut: one Lock per user id, never evicted; fine for a handful of users, use an LRU if users grow.
        self._locks: dict[int, asyncio.Lock] = {}
        self.ports = ports or {}

    def register(self, cmd_type: type[Command], handler: Handler, allow: Allow = anyone) -> None:
        if cmd_type in self._routes:
            raise ValueError(f"{cmd_type.__name__} already has a handler")
        self._routes[cmd_type] = (handler, allow)

    async def dispatch(self, cmd: Command, user: Caller) -> Any:
        name = type(cmd).__name__
        try:
            handler, allow = self._routes[type(cmd)]
        except KeyError:
            raise LookupError(f"no handler registered for {name}") from None

        if not allow(user):                                   # 1. permission
            log.warning(f"cmd {name} user={user.id} forbidden")
            raise Forbidden(f"{name} is not allowed for role {user.role}")

        lock = self._locks.setdefault(user.id, asyncio.Lock())
        async with lock:                                      # 2. one command at a time per user
            start, outcome = time.perf_counter(), "ok"
            try:                                              # 4+5. UoW + handler, off the event loop
                return await asyncio.to_thread(self._run, handler, cmd, user)
            except Exception as exc:
                outcome = type(exc).__name__
                raise
            finally:                                          # 3. one line per command; never the fields (may hold secrets)
                log.info(f"cmd {name} user={user.id} {(time.perf_counter() - start) * 1000:.0f}ms {outcome}")

    def _run(self, handler: Handler, cmd: Command, user: Caller) -> Any:
        # The Session is opened inside the worker thread so it is only ever used by one thread.
        with self._uow_factory() as uow:
            result = handler(cmd, Context(user=user, uow=uow, ports=self.ports))
            uow.commit()
            return result
