# AI Assistant — Personal Planning Coach

A self-hosted AI assistant for personal planning and knowledge management. Runs on a home server with no cloud subscription beyond the DeepSeek API. Two interfaces: a Telegram bot for daily use and a web UI for richer interaction.

---

## Problem (locked 2026-12-01)

> **A "work butler" for procrastinators.** Procrastinators often find out they will miss a deadline only when it is too late. For example, someone studies too little for an exam and fails it. The butler tracks **real progress against the deadline**, in both hours and units such as chapters. It **nudges at the right moment** and **re-plans** when you fall behind.

**Why not Google Calendar or a one-shot AI plan?** Calendar does not know how much you have *actually* done. A chat assistant gives you a plan once and then stays silent. The butler is **stateful** (it remembers progress), **proactive** (it messages first) and **deadline-aware** (it warns you early).

**Who it is for**
- People who procrastinate, juggle many goals, or work against deadlines: students preparing for exams, busy people.
- v1 users: the owner plus people the owner approves. Sign-up needs admin approval (*planned*).
- Recruiters use a limited demo account. It has a daily question quota and is reset nightly.

**Data.** Everything comes from the user:
- Goals: title, deadline, total units.
- Tasks: estimated minutes, start time.
- Progress logs: minutes spent, units done, reason for delay, number of extensions.

Phase 1 uses no external dataset. Evaluation runs on about 50 simulated scenarios, some on track and some slipping.

**When it nudges**
- **Near the end of a task:** for a 40-minute task, at minute 30 it asks "10 min left, done?". If not, it offers an extension and shifts later tasks. If you are on track, it stays silent.
- **When you start your computer** (Windows/Linux): today's tasks and deadline status.
- **When your pace is too slow to make the deadline:** an early warning with options.

**5 example interactions**
1. "Probability exam on 20/12, 8 chapters. Make me a study plan."
2. *(The task "Review chapter 3" is planned for 40 min. At minute 30:)* "10 min left, done?" → "not yet" → "Extend by 15 min? *Read paper* will move 15 min later."
3. *(When you start your computer)* "3 tasks today. Exam in 6 days. You are 1 chapter behind (need 1/day, doing 0.5)."
4. "Am I on track or behind?" → answered in hours and chapters.
5. "How many times did I extend this week, which tasks were late, and why?"

**Success metrics**
- Percentage of slipping goals that get a warning at least N days before the deadline.
- Percentage of tasks finished within their estimate, including extensions.
- Number of extensions per week.

**Roadmap**
| Phase | Focus |
|---|---|
| 1a | Core: goals with deadlines → tasks with durations → end-of-task nudge and extension → pace tracking and early warning (server, Telegram, web) |
| 1b | Face: a small always-on-top desktop bot (Windows/Linux) for the startup summary, timer nudges and quick questions. It calls the same API. |
| 2 | Schedule backwards from a deadline when a priority task needs more time |
| 3 / v2 | Web search and external AI APIs through the desktop bot, multiple goals, Google Calendar sync, a content/channel idea-review assistant |

The detailed plan is in `../PLAN-2026-11-10.md`, sections B and E. Deployment (B1–B5) comes before the agent work (E).

---

## Features

- **Planning coach** — guided sessions for monthly, weekly, daily, and evening review
- **Free chat** — general-purpose AI conversation
- **Knowledge base** — index your own documents (JSON) and query them with RAG
- **Web UI** — browser interface with dark theme, accessible from any device on your network
- **Telegram bot** — chat commands, no browser needed
- **Multi-user** — family-friendly with `admin` and `member` roles
- **2FA** — optional TOTP (Google Authenticator) per user
- **Secure auth** — bcrypt passwords, JWT + refresh token session, login rate limiting

---

## Prerequisites

