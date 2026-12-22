"""S1: command bus middleware (permission, per-user lock, to_thread, commit/rollback) and Unit of Work."""
import asyncio
import threading
import time
from datetime import date

import pytest
from sqlmodel import select

from app.bus import Bus, Caller, Command, Forbidden, admin_only
from app.ports.db import UnitOfWork
from src.core.models import Goal


class AddGoal(Command):
    title: str
    fail: bool = False


class Sleep(Command):
    seconds: float


def add_goal(cmd: AddGoal, ctx):
    ctx.uow.session.add(Goal(user_id=ctx.user.id, title=cmd.title, deadline=date(2030, 1, 1)))
    ctx.uow.session.flush()                  # the row really reached the DB before the error
    if cmd.fail:
        raise ValueError("boom")
    return cmd.title


def titles(uid: int) -> list[str]:
    with UnitOfWork() as uow:
        return [g.title for g in uow.session.exec(select(Goal).where(Goal.user_id == uid))]


def test_commit_on_success_and_rollback_on_error(alice):
    bus = Bus()
    bus.register(AddGoal, add_goal)
    me = Caller(alice, "admin")
    assert asyncio.run(bus.dispatch(AddGoal(title="kept"), me)) == "kept"
    with pytest.raises(ValueError):
        asyncio.run(bus.dispatch(AddGoal(title="lost", fail=True), me))
    assert titles(alice) == ["kept"]


def test_uow_without_commit_writes_nothing(alice):
    with UnitOfWork() as uow:
        uow.session.add(Goal(user_id=alice, title="forgotten", deadline=date(2030, 1, 1)))
        uow.session.flush()
    assert titles(alice) == []


def test_permission_checked_before_handler_runs(alice):
    ran = []
    bus = Bus()
    bus.register(AddGoal, lambda c, ctx: ran.append(c), allow=admin_only)
    with pytest.raises(Forbidden):
        asyncio.run(bus.dispatch(AddGoal(title="x"), Caller(alice, "demo")))
    assert ran == []


def test_unknown_command_and_double_register():
    bus = Bus()
    with pytest.raises(LookupError):
        asyncio.run(bus.dispatch(Sleep(seconds=0), Caller(1)))
    bus.register(Sleep, lambda c, ctx: None)
    with pytest.raises(ValueError):
        bus.register(Sleep, lambda c, ctx: None)


def _sleep_bus(spans: list) -> Bus:
    def handle(cmd: Sleep, ctx):
        start = time.perf_counter()
        time.sleep(cmd.seconds)                # blocking, like a DeepSeek call
        spans.append((ctx.user.id, start, time.perf_counter(), threading.current_thread()))
    bus = Bus()
    bus.register(Sleep, handle)
    return bus


def test_handler_runs_off_the_event_loop(temp_db):
    """A slow blocking handler must not freeze the loop: a 10 ms ticker keeps running meanwhile."""
    spans: list = []
    bus = _sleep_bus(spans)

    async def main():
        ticks = 0

        async def ticker():
            nonlocal ticks
            while True:
                await asyncio.sleep(0.01)
                ticks += 1

        t = asyncio.create_task(ticker())
        await bus.dispatch(Sleep(seconds=0.3), Caller(1))
        t.cancel()
        return ticks

    assert asyncio.run(main()) >= 10
    assert spans[0][3] is not threading.main_thread()


def test_lock_serializes_one_user_but_not_two(temp_db):
    spans: list = []
    bus = _sleep_bus(spans)

    async def main():
        await asyncio.gather(bus.dispatch(Sleep(seconds=0.2), Caller(1)),
                             bus.dispatch(Sleep(seconds=0.2), Caller(1)),
                             bus.dispatch(Sleep(seconds=0.2), Caller(2)))

    asyncio.run(main())
    u1 = sorted(s for s in spans if s[0] == 1)
    u2 = [s for s in spans if s[0] == 2][0]
    assert u1[1][1] >= u1[0][2]                              # same user: second starts after first ends
    assert u2[1] < u1[0][2]                                  # other user runs while user 1 is busy
