import asyncio
import re

from telegram.error import BadRequest, NetworkError, TimedOut
from telegram import Update
from telegram.ext import ApplicationBuilder, CallbackQueryHandler, CommandHandler, MessageHandler, ContextTypes, filters

from app.bootstrap import get_bus
from app.bus import Caller, Command, Forbidden
from app.features.knowledge.commands import Ask, IngestFolder
from app.features.planner.commands import EndPlanner, PlannerReply, PlannerStatus, StartPlanner
from src.core import config
from src.core.logger import get_logger
from src.bot import scheduler

log = get_logger("bot")

UNLINKED = ("Bot chưa được gắn với tài khoản app của bạn nên chưa đọc được ghi chú. "
            "Đặt BOT_OWNER_USERNAME bằng username của bạn trong .env của bot rồi khởi động lại.")


async def caller(update: Update) -> Caller:
    """Telegram user → bus caller. The owner is admin, mapped to their app user; anyone else is refused by the bus."""
    uid = update.effective_user.id
    if uid != config.ALLOWED_USER_ID:
        return Caller(id=uid, role="guest")
    # shortcut: owner = ALLOWED_USER_ID ↔ BOT_OWNER_USERNAME until the Telegram↔user link table (phase 2);
    # without BOT_OWNER_USERNAME the Telegram id is used; _run turns knowledge commands away (no app user).
    owner = await asyncio.to_thread(scheduler.owner_id)
    return Caller(id=owner or uid, role="admin")


async def _run(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cmd: Command, progress: str | None = None) -> None:
    """Send one command through the bus and reply. Slow work runs in a thread, so reminders keep ticking."""
    bus = ctx.application.bot_data["bus"]
    me = await caller(update)
    if me.role == "admin" and me.id == update.effective_user.id and isinstance(cmd, (Ask, IngestFolder)):
        # owner not mapped to an app user: notes would be searched under the Telegram id and "not found" would lie
        await _reply(update.message, UNLINKED)
        return
    if progress and me.role == "admin":        # only the owner sees "working…"; the bus still decides permission
        try:
            await update.message.reply_text(progress)
        except NetworkError:                   # TimedOut included: the hint is optional, the command still runs
            log.warning("could not send the progress hint; running the command anyway", exc_info=True)
    try:
        result = await bus.dispatch(cmd, me)
    except Forbidden:
        return                                   # same as the old _guard: ignore strangers silently (bus logged it)
    await _reply(update.message, _render(result))


async def _reply(message, text: str) -> None:
    """Send with Markdown; plain if Telegram rejects the Markdown. A connect error (nothing was sent) gets one
    retry after a second (TG-6: TLS drop on the server). TimedOut is not retried: the message may have arrived."""
    for attempt in (1, 2):
        try:
            try:
                await message.reply_text(tg_markdown(text), parse_mode="Markdown")
            except BadRequest:                 # LLM text with a stray * or _ is not valid Markdown: send it plain
                await message.reply_text(text)
            return
        except TimedOut:
            raise
        except NetworkError:
            if attempt == 2:
                raise
            log.warning("telegram send failed, retrying once", exc_info=True)
            await asyncio.sleep(1)


def tg_markdown(text: str) -> str:
    """Telegram's legacy Markdown italicises QC_test_B; escape underscores inside words (titles, snake_case),
    keep _italic_ that has spaces around it. '[' opens a link in legacy Markdown, which ate the citation
    brackets ("[1]" showed as "1"); the bot sends no links, so every '[' is escaped (QC 2026-12-26)."""
    return re.sub(r"(?<=[^\W_])_(?=[^\W_])", r"\_", text).replace("[", r"\[")


def _render(result) -> str:
    if isinstance(result, str):
        return result
    if isinstance(result, dict) and "indexed" in result:           # IngestFolder
        lines = ["*Ingest complete*", f"Indexed: {result['indexed']}  Skipped: {result['skipped']}"]
        if result["errors"]:
            lines.append("Errors:\n" + "\n".join(result["errors"]))
        return "\n".join(lines)
    if isinstance(result, dict) and "message" in result:             # planner replies
        return result["message"]
    return result.message                                            # AskOut


def _planner(kind: str):
    async def cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        await _run(update, ctx, StartPlanner(kind=kind))
    return cmd


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await _run(update, ctx, PlannerStatus())


async def cmd_done(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await _run(update, ctx, EndPlanner())


async def cmd_ask(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    question = " ".join(ctx.args)
    if not question:
        await update.message.reply_text("Usage: /ask <your question>")
        return
    await _run(update, ctx, Ask(question=question[:2000]), progress="Searching...")


async def cmd_ingest(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await _run(update, ctx, IngestFolder(), progress="Indexing files...")


async def on_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await _run(update, ctx, PlannerReply(text=update.message.text or ""))


async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE):
    """Log any exception from a handler or from polling (e.g. network down), with traceback."""
    log.error("bot error (handler or polling)", exc_info=ctx.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text("Sorry, something went wrong. Please try again.")
        except Exception:  # replying can fail too (e.g. network down); never raise from here
            log.warning("could not send error reply", exc_info=True)


def build_app():
    app = (ApplicationBuilder().token(config.TELEGRAM_BOT_TOKEN)
           .post_init(scheduler.start).post_shutdown(scheduler.stop).build())
    app.bot_data["bus"] = get_bus()
    app.add_handler(CommandHandler("daily", _planner("daily")))
    app.add_handler(CommandHandler("evening", _planner("evening")))
    app.add_handler(CommandHandler("weekly", _planner("weekly")))
    app.add_handler(CommandHandler("monthly", _planner("monthly")))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("done", cmd_done))
    app.add_handler(CommandHandler("ask", cmd_ask))
    app.add_handler(CommandHandler("ingest", cmd_ingest))
    app.add_handler(CallbackQueryHandler(scheduler.on_reminder_button, pattern=r"^task:\d+:(done|ext\d+)$"))
    from src.bot import recall
    app.add_handler(CallbackQueryHandler(recall.on_card_button, pattern=recall.PATTERN))
    app.add_handler(CommandHandler("quiz", recall.cmd_quiz))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.add_error_handler(on_error)
    return app
