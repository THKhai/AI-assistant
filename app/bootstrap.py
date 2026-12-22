"""Composition root: build every adapter, port and handler once at startup and wire them.

Features register their commands here as they move out of src/.
"""
from __future__ import annotations

from app.bus import Bus, admin_only
from app.features.knowledge import commands as knowledge
from app.features.planner import commands as planner
from app.ports.db import UnitOfWork


def build_bus() -> Bus:
    bus = Bus(uow_factory=UnitOfWork, ports={})
    # Planner and knowledge stay owner-only, as the Telegram _guard and the web planner were (B4).
    for module in (planner, knowledge):
        for cmd_type, handler in module.HANDLERS.items():
            bus.register(cmd_type, handler, allow=admin_only)
    return bus
