from telegram import Update
from telegram.ext import ApplicationBuilder, CallbackQueryHandler, CommandHandler, MessageHandler, ContextTypes, filters

from app.bootstrap import build_bus
from app.bus import Caller, Command, Forbidden
from app.features.knowledge.commands import Ask, Ingest
from app.features.planner.commands import EndPlanner, PlannerReply, PlannerStatus, StartPlanner
from src.core import config
from src.core.logger import get_logger
from src.bot import scheduler

log = get_logger("bot")


def caller(update: Update) -> Caller:
    """Telegram user → bus caller. The owner is admin; anyone else is refused by the bus."""
    uid = update.effective_user.id
    # shortcut: Caller.id is the Telegram id and "owner" is ALLOWED_USER_ID until the Telegram↔user link table (S7, 🔴).
    return Caller(id=uid, role="admin" if uid == config.ALLOWED_USER_ID else "guest")


async def _run(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cmd: Command, progress: str | None = None) -> None:
    """Send one command through the bus and reply. Slow work runs in a thread, so reminders keep ticking."""
    bus = ctx.application.bot_data["bus"]
    me = caller(update)
    if progress and me.role == "admin":        # only the owner sees "working…"; the bus still decides permission
        await update.message.reply_text(progress)
    try:
        msg = await bus.dispatch(cmd, me)
    except Forbidden:
        return                                   # same as the old _guard: ignore strangers silently (bus logged it)
    await update.message.reply_text(msg, parse_mode="Markdown")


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
    await _run(update, ctx, Ingest(), progress="Indexing files...")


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
    app.bot_data["bus"] = build_bus()
    app.add_handler(CommandHandler("daily", _planner("daily")))
    app.add_handler(CommandHandler("evening", _planner("evening")))
    app.add_handler(CommandHandler("weekly", _planner("weekly")))
    app.add_handler(CommandHandler("monthly", _planner("monthly")))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("done", cmd_done))
    app.add_handler(CommandHandler("ask", cmd_ask))
    app.add_handler(CommandHandler("ingest", cmd_ingest))
    app.add_handler(CallbackQueryHandler(scheduler.on_reminder_button, pattern=r"^task:\d+:(done|ext\d+)$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.add_error_handler(on_error)
    return app
