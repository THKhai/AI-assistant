import asyncio
import re
import uuid
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

from cachetools import TTLCache
from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, HTTPException, Request, Form, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.middleware.base import BaseHTTPMiddleware

from src.core import config, services
from src.core.auth import (
    require_auth, require_api_auth, require_api_user, require_api_role,
    verify_password, hash_password,
    issue_token, revoke_token,
    issue_refresh_token, validate_refresh_token, revoke_refresh_token,
    set_auth_cookie, clear_auth_cookie,
    set_refresh_cookie, clear_refresh_cookie,
    setup_totp, enable_totp, disable_totp, is_totp_enabled, verify_totp,
    issue_totp_temp_token, validate_totp_temp_token,
    set_totp_pending_cookie, clear_totp_pending_cookie,
    security_headers_middleware,
)
from src.core.llm import get_llm
from src.core.logger import get_logger
from src.core.services import (
    UserService, TokenService, ConversationService, QuotaExceeded,
    get_user_service, get_token_service, get_conversation_service,
)

app = FastAPI(
    title="AI Assistant",
    # the schema maps every route, admin ones included; opt in with API_DOCS=1 on a dev box only
    docs_url="/docs" if config.API_DOCS else None,
    redoc_url="/redoc" if config.API_DOCS else None,
    openapi_url="/openapi.json" if config.API_DOCS else None,
)
log = get_logger("web")

app.add_middleware(BaseHTTPMiddleware, dispatch=security_headers_middleware)

# E0.2 butler core: goals / tasks / progress / pace
from app.features.goals.api import register_error_handlers, router as goals_router  # noqa: E402
app.include_router(goals_router)
from app.features.recall.api import router as recall_router  # noqa: E402
app.include_router(recall_router)
from app.features.planner.api import router as planner_router  # noqa: E402
app.include_router(planner_router)
register_error_handlers(app)

STATIC_DIR = Path(__file__).parent / "static"



def _api_error(exc: Exception) -> dict:
    try:
        body = getattr(exc, "body", None)
        if isinstance(body, dict):
            detail = body.get("error", {}).get("message", str(exc))
            code = getattr(exc, "status_code", None)
            msg = f"API {code}: {detail}" if code else detail
        else:
            msg = str(exc)
    except Exception:
        msg = str(exc)
    log.error(f"LLM error: {msg}")
    return {"message": f"Error: {msg}", "error": True}


def _client_ip(request: Request) -> str:
    return request.headers.get("CF-Connecting-IP") or (request.client.host if request.client else "unknown")


# ── B4: who may do what ──
# admin = owner: legacy planner, personal knowledge base, no quota.
# member = approved sign-up, demo = "Try demo" account: goals/tasks (scoped by user_id),
#   free chat (history namespaced by user id), RAG over the sample demo collection only.
# demo also: daily LLM quota, short answers, no password/TOTP changes.

require_owner = require_api_role("admin")


def _caller(user: dict = Depends(require_api_user)) -> dict:
    row = services.users.get(user["username"])
    if not row:
        raise HTTPException(status_code=401, detail="unauthorized")
    return row


def _no_demo(user: dict = Depends(require_api_user)) -> dict:
    if user["role"] == "demo":
        raise HTTPException(status_code=403, detail="Not available in the demo.")
    return user


def _charge_llm(caller: dict) -> int | None:
    """Count one LLM call for demo accounts (429 when over quota). Returns the answer-length cap."""
    if caller["role"] != "demo":
        return None
    try:
        services.demo.charge(caller["id"])
    except QuotaExceeded as e:
        raise HTTPException(status_code=429, detail=str(e))
    return config.DEMO_MAX_TOKENS


# shortcut: per-IP counters live in RAM (reset on restart, one process only); move to SQLite if the web runs >1 worker
_ip_hits: TTLCache = TTLCache(maxsize=4096, ttl=3600)


def _over_ip_limit(kind: str, ip: str, limit: int) -> bool:
    key = (kind, ip)
    _ip_hits[key] = _ip_hits.get(key, 0) + 1
    return _ip_hits[key] > limit


