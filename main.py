import sys
from src.core.logger import get_logger
from src.core.db import init_db

log = get_logger("main")


def _validate_config():
    from src.core import config
    errors = []
    if not config.JWT_SECRET:
        errors.append("JWT_SECRET is not set — generate one: python311 -c \"import secrets; print(secrets.token_hex(32))\"")
    if len(config.JWT_SECRET) < 32:
        errors.append("JWT_SECRET is too short — minimum 32 characters")
    if not config.DEEPSEEK_API_KEY:
        log.warning("DEEPSEEK_API_KEY is not set — LLM features will fail")
    if errors:
        for e in errors:
            log.error(f"Config error: {e}")
        sys.exit(1)


def run_bot():
    from src.bot.handler import build_app
    log.info("starting Telegram bot (polling mode)")
    app = build_app()
    app.run_polling(drop_pending_updates=True)


def run_web():
    import uvicorn
    from src.core.config import HOST, HTTPS_CERT_FILE, HTTPS_KEY_FILE
    ssl_kwargs = {}
    if HTTPS_CERT_FILE and HTTPS_KEY_FILE:
        ssl_kwargs = {"ssl_certfile": HTTPS_CERT_FILE, "ssl_keyfile": HTTPS_KEY_FILE}
        log.info("starting web UI at https://%s:8000 (TLS enabled)", HOST)
    else:
        log.info("starting web UI at http://%s:8000", HOST)
    from src.web.app import app
    uvicorn.run(app, host=HOST, port=8000, **ssl_kwargs)


def _owner():
    """The CLI's caller: the owner (BOT_OWNER_USERNAME) or else the first admin."""
    from sqlmodel import Session, select
    from app.bus import Caller
    from src.core import config
    from src.core.db import get_engine
    from src.core.models import User
    with Session(get_engine()) as s:
        q = select(User).where(User.role == "admin", User.deleted == 0)
        if config.BOT_OWNER_USERNAME:
            q = q.where(User.username == config.BOT_OWNER_USERNAME)
        admin = s.exec(q.order_by(User.id)).first()
    if admin is None:
        sys.exit("no admin user: create one first")
    return Caller(admin.id, "admin")


def _dispatch_as_admin(cmd):
    import asyncio
    from app.bootstrap import get_bus
    return asyncio.run(get_bus().dispatch(cmd, _owner()))


def run_agent(text: str):
    """E1.1 try-out: one turn of the tool agent as the owner (real DeepSeek; writes go to your DB)."""
    from datetime import date
    from app.features.agent import graph
    out = graph.run(_owner(), text, graph.deepseek(), date.today().isoformat())
    sys.stdout.reconfigure(encoding="utf-8")   # Windows consoles default to cp1252; answers are often Vietnamese
    print(out["answer"])
    if out["tools"]:
        print(f"\nTools: {', '.join(out['tools'])}")


def run_ingest():
    from app.features.knowledge.commands import IngestFolder
    r = _dispatch_as_admin(IngestFolder())
    print(f"Indexed: {r['indexed']}  Skipped: {r['skipped']}  Errors: {len(r['errors'])}")
    for e in r["errors"]:
        print(f"  {e}")


def run_ingest_demo():
    from app.features.knowledge.commands import IngestFolder
    from src.core import config
    r = _dispatch_as_admin(IngestFolder(path=str(config.BASE_DIR / "data" / "demo"), kb="demo"))
    print(f"Demo notes indexed: {r['indexed']}  Skipped: {r['skipped']}  Errors: {len(r['errors'])}")


def run_demo_reset():
    from src.core import services
    print(f"Demo accounts removed: {services.demo.reset()}")


def run_ask(question: str):
    from src.core.query import ask
    result = ask(question)
    print(result["answer"])
    if result["sources"]:
        print(f"\nSources: {', '.join(result['sources'])}")


def run_both():
    from src.core import config
    log.info("starting web UI + Telegram bot in one process, one event loop (S4)")
    config.RUN_BOT_IN_WEB = True
    run_web()


def run_migrate():
    from src.core.migrate import run
    count = run()
    print(f"Migrations applied: {count}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "both"

    if cmd == "migrate":
        run_migrate()
    elif cmd == "demo-reset":
        init_db()
        run_demo_reset()
    elif cmd in ("bot", "web", "both", "ingest", "ingest-demo", "ask", "agent"):
        _validate_config()
        init_db()
        if cmd == "bot":
            run_bot()
        elif cmd == "web":
            run_web()
        elif cmd == "both":
            run_both()
        elif cmd == "ingest":
            run_ingest()
        elif cmd == "ingest-demo":
            run_ingest_demo()
        elif cmd == "ask" and len(sys.argv) > 2:
            run_ask(" ".join(sys.argv[2:]))
        elif cmd == "agent" and len(sys.argv) > 2:
            run_agent(" ".join(sys.argv[2:]))
    else:
        print("Usage:")
        print("  python main.py both         — start Telegram bot + web UI together (default)")
        print("  python main.py bot          — start Telegram bot only")
        print("  python main.py web          — start web UI only  (http://localhost:8000)")
        print("  python main.py ingest       — index all JSON files in data/raw/")
        print('  python main.py ask "..."    — ask a question (CLI mode)')
        print('  python main.py agent "..."  — one turn of the tool agent as the owner (E1.1)')
        print("  python main.py migrate      — apply pending DB migrations")
        print("  python main.py ingest-demo  — index data/demo/ into the demo collection (RAG for non-owners)")
        print("  python main.py demo-reset   — delete all demo accounts and their data now")
