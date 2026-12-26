import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
DEEPSEEK_MODEL = "deepseek-chat"

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
ALLOWED_USER_ID = int(os.getenv("ALLOWED_USER_ID", "0"))
# E0.3 reminders: which web/DB user owns the Telegram chat (ALLOWED_USER_ID).
# Empty = reminders off. shortcut: one Telegram user only (v1 scope); move to a users.telegram_chat_id column for multi-user (v2).
BOT_OWNER_USERNAME = os.getenv("BOT_OWNER_USERNAME", "")
EVENING_HOUR = int(os.getenv("EVENING_HOUR", "21"))   # local time of the evening pace check
# S4: `main.py both` (Docker default) runs the bot inside the web process; `main.py web` alone does not.
RUN_BOT_IN_WEB = False
RECALL_FIRST_DELAY_MINUTES = int(os.getenv("RECALL_FIRST_DELAY_MINUTES", "60"))   # first quiz after a card is approved
RECALL_START_HOUR = int(os.getenv("RECALL_START_HOUR", "8"))     # local time; no quiz before this hour
RECALL_END_HOUR = int(os.getenv("RECALL_END_HOUR", "22"))        # ... nor from this hour on

VECTOR_BACKEND = os.getenv("VECTOR_BACKEND", "chroma")
CHROMA_PATH = str(BASE_DIR / "data" / "chroma_db")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
COLLECTION_NAME = "personal_kb"

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
# load the embedding model in the background at web startup, so the first /ask is not ~1 minute (owner 2026-12-27)
EMBED_WARMUP = os.getenv("EMBED_WARMUP", "1") == "1"

SQLITE_PATH = str(BASE_DIR / "data" / "sqlite" / "app.db")
RAW_DATA_PATH = str(BASE_DIR / "data" / "raw")

CHUNK_SIZE = 512
CHUNK_OVERLAP = 64
RETRIEVAL_TOP_K = 5
VECTOR_MAX_DISTANCE = float(os.getenv("VECTOR_MAX_DISTANCE", "0.45"))   # cosine distance, bge-small: related 0.14-0.37, unrelated 0.49+ (2026-12-24, 2 docs; re-tune with K2 eval)
CONVERSATION_HISTORY_TURNS = 5

JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_EXPIRY_HOURS = int(os.getenv("JWT_EXPIRY_HOURS", "24"))

LOGIN_MAX_ATTEMPTS = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_LOCKOUT_MINUTES = int(os.getenv("LOGIN_LOCKOUT_MINUTES", "15"))

# B4 demo mode + sign-up
DEMO_ENABLED = os.getenv("DEMO_ENABLED", "1") == "1"
DEMO_DAILY_QUESTIONS = int(os.getenv("DEMO_DAILY_QUESTIONS", "20"))   # LLM calls per demo account per day
DEMO_GLOBAL_DAILY = int(os.getenv("DEMO_GLOBAL_DAILY", "200"))        # LLM calls for all demo accounts per day
DEMO_MAX_TOKENS = int(os.getenv("DEMO_MAX_TOKENS", "512"))            # answer length cap for demo
DEMO_RESET_HOUR = int(os.getenv("DEMO_RESET_HOUR", "4"))              # local hour: wipe demo accounts + data
DEMO_COLLECTION = "demo_kb"                                           # RAG for non-owners; never personal_kb
DEMO_DOCS_PATH = str(BASE_DIR / "data" / "demo")
DEMO_PER_IP_HOURLY = int(os.getenv("DEMO_PER_IP_HOURLY", "5"))        # new demo accounts per IP per hour
SIGNUP_PER_IP_HOURLY = int(os.getenv("SIGNUP_PER_IP_HOURLY", "3"))

REFRESH_TOKEN_EXPIRY_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRY_DAYS", "30"))
TOTP_ISSUER = os.getenv("TOTP_ISSUER", "AI Assistant")

# "dev" = HTTP localhost, "prod" = HTTPS behind Cloudflare Tunnel
ENVIRONMENT = os.getenv("ENVIRONMENT", "dev")
# /docs, /redoc, /openapi.json list every route (admin ones too) with no login: off unless asked for
API_DOCS = os.getenv("API_DOCS", "0") == "1"

# Optional: paths to TLS cert/key for local HTTPS (leave blank to use HTTP)
# where the web server listens: this machine only by default; the Docker image sets HOST=0.0.0.0
# so Traefik / the tunnel can reach it inside the container network
HOST = os.getenv("HOST", "127.0.0.1")
HTTPS_CERT_FILE = os.getenv("HTTPS_CERT_FILE", "")
HTTPS_KEY_FILE = os.getenv("HTTPS_KEY_FILE", "")