def _notify_owner(text: str) -> None:
    """Best effort Telegram message to the owner. Never logs the URL (it contains the bot token)."""
    if not (config.TELEGRAM_BOT_TOKEN and config.ALLOWED_USER_ID):
        return
    import httpx
    try:
        httpx.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
                   json={"chat_id": config.ALLOWED_USER_ID, "text": text}, timeout=10)
    except Exception as e:
        log.warning(f"owner notify failed: {type(e).__name__}")


@app.exception_handler(HTTPException)
async def _http_error(request: Request, exc: HTTPException):
    # 429 also carries message/error so the chat UI shows it like any other reply
    if exc.status_code == 429:
        return JSONResponse({"detail": exc.detail, "message": exc.detail, "error": True}, status_code=429)
    from fastapi.exception_handlers import http_exception_handler
    return await http_exception_handler(request, exc)


# ── Health ──

@app.get("/health")
def health():
    return {"status": "ok"}


# ── Auth routes (public) ──

@app.get("/login", response_class=HTMLResponse)
def login_page(error: str = ""):
    err = f'<p class="error">{escape(error)}</p>' if error else ""
    return HTMLResponse(_login_html(err))


@app.post("/login")
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    users: UserService = Depends(get_user_service),
):
    ip = _client_ip(request)
    _FAIL = "Invalid credentials."
    _LOCK = f"Too many failed attempts. Try again in {config.LOGIN_LOCKOUT_MINUTES} minutes."

    if users.is_locked(username):
        log.warning(f"login blocked (rate limit) '{username}' from {ip}")
        return RedirectResponse(f"/login?error={_LOCK}", status_code=303)

    user = users.get(username)
    if not user or user["deleted"] or not verify_password(password, user["password_hash"]):
        users.increment_failed_login(username)
        log.warning(f"login failed for '{username}' from {ip}")
        return RedirectResponse(f"/login?error={_FAIL}", status_code=303)

    if user.get("status", "approved") != "approved":
        log.info(f"login refused ({user.get('status')}): '{username}' from {ip}")
        msg = "Your account is waiting for approval." if user.get("status") == "pending" else "Your sign-up was not approved."
        return RedirectResponse(f"/login?error={msg}", status_code=303)

    if is_totp_enabled(username):
        temp = issue_totp_temp_token(username)
        response = RedirectResponse("/login/totp", status_code=303)
        set_totp_pending_cookie(response, temp)
        return response

    users.reset_failed_login(username)
    response = RedirectResponse("/", status_code=303)
    set_auth_cookie(response, issue_token(username))
    set_refresh_cookie(response, issue_refresh_token(username))
    log.info(f"login ok: '{username}' from {ip}")
    return response


@app.post("/login/demo")
def login_demo(request: Request):
    ip = _client_ip(request)
    if not config.DEMO_ENABLED:
        return RedirectResponse("/login?error=The demo is turned off.", status_code=303)
    if _over_ip_limit("demo", ip, config.DEMO_PER_IP_HOURLY):
        log.warning(f"demo login rate-limited from {ip}")
        return RedirectResponse("/login?error=Too many demo sessions. Try again in an hour.", status_code=303)
    username = services.demo.create_account()
    response = RedirectResponse("/", status_code=303)
    set_auth_cookie(response, issue_token(username))  # no refresh token: demo lives one JWT at most
    log.info(f"demo login: '{username}' from {ip}")
    return response


_USERNAME_RE = re.compile(r"^[a-z0-9_.]{3,32}$")
_SIGNUP_DONE = "Thanks! Your request was sent. You can sign in once the owner approves it."


@app.get("/signup", response_class=HTMLResponse)
def signup_page(error: str = "", ok: str = ""):
    note = (f'<p class="error">{escape(error)}</p>' if error else "") + \
           (f'<p class="alert success">{escape(_SIGNUP_DONE)}</p>' if ok else "")
    return HTMLResponse(_signup_html(note))


