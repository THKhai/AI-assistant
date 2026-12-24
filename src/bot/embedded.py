"""S4: run the Telegram bot inside the web process (one process, one event loop).

`run_polling()` owns its own loop and calls post_init/post_shutdown itself. Inside
FastAPI we drive the same steps by hand on FastAPI's loop: initialize → post_init
(starts the reminder tick) → start → polling, and the reverse on shutdown.

C# view: an IHostedService started by the web host instead of a second process.
"""
from __future__ import annotations

from telegram.ext import Application

from src.core import config
from src.core.logger import get_logger

log = get_logger("bot")


async def start() -> Application | None:
    if not config.TELEGRAM_BOT_TOKEN:
        log.warning("bot not started: TELEGRAM_BOT_TOKEN is empty (web only)")
        return None
    from src.bot.handler import build_app
    app = build_app()
    await app.initialize()
    if app.post_init:
        await app.post_init(app)
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)
    log.info("Telegram bot polling inside the web process")
    return app


async def stop(app: Application | None) -> None:
    if app is None:
        return
    try:
        if app.updater and app.updater.running:
            await app.updater.stop()
        if app.running:
            await app.stop()
        if app.post_shutdown:
            await app.post_shutdown(app)
    finally:
        await app.shutdown()
