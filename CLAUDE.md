# AI Assistant — Planning Coach

> **For Claude:** Read `PROJECT.md` for full tech stack, architecture, DB schema, and API reference.
> Read `RULES.md` for conventions and constraints to follow when editing this project.
> **Before any task, read `claude/MINDSET.md`** — owner's knowledge map, principles, and the 🟢🟡🔴 traffic-light rule (what to build alone, what needs a lesson in `claude/LEARNING.md`, what must stop as a question in `claude/QUESTIONS.md`). Unattended runs: feature branch only, never push/deploy, end with `claude/sessions/YYYY-MM-DD.md`.

Personal AI assistant running as a Telegram bot + web UI. Acts as a planning coach: monthly → weekly → daily → evening check-in. Built to be extended with new modules (journaling, learning, etc.).

## How to Run

```bash
python311 main.py bot        # start Telegram bot (polling mode)
python311 main.py ingest     # index all JSON files in data/raw/
python311 main.py ask "..."  # one-shot RAG query (CLI)
python311 main.py migrate    # apply pending data/migrations/*.sql
python311 -m pytest          # unit + API tests on a temp SQLite DB (pip install -r requirements-dev.txt)
```

**Always use `python311`**, not `python`. Two Python installs exist via Scoop; packages are in `python311`.

## Stack

| Layer | Technology |
|---|---|
| LLM | DeepSeek API via `OpenAILike` (NOT `OpenAI` — model name not in OpenAI list) |
| RAG | LlamaIndex |
| Vector store | ChromaDB embedded (Windows) / Qdrant Docker (Linux) — swap via `VECTOR_BACKEND` env var |
| Embeddings | `BAAI/bge-small-en-v1.5` via sentence-transformers (local, no API cost) |
| Storage | SQLite (`data/sqlite/app.db`) |
| Chat | Telegram Bot API, polling mode (no public IP needed) |

## Project Structure

```
src/core/        — shared infrastructure, never import modules from here
  config.py      — all env vars and constants
  logger.py      — get_logger(name) → writes to data/logs/app.log + console
  db.py          — engine, session, _to_dict, init_db ONLY (stripped to ~60 lines)
  models.py      — SQLModel table definitions (11 tables; must mirror data/migrations, see RULES.md)
  auth.py        — JWT, bcrypt, TOTP, FastAPI Depends factories
  migrate.py     — raw sqlite3 migration runner
  llm.py         — DeepSeek client singleton via OpenAILike
  embedder.py    — HuggingFace embedding singleton
  vector_store.py — ChromaDB/Qdrant adapter (only file that changes per backend)
  ingest.py      — JSON file → chunks → vector store (dedup by file hash)
  query.py       — RAG: retrieve top-k chunks → LLM answer

  services/      — domain service layer (OOP, stateless singletons + DI factories)
    __init__.py  — singleton instances + get_*_service() FastAPI Depends factories
    user_service.py      — UserService (user CRUD + TTL cache)
    token_service.py     — TokenService (revocation + refresh) + TotpService
    plan_service.py      — PlanService + ConversationService
    knowledge_service.py — KnowledgeService
    goal_service.py      — GoalService (goals, goal_tasks, progress_logs) + compute_pace

src/tools/       — pure tools with pydantic in/out (goal_tools.py); called by web API, later agent + MCP

src/bot/         — Telegram interface
  handler.py     — async command/message handlers
  formatter.py   — Telegram Markdown helpers

src/modules/     — one file per use case
  (planner moved to app/features/planner/: coach.py chat → JSON → board.py plan_items/goal_tasks)

src/web/
  app.py         — FastAPI app: routes use Depends(get_*_service) for DI
  goals_api.py   — /api/goals, /api/tasks (E0.2), scoped by the caller's user_id
  static/
    index.html   — single-page UI (vanilla JS, dark theme)

data/
  raw/           — JSON knowledge files (NOT git-tracked)
  chroma_db/     — ChromaDB persistence (NOT git-tracked)
  sqlite/app.db  — all plans, tasks, conversations (NOT git-tracked)
  logs/app.log   — rotating log file (NOT git-tracked)
  migrations/    — NNN_description.sql migration files
```

## Key Conventions

**Adding a new module** (e.g., journaling):
1. Create `src/modules/journal.py`
2. Add handler functions in `src/bot/handler.py`
3. Register commands in `app/bootstrap.py` (bus) and `build_app` in `src/bot/handler.py`
4. Add API routes in `src/web/app.py` — inject services via `Depends(get_*_service)`
5. If new DB tables: add model to `src/core/models.py` + new service file in `src/core/services/`
6. Do NOT add domain functions to `db.py` — they belong in a service class

**Service layer** — all domain logic is in `src/core/services/`:
- Route handlers: `users: UserService = Depends(get_user_service)`
- Elsewhere (auth.py, planner.py): `from src.core import services` → `services.users.get(...)`

**SQLite tables** must always have these columns:
```sql
created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
deleted     INTEGER  DEFAULT 0
```
- Soft delete: `UPDATE SET deleted=1` — always filter `WHERE deleted=0`
- Hard delete: `DELETE FROM` — only for cleanup/GDPR

**Vector store swap** (Windows → Linux):
- Set `VECTOR_BACKEND=qdrant` in `.env`
- Run `docker run -p 6333:6333 qdrant/qdrant`
- Zero code changes needed

## Environment Variables (`.env`)

```
DEEPSEEK_API_KEY=...
TELEGRAM_BOT_TOKEN=...       # from @BotFather
ALLOWED_USER_ID=...          # from @userinfobot — only this user can chat with the bot
VECTOR_BACKEND=chroma        # or "qdrant"
QDRANT_URL=http://localhost:6333
```

## Known Gotchas

- **DeepSeek needs `OpenAILike`** — `llama_index.llms.openai.OpenAI` rejects `deepseek-chat` as an unknown model. Use `llama_index.llms.openai_like.OpenAILike` with `is_chat_model=True, context_window=65536`.
- **Scoop Python conflict** — `python` points to a broken install; `python311` is the working one.
- **Telegram Markdown** — use `parse_mode="Markdown"` on all replies; escape special chars if needed.
- **Session state** — planning chats are in-memory in `app/features/planner/commands.py` (`_sessions`, one per user, shared by Telegram and web). Restarting clears unfinished chats; saved plans live in the DB.

## Logs

```bash
# tail the log in real time
Get-Content data/logs/app.log -Wait -Tail 50
```

Log levels: INFO to console + file, DEBUG to file only.

## Docs

All diagrams and reference docs live in `claude/`:

| File | Contents |
|---|---|
| `claude/flowchart.md` | Full system flowchart (Mermaid) |
