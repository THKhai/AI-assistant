"""E0.3 reminders: one tick every 60 s, all state in the DB (QUESTIONS Q4, option a).

- A running task near its end → "X min left, done?" with Done / +10 / +20 buttons.
- Once per evening (EVENING_HOUR, local time) → pace check per goal; warn only when behind.
Restart-safe: a tick reads everything it needs from the DB (`goal_tasks.reminded_at`).

C# view: a BackgroundService with a PeriodicTimer that polls the DB.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, ContextTypes

from src.core import config, services
from src.core.logger import get_logger
from app.features.goals import tools as t
from app.features.goals.reminders import pace_warning  # noqa: F401  (re-exported for tests)

log = get_logger("scheduler")

TICK_SECONDS = 60
EXTEND_CHOICES = (10, 20)

# shortcut: in RAM, so a restart after EVENING_HOUR may send that evening's warning twice; persist if it bothers.
_last_evening: date | None = None


def owner_id() -> int | None:
    if not config.BOT_OWNER_USERNAME:
        return None
    row = services.users.get(config.BOT_OWNER_USERNAME)
    return row["id"] if row and not row.get("deleted") else None


def reminder_keyboard(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("Xong", callback_data=f"task:{task_id}:done"),
        *[InlineKeyboardButton(f"+{m} phút", callback_data=f"task:{task_id}:ext{m}") for m in EXTEND_CHOICES],
    ]])


async def run_tick(bot, chat_id: int, uid: int, now_utc: datetime, now_local: datetime) -> int:
    """One tick. Returns how many messages were sent (for tests and logs)."""
    global _last_evening
    sent = 0
    for task in await asyncio.to_thread(services.goals.due_reminders, uid, now_utc):
        await bot.send_message(chat_id, f"⏰ {task['title']}: còn {task['minutes_left']} phút. Xong chưa?",
                               reply_markup=reminder_keyboard(task["id"]))
        await asyncio.to_thread(services.goals.mark_reminded, uid, task["id"], now_utc)
        sent += 1

    from src.bot import recall
    sent += await recall.send_due(bot, chat_id, uid, now_local.hour)

    today = now_local.date()
    if now_local.hour >= config.EVENING_HOUR and _last_evening != today:
        _last_evening = today
        briefing = await asyncio.to_thread(t.get_briefing, uid, today)
        for p in briefing.goals:
            if (msg := pace_warning(p)):
                await bot.send_message(chat_id, msg)
                sent += 1
    return sent


async def _loop(app: Application) -> None:
    uid = await asyncio.to_thread(owner_id)
    if uid is None:
        log.warning("reminders off: BOT_OWNER_USERNAME not set or not a user")
        return
    log.info(f"reminders on for '{config.BOT_OWNER_USERNAME}' every {TICK_SECONDS}s")
    while True:
        try:
            await run_tick(app.bot, config.ALLOWED_USER_ID, uid, datetime.utcnow(), datetime.now())
        except Exception:
            log.exception("reminder tick failed")  # keep ticking: one bad tick must not stop reminders
        await asyncio.sleep(TICK_SECONDS)


async def start(app: Application) -> None:
    """PTB post_init hook."""
    app.bot_data["reminder_task"] = asyncio.create_task(_loop(app))


async def stop(app: Application) -> None:
    """PTB post_shutdown hook."""
    task = app.bot_data.get("reminder_task")
    if task:
        task.cancel()


async def on_reminder_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if update.effective_user.id != config.ALLOWED_USER_ID:
        await q.answer()
        return
    _, task_id, action = q.data.split(":")
    uid = await asyncio.to_thread(owner_id)
    try:
        if action == "done":
            task = await asyncio.to_thread(t.mark_done, uid, int(task_id))
            text = f"✅ {task.title}: xong."
        else:
            minutes = int(action.removeprefix("ext"))
            task = await asyncio.to_thread(t.extend_task, uid, int(task_id), t.ExtendTaskIn(minutes=minutes))
            text = f"⏳ {task.title}: gia hạn +{minutes} phút. Các task sau hôm nay dời {minutes} phút."
    except (services.NotFoundError, services.InvalidStateError) as exc:
        text = f"Không làm được: {exc}"
    await q.answer()
    await q.edit_message_text(text)