- Python 3.11 (`python311` on this machine via Scoop)
- A [DeepSeek API key](https://platform.deepseek.com/)
- A Telegram bot token (from [@BotFather](https://t.me/BotFather)) — optional if only using web UI
- Your Telegram user ID (from [@userinfobot](https://t.me/userinfobot)) — optional

---

## Setup

**1. Install dependencies**

```powershell
python311 -m pip install -r requirements.txt
```

**2. Configure environment**

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

```env
DEEPSEEK_API_KEY=your_key_here
TELEGRAM_BOT_TOKEN=your_token_here   # optional
ALLOWED_USER_ID=123456789            # optional — your Telegram user ID

JWT_SECRET=                          # generate below
```

Generate a JWT secret:
```powershell
python311 -c "import secrets; print(secrets.token_hex(32))"
```

**3. Create the first admin account**

```powershell
python311 scripts/create_user.py --username khai --password yourpassword --role admin
```

Other people can request an account at `/signup`. The request stays `pending` (no login) until the owner approves it in **Admin > Users**; the owner also gets a Telegram message. Recruiters can click **Try demo** on the login page: a throwaway account with sample data, a daily question limit, wiped every night at `DEMO_RESET_HOUR` (default 04:00). Run `python311 main.py ingest-demo` once so the demo has sample notes to search.

**4. Apply database migrations**

```powershell
python311 main.py migrate
```

---

## Running

```powershell
# Web UI only — http://localhost:8000
python311 main.py web

# Telegram bot only
python311 main.py bot

# Both together (bot runs as a background thread)
python311 main.py both
```

---

## Usage

### Web UI

Open `http://localhost:8000` and sign in. The sidebar gives access to all features. Admin users see an extra **Admin** section for managing other users.

### Telegram Bot

| Command | What it does |
|---|---|
| `/start` | Show available commands |
| `/monthly` | Start a monthly planning session |
| `/weekly` | Start a weekly planning session |
| `/daily` | Start a daily planning session |
| `/evening` | Start an evening check-in |
| `/ask <question>` | Search the knowledge base |

### Knowledge Base

Put `.json` files in `data/raw/`, then:

```powershell
python311 main.py ingest
```

Documents are chunked, embedded locally (no API cost), and stored in ChromaDB. Query them from the web UI or Telegram with `/ask`.

### User Management

```powershell
# Create a user
python311 scripts/create_user.py --username alice --password secret --role member

# Apply DB migrations after updates
python311 main.py migrate
```

---

## Configuration

All settings live in `.env`. See `.env.example` for the full list.

| Variable | Default | Description |
|---|---|---|
| `DEEPSEEK_API_KEY` | — | Required |
| `TELEGRAM_BOT_TOKEN` | — | Required for bot |
| `ALLOWED_USER_ID` | — | Telegram user ID allowed to use the bot |
| `JWT_SECRET` | — | Required — random 32-byte hex string |
| `JWT_EXPIRY_HOURS` | `24` | Access token lifetime |
| `REFRESH_TOKEN_EXPIRY_DAYS` | `30` | Refresh token lifetime |
| `LOGIN_MAX_ATTEMPTS` | `5` | Failed logins before lockout |
| `LOGIN_LOCKOUT_MINUTES` | `15` | Lockout duration |
| `TOTP_ISSUER` | `AI Assistant` | Name shown in authenticator apps |
| `VECTOR_BACKEND` | `chroma` | `chroma` (Windows) or `qdrant` (Docker) |
| `ENVIRONMENT` | `dev` | `prod` enables secure cookies + HSTS |

### Switching to Qdrant (Linux/Docker)

```env
VECTOR_BACKEND=qdrant
QDRANT_URL=http://localhost:6333
```

```bash
docker run -p 6333:6333 qdrant/qdrant
```

No code changes needed.

---

## Production Deployment

Set `ENVIRONMENT=prod` in `.env` to enable the `Secure` cookie flag and HSTS headers.

Recommended: expose via **Cloudflare Tunnel** — free TLS, no port forwarding, works on a home connection.

```bash
cloudflared tunnel run <tunnel-name>
```

---

## Project Structure

```
src/
  core/       — shared infrastructure (db, auth, llm, embeddings, vector store)
  bot/        — Telegram interface
  modules/    — feature logic (planner, ...)
  web/        — FastAPI app + static HTML

data/
  raw/        — your JSON knowledge files (not tracked by git)
  sqlite/     — SQLite database (not tracked by git)
  chroma_db/  — ChromaDB embeddings (not tracked by git)
  logs/       — rotating log file (not tracked by git)
  migrations/ — SQL migration files

scripts/
  create_user.py   — admin CLI for account creation
  gen_cert.py      — generate self-signed TLS cert for local HTTPS
```

---

## Stack

| | |
|---|---|
| LLM | DeepSeek (`deepseek-chat`) |
| RAG | LlamaIndex |
| Embeddings | `BAAI/bge-small-en-v1.5` (local) |
| Vector store | ChromaDB / Qdrant |
| Database | SQLite + SQLModel ORM |
| Web | FastAPI + Uvicorn |
| Bot | python-telegram-bot |
| Auth | bcrypt + JWT + TOTP |

---

## Logs

```powershell
Get-Content data/logs/app.log -Wait -Tail 50
```
