"""K3 recall over Telegram: the 60 s tick asks one due card; buttons show the answer, then grade it.

Flow: question + [Xem đáp án] → question + answer + [Quên][Khó][Được][Dễ] → SM-2 → next due date.
"""
from __future__ import annotations

from datetime import timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from app.bootstrap import get_bus
from app.bus import Caller
from app.features.goals.service import InvalidStateError, NotFoundError
from app.features.recall.commands import GetCard, GradeCard, NextDueCard
from src.core import config

PATTERN = r"^card:\d+:(show|again|hard|good|easy)$"
GRADE_LABELS = (("again", "Quên"), ("hard", "Khó"), ("good", "Được"), ("easy", "Dễ"))


def show_keyboard(card_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("Xem đáp án", callback_data=f"card:{card_id}:show")]])


def grade_keyboard(card_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f"card:{card_id}:{g}")
                                  for g, label in GRADE_LABELS]])


def awake(hour: int) -> bool:
    return config.RECALL_START_HOUR <= hour < config.RECALL_END_HOUR


async def send_due(bot, chat_id: int, uid: int, hour_local: int) -> int:
    """Tick step: ask at most one due card (outside quiet hours). Returns messages sent."""
    if not awake(hour_local):
        return 0
    card = await get_bus().dispatch(NextDueCard(), Caller(uid, "admin"))
    if card is None:
        return 0
    await bot.send_message(chat_id, f"🧠 Ôn bài: {card.question}", reply_markup=show_keyboard(card.id))
    return 1


def no_due() -> str:
    return (f"Chưa có thẻ nào đến hạn. Bot tự hỏi từ {config.RECALL_START_HOUR}h đến {config.RECALL_END_HOUR}h "
            "khi có thẻ đến hạn; ngoài giờ đó gõ /quiz.")


def local_time(utc_naive) -> str:
    """Cards store naive UTC; show the bot machine's local time, the clock the tick uses."""
    return utc_naive.replace(tzinfo=timezone.utc).astimezone().strftime("%H:%M ngày %d/%m")


async def cmd_quiz(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/quiz: ask the next due card now, any hour (the tick keeps its quiet hours)."""
    from src.bot.handler import UNLINKED, _reply
    from src.bot.scheduler import owner_id
    import asyncio
    if update.effective_user.id != config.ALLOWED_USER_ID:
        return                                    # strangers are ignored, like every other command
    uid = await asyncio.to_thread(owner_id)
    if uid is None:
        await _reply(update.message, UNLINKED)
        return
    card = await get_bus().dispatch(NextDueCard(resend_waiting=True), Caller(uid, "admin"))
    if card is None:
        await update.message.reply_text(no_due())
        return
    await update.message.reply_text(f"🧠 Ôn bài: {card.question}", reply_markup=show_keyboard(card.id))


async def on_card_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    from src.bot.scheduler import owner_id
    import asyncio
    q = update.callback_query
    await q.answer()
    if update.effective_user.id != config.ALLOWED_USER_ID:
        return
    uid = await asyncio.to_thread(owner_id)
    if uid is None:
        return
    _, card_id, action = q.data.split(":")
    me = Caller(uid, "admin")
    try:
        if action == "show":
            card = await get_bus().dispatch(GetCard(card_id=int(card_id)), me)
            await q.edit_message_text(f"🧠 {card.question}\n\n💡 {card.answer}", reply_markup=grade_keyboard(card.id))
            return
        card = await get_bus().dispatch(GradeCard(card_id=int(card_id), grade=action), me)
        label = dict(GRADE_LABELS)[action]
        await q.edit_message_text(f"🧠 {card.question}\n\n💡 {card.answer}\n\n{label} → ôn lại sau {f'{card.interval_days} ngày' if card.interval_days else '10 phút'}.")
    except InvalidStateError as exc:
        card = await get_bus().dispatch(GetCard(card_id=int(card_id)), me)
        if card.status == "active" and card.due_at:   # an older message for a card graded since (QC 2026-12-26)
            await q.edit_message_text(f"🧠 {card.question}\n\nThẻ này đã chấm rồi, hẹn ôn lại lúc {local_time(card.due_at)}.")
        else:
            await q.edit_message_text(f"Không làm được: {exc}")
    except NotFoundError as exc:
        await q.edit_message_text(f"Không làm được: {exc}")