@app.post("/signup")
def signup(
    request: Request,
    background: BackgroundTasks,
    username: str = Form(...),
    password: str = Form(...),
    users: UserService = Depends(get_user_service),
):
    ip = _client_ip(request)
    username = username.strip().lower()
    if not _USERNAME_RE.match(username) or username.startswith("demo"):
        return RedirectResponse("/signup?error=Username: 3-32 chars, a-z 0-9 _ . (not starting with demo)", status_code=303)
    if len(password) < 8:
        return RedirectResponse("/signup?error=Password must be at least 8 characters.", status_code=303)
    if _over_ip_limit("signup", ip, config.SIGNUP_PER_IP_HOURLY):
        log.warning(f"signup rate-limited from {ip}")
        return RedirectResponse("/signup?error=Too many sign-ups. Try again in an hour.", status_code=303)
    if users.get(username) is None:
        users.create(username, hash_password(password), role="member", status="pending")
        log.info(f"signup pending: '{username}' from {ip}")
        background.add_task(_notify_owner, f"New sign-up waiting for approval: {username}\nApprove or reject in Admin > Users.")
    else:
        log.info(f"signup for existing username '{username}' from {ip} (ignored)")
    # same answer for new and taken names: the form must not reveal which usernames exist
    return RedirectResponse("/signup?ok=1", status_code=303)


@app.get("/login/totp", response_class=HTMLResponse)
def login_totp_page(ai_totp_pending: str = Cookie(default=None), error: str = ""):
    if not ai_totp_pending:
        return RedirectResponse("/login", status_code=303)
    username = validate_totp_temp_token(ai_totp_pending)
    if not username:
        return RedirectResponse("/login", status_code=303)
    err = f'<p class="error">{escape(error)}</p>' if error else ""
    return HTMLResponse(_totp_html(username, err))


@app.post("/login/totp")
def login_totp(
    request: Request,
    code: str = Form(...),
    ai_totp_pending: str = Cookie(default=None),
    users: UserService = Depends(get_user_service),
):
    ip = _client_ip(request)
    if not ai_totp_pending:
        return RedirectResponse("/login", status_code=303)

    username = validate_totp_temp_token(ai_totp_pending)
    if not username:
        return RedirectResponse("/login?error=Session+expired.+Please+log+in+again.", status_code=303)

    if users.is_locked(username):
        response = RedirectResponse("/login?error=Too+many+failed+attempts.", status_code=303)
        clear_totp_pending_cookie(response)
        log.warning(f"login blocked (rate limit/totp) '{username}' from {ip}")
        return response

    if not verify_totp(username, code.strip()):
        users.increment_failed_login(username)
        log.warning(f"login failed (wrong totp) '{username}' from {ip}")
        return RedirectResponse("/login/totp?error=Invalid+code.+Try+again.", status_code=303)

    users.reset_failed_login(username)
    response = RedirectResponse("/", status_code=303)
    set_auth_cookie(response, issue_token(username))
    set_refresh_cookie(response, issue_refresh_token(username))
    clear_totp_pending_cookie(response)
    log.info(f"login ok (totp): '{username}' from {ip}")
    return response


@app.post("/logout")
def logout(ai_token: str = Cookie(default=None), ai_refresh: str = Cookie(default=None)):
    if ai_token:
        revoke_token(ai_token)
    if ai_refresh:
        revoke_refresh_token(ai_refresh)
    response = RedirectResponse("/login", status_code=303)
    clear_auth_cookie(response)
    clear_refresh_cookie(response)
    return response


# ── Token refresh (called by frontend on 401) ──

@app.post("/api/token/refresh")
def token_refresh(
    request: Request,
    ai_refresh: str = Cookie(default=None),
    users: UserService = Depends(get_user_service),
):
    if not ai_refresh:
        raise HTTPException(status_code=401, detail="no_refresh_token")
    username = validate_refresh_token(ai_refresh)
    if not username:
        raise HTTPException(status_code=401, detail="invalid_refresh_token")
    if not users.is_active(username):
        raise HTTPException(status_code=401, detail="user_inactive")
    log.debug(f"token refreshed: '{username}'")
    response = JSONResponse({"ok": True})
    set_auth_cookie(response, issue_token(username))
    return response


# ── Current user ──

@app.get("/api/me")
def me(user: dict = Depends(require_api_user)):
    return {
        "username": user["username"],
        "role": user["role"],
        "totp_enabled": is_totp_enabled(user["username"]),
    }


# ── Account: password change ──

class PasswordChangeReq(BaseModel):
    current_password: str
    new_password: str


