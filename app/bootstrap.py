"""Composition root: build every adapter, port and handler once at startup and wire them.

Features register their commands here as they move out of src/ (S2+).
"""
from __future__ import annotations

from app.bus import Bus
from app.ports.db import UnitOfWork


def build_bus() -> Bus:
    bus = Bus(uow_factory=UnitOfWork, ports={})
    return bus
