import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from src.core import config

_LOG_DIR = Path(config.BASE_DIR) / "data" / "logs"
_LOG_FILE = _LOG_DIR / "app.log"
_FMT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"

# Third-party loggers that are noisy at INFO/DEBUG. httpx logs every request URL,
# and Telegram puts the bot token in the URL (api.telegram.org/bot<TOKEN>/getUpdates),
# so at INFO the token ends up in app.log and `docker logs` (B1.6 finding #12).
# telegram.ext at DEBUG also dumps full updates (user messages) into the file.
_NOISY_LOGGERS = ("httpx", "httpx2", "httpcore", "telegram", "urllib3", "huggingface_hub")

# Bot tokens look like 123456789:AAE...(35 chars). Redact them anywhere in the output,
# including tracebacks, as a second line of defense if someone lowers a log level later.
_TOKEN_RE = re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}")

_initialized = False


class RedactingFormatter(logging.Formatter):
    """Formatter that masks secrets in the final text (message + exception)."""

    def format(self, record: logging.LogRecord) -> str:
        return _TOKEN_RE.sub("<redacted-token>", super().format(record))


def _init():
    global _initialized
    if _initialized:
        return
    _LOG_DIR.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    formatter = RedactingFormatter(_FMT, _DATE_FMT)

    fh = RotatingFileHandler(_LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(formatter)

    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(formatter)

    root.addHandler(fh)
    root.addHandler(ch)

    # Only warnings and errors from third-party libraries: real problems
    # (network down, bad token) still show, routine polling does not.
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    _initialized = True


def get_logger(name: str) -> logging.Logger:
    _init()
    return logging.getLogger(name)