@app.post("/api/me/password")
def change_password(
    request: Request,
    req: PasswordChangeReq,
    user: dict = Depends(_no_demo),
    users: UserService = Depends(get_user_service),
    tokens: TokenService = Depends(get_token_service),
):
    u = users.get(user["username"])
    if not verify_password(req.current_password, u["password_hash"]):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if len(req.new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    users.update_password(user["username"], hash_password(req.new_password))
    tokens.revoke_all_user_refresh(user["username"])
    log.info(f"password changed: '{user['username']}' from {_client_ip(request)}")
    return {"ok": True}


# ── Account: TOTP ──

@app.get("/api/me/totp/status")
def totp_status(user: dict = Depends(require_api_user)):
    return {"enabled": is_totp_enabled(user["username"])}


@app.post("/api/me/totp/setup")
def totp_setup(user: dict = Depends(_no_demo)):
    secret, uri = setup_totp(user["username"])
    return {"secret": secret, "uri": uri}


class TOTPCodeReq(BaseModel):
    code: str


@app.post("/api/me/totp/enable")
def totp_enable(request: Request, req: TOTPCodeReq, user: dict = Depends(_no_demo)):
    if not enable_totp(user["username"], req.code.strip()):
        raise HTTPException(status_code=400, detail="Invalid TOTP code")
    log.info(f"totp enabled: '{user['username']}' from {_client_ip(request)}")
    return {"ok": True}


class TOTPDisableReq(BaseModel):
    password: str


@app.post("/api/me/totp/disable")
def totp_disable(
    request: Request,
    req: TOTPDisableReq,
    user: dict = Depends(_no_demo),
    users: UserService = Depends(get_user_service),
):
    u = users.get(user["username"])
    if not verify_password(req.password, u["password_hash"]):
        raise HTTPException(status_code=400, detail="Incorrect password")
    disable_totp(user["username"])
    log.info(f"totp disabled: '{user['username']}' from {_client_ip(request)}")
    return {"ok": True}


# ── Admin: user management ──

@app.get("/api/admin/users")
def admin_list_users(
    _: dict = Depends(require_api_role("admin")),
    users: UserService = Depends(get_user_service),
):
    return {"users": users.list_all()}


class RoleReq(BaseModel):
    role: str


@app.post("/api/admin/users/{username}/role")
def admin_set_role(
    username: str,
    req: RoleReq,
    request: Request,
    admin: dict = Depends(require_api_role("admin")),
    users: UserService = Depends(get_user_service),
):
    if req.role not in ("admin", "member"):
        raise HTTPException(status_code=400, detail="Invalid role")
    users.update_role(username, req.role)
    log.info(f"role changed: '{username}' -> {req.role} by '{admin['username']}' from {_client_ip(request)}")
    return {"ok": True}


@app.post("/api/admin/users/{username}/delete")
def admin_delete_user(
    username: str,
    request: Request,
    admin: dict = Depends(require_api_role("admin")),
    users: UserService = Depends(get_user_service),
    tokens: TokenService = Depends(get_token_service),
):
    if username == admin["username"]:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    if not users.get(username):
        raise HTTPException(status_code=404, detail="User not found")
    users.soft_delete(username)
    tokens.revoke_all_user_refresh(username)
    log.info(f"user deleted: '{username}' by '{admin['username']}' from {_client_ip(request)}")
    return {"ok": True}


@app.post("/api/admin/users/{username}/restore")
def admin_restore_user(
    username: str,
    request: Request,
    admin: dict = Depends(require_api_role("admin")),
    users: UserService = Depends(get_user_service),
):
    users.restore(username)
    log.info(f"user restored: '{username}' by '{admin['username']}' from {_client_ip(request)}")
    return {"ok": True}


# ── Admin: cache debug ──

@app.post("/api/admin/users/{username}/approve")
def admin_approve(username: str, request: Request,
                  admin: dict = Depends(require_api_role("admin")),
                  users: UserService = Depends(get_user_service)):
    return _set_status(username, "approved", request, admin, users)


@app.post("/api/admin/users/{username}/reject")
def admin_reject(username: str, request: Request,
                 admin: dict = Depends(require_api_role("admin")),
                 users: UserService = Depends(get_user_service)):
    return _set_status(username, "rejected", request, admin, users)


def _set_status(username: str, status: str, request: Request, admin: dict, users: UserService) -> dict:
    u = users.get(username)
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    if u["role"] == "admin":
        raise HTTPException(status_code=400, detail="Cannot change an admin's sign-up status")
    users.set_status(username, status)
    if status != "approved":
        services.tokens.revoke_all_user_refresh(username)
    log.info(f"signup {status}: '{username}' by '{admin['username']}' from {_client_ip(request)}")
    return {"ok": True}


@app.get("/api/admin/cache")
def admin_cache_stats(
    _: dict = Depends(require_api_role("admin")),
    users: UserService = Depends(get_user_service),
    tokens: TokenService = Depends(get_token_service),
):
    return {
        "user_cache": {
            "entries": users.cache_entries(mask={"password_hash"}),
            **users.cache_stats(),
        },
        "token_cache": {
            "entries": tokens.cache_entries(),
            **tokens.cache_stats(),
        },
    }


# ── Planning sessions ──

# ── Free chat ──

class ChatReq(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str = Field(pattern=r"^[A-Za-z0-9-]{1,64}$")   # namespaced below; this keeps ':' and paths out

    @field_validator("message")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("message is empty")
        return v


def _as_chat(llm):
    """llama-index LLM -> plain [(role, text)] -> text, the shape the memory graph calls."""
    from llama_index.core.llms import ChatMessage, MessageRole
    roles = {"system": MessageRole.SYSTEM, "user": MessageRole.USER, "assistant": MessageRole.ASSISTANT}
    return lambda msgs: llm.chat([ChatMessage(role=roles[r], content=c) for r, c in msgs]).message.content


@app.post("/api/chat")
def free_chat(
    req: ChatReq,
    caller: dict = Depends(_caller),
    convs: ConversationService = Depends(get_conversation_service),
):
    from app.features.chat import memory
    max_tokens = _charge_llm(caller)   # one charge per request, even when the turn also writes a summary
    sid = f"u{caller['id']}:{req.session_id}"  # namespaced: nobody reads another user's chat by guessing an id
    try:
        answer = memory.reply(sid, req.message, _as_chat(get_llm(max_tokens)), _as_chat(get_llm(400)))
        turn_num = convs.next_turn(sid)    # the visible transcript; the graph holds what the model sees
        convs.save_turn(sid, "chat", "free", turn_num, "user", req.message)
        convs.save_turn(sid, "chat", "free", turn_num + 1, "assistant", answer)
        return {"message": answer}
    except Exception as exc:
        return _api_error(exc)


@app.get("/api/chat/history")
def chat_history(
    session_id: str = Query(pattern=r"^[A-Za-z0-9-]{1,64}$"),
    caller: dict = Depends(_caller),
    convs: ConversationService = Depends(get_conversation_service),
):
    """The visible transcript of one chat, oldest first. No summary, no system prompt."""
    turns = convs.get_recent(f"u{caller['id']}:{session_id}", limit=200)
    return [{"role": t["role"], "content": t["content"]} for t in turns if t["role"] in ("user", "assistant")]


# ── Status & RAG ──

class AskReq(BaseModel):
    # validated here so a bad request is a 422 before _charge_llm spends the demo quota (QC 2026-12-26)
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("question is empty")
        return v


@app.get("/api/status")
async def status(caller: dict = Depends(_caller)):
    """Kept for old clients; same text as /api/planner/status and Telegram /status."""
    from app.bootstrap import get_bus
    from app.bus import Caller
    from app.bus import Forbidden
    from app.features.planner.commands import PlannerStatus
    try:
        return {"message": await get_bus().dispatch(PlannerStatus(), Caller(caller["id"], caller["role"]))}
    except Forbidden:
        raise HTTPException(status_code=403, detail="Not available in the demo.")


@app.post("/api/ask")
async def ask_kb(req: AskReq, caller: dict = Depends(_caller)):
    """K1: hybrid search over the caller's own notes (demo: shared sample notes), cited answer."""
    from app.bootstrap import get_bus
    from app.bus import Caller
    from app.features.knowledge.commands import Ask
    await asyncio.to_thread(_charge_llm, caller)          # 429 before any paid call
    try:
        out = await get_bus().dispatch(Ask(question=req.question), Caller(caller["id"], caller["role"]))
        return {"message": out.message, "answer": out.answer, "sources": out.sources}
    except Exception as exc:
        return _api_error(exc)


class NoteReq(BaseModel):
    # mirrors IngestNote, so bad input is a 422 here instead of a 500 from inside the bus (QC 2026-12-26)
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=500_000)
    tags: list[str] = []
    uri: str | None = None


@app.get("/api/notes")
async def list_notes(caller: dict = Depends(_caller)):
    from app.bootstrap import get_bus
    from app.bus import Caller, Forbidden
    from app.features.knowledge.commands import ListNotes
    try:
        return await get_bus().dispatch(ListNotes(), Caller(caller["id"], caller["role"]))
    except Forbidden:
        raise HTTPException(status_code=403, detail="Not available in the demo.")


@app.post("/api/notes", status_code=201)
async def add_note(req: NoteReq, caller: dict = Depends(_caller)):
    """K1: save a note into the caller's own knowledge store (not for demo accounts)."""
    from app.bootstrap import get_bus
    from app.bus import Caller, Forbidden
    from app.features.knowledge.commands import IngestNote
    try:
        out = await get_bus().dispatch(IngestNote(title=req.title, text=req.text, tags=req.tags, uri=req.uri),
                                       Caller(caller["id"], caller["role"]))
    except Forbidden:
        raise HTTPException(status_code=403, detail="Not available in the demo.")
    return out.model_dump()


# ── GenDB (admin only) ──

@app.post("/api/gendb")
def gendb(_: dict = Depends(require_api_role("admin"))):
    from src.core.migrate import run
    try:
        count = run()
        log.info(f"gendb: {count} migration(s) applied")
        return {"applied": count, "message": f"{count} migration(s) applied."}
    except Exception as exc:
        return _api_error(exc)


# ── Static & index ──

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


SPA_DIR = STATIC_DIR / "app"          # Angular build output (frontend/ → npm run build)


def _index_file() -> Path:
    # shortcut: falls back to the old single-file UI when the Angular build is missing; drop it once Docker builds frontend/
    spa = SPA_DIR / "index.html"
    return spa if spa.is_file() else STATIC_DIR / "index.html"


@app.get("/")
def index(_: str = Depends(require_auth)):
    return FileResponse(str(_index_file()))


# ── Login page HTML ──
# Same look as the main app: shared tokens in /static/theme.css (portfolio style).

_AUTH_HEAD = """<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600&family=Courier+Prime:wght@400;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,100..700,0..1,-50..200&display=block">
<link rel="stylesheet" href="/static/theme.css">"""

_AUTH_BRAND = """<div class="auth-brand">
    <span class="mark"><span class="material-symbols-rounded">smart_toy</span></span>
    <div>
      <div style="font-weight:600;font-size:15px">AI Assistant</div>
      <div class="status"><span class="live-dot"></span>Work butler</div>
    </div>
  </div>"""


def _login_html(error_block: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{_AUTH_HEAD}
<title>AI Assistant — Login</title>
</head>
<body>
<main class="auth-page">
<div class="auth-card">
  {_AUTH_BRAND}
  <h1 class="headline">Welcome back</h1>
  <p class="sub">Sign in to plan, track and stay on pace.</p>
  {error_block}
  <form method="post" action="/login">
    <div class="field">
      <label class="label" for="u">Username</label>
      <input class="text-field" id="u" name="username" type="text" autocomplete="username" autofocus required>
    </div>
    <div class="field">
      <label class="label" for="p">Password</label>
      <input class="text-field" id="p" name="password" type="password" autocomplete="current-password" required>
    </div>
    <button class="btn btn-primary" type="submit">Sign in<span class="material-symbols-rounded">arrow_forward</span></button>
  </form>
  <form method="post" action="/login/demo" class="demo-form">
    <button class="btn btn-outline" type="submit"><span class="material-symbols-rounded">play_circle</span>Try demo, no sign-up</button>
  </form>
  <p class="hint">No account? <a href="/signup">Request one</a> (the owner approves it).</p>
</div>
</main>
</body>
</html>"""


def _totp_html(username: str, error_block: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{_AUTH_HEAD}
<title>AI Assistant — Two-Factor Auth</title>
</head>
<body>
<main class="auth-page">
<div class="auth-card">
  {_AUTH_BRAND}
  <h1 class="headline">Two-factor auth</h1>
  <p class="sub">Enter the code from your authenticator app for <strong>{escape(username)}</strong>.</p>
  {error_block}
  <form method="post" action="/login/totp">
    <div class="field">
      <label class="label" for="code">Authenticator code</label>
      <input class="text-field code-input" id="code" name="code" type="text" inputmode="numeric" pattern="[0-9]{{6}}"
             maxlength="6" autocomplete="one-time-code" autofocus required placeholder="000000">
    </div>
    <button class="btn btn-primary" type="submit">Verify<span class="material-symbols-rounded">check</span></button>
  </form>
  <p class="hint"><a href="/login">Back to login</a></p>
</div>
</main>
</body>
</html>"""


def _signup_html(note_block: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{_AUTH_HEAD}
<title>AI Assistant — Sign up</title>
</head>
<body>
<main class="auth-page">
<div class="auth-card">
  {_AUTH_BRAND}
  <h1 class="headline">Request an account</h1>
  <p class="sub">The owner approves each account. You can sign in after that.</p>
  {note_block}
  <form method="post" action="/signup">
    <div class="field">
      <label class="label" for="u">Username</label>
      <input class="text-field" id="u" name="username" type="text" autocomplete="username" pattern="[a-zA-Z0-9_.]{{3,32}}" required autofocus>
    </div>
    <div class="field">
      <label class="label" for="p">Password</label>
      <input class="text-field" id="p" name="password" type="password" autocomplete="new-password" minlength="8" required>
    </div>
    <button class="btn btn-primary" type="submit">Send request<span class="material-symbols-rounded">arrow_forward</span></button>
  </form>
  <p class="hint"><a href="/login">Back to sign in</a></p>
</div>
</main>
</body>
</html>"""


# ── B4.5: wipe demo accounts every night ──

def _seconds_until(hour: int, now: datetime) -> float:
    nxt = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


async def _demo_reset_loop():
    while True:
        await asyncio.sleep(_seconds_until(config.DEMO_RESET_HOUR, datetime.now()))
        try:
            n = await asyncio.to_thread(services.demo.reset)
            log.info(f"demo reset: {n} demo account(s) removed")
        except Exception:
            log.exception("demo reset failed")


@app.on_event("startup")
async def _start_demo_reset():
    if config.DEMO_ENABLED:
        asyncio.create_task(_demo_reset_loop())


async def _warm_embedder():
    try:
        from src.core.embedder import get_embedder
        await asyncio.to_thread(get_embedder)
        log.info("embedding model loaded")
    except Exception:                       # a failed warm-up only means the first /ask loads it, as before
        log.exception("embedding warm-up failed")


@app.on_event("startup")
async def _start_embed_warmup():
    if config.EMBED_WARMUP:
        app.state.embed_warmup = asyncio.create_task(_warm_embedder())   # server answers meanwhile


@app.on_event("startup")
async def _start_bot():
    if config.RUN_BOT_IN_WEB:
        from src.bot import embedded
        app.state.bot = await embedded.start()


@app.on_event("shutdown")
async def _stop_bot():
    if getattr(app.state, "bot", None) is not None:
        from src.bot import embedded
        await embedded.stop(app.state.bot)
        app.state.bot = None


# ── Angular app: built files and client-side routes (/notes, /recall, …). Keep this route LAST. ──

@app.get("/{path:path}", include_in_schema=False)
def spa(path: str, _: str = Depends(require_auth)):
    if path.startswith(("api/", "static/")):
        raise HTTPException(status_code=404, detail="Not found")
    root = SPA_DIR.resolve()
    target = (root / path).resolve()
    if target.is_file() and root in target.parents:   # main-*.js, chunk-*.js, favicon.ico
        return FileResponse(str(target))
    if "." in path.rsplit("/", 1)[-1]:                 # a missing asset is a 404, not the app shell
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(str(_index_file()))
