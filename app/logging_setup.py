"""Logging: rotating file log plus a database feed for the in-app viewer.

Secrets are scrubbed before anything is written anywhere.
"""

from __future__ import annotations

import logging
import re
import threading
from logging.handlers import RotatingFileHandler

_TOKEN_RE = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{25,}\b")
_AUTH_RE = re.compile(r"(?i)(authorization|token|secret)\s*[=:]\s*\S+")


def redact(message: str) -> str:
    """Remove Telegram bot tokens and other credentials from a log line."""
    if not message:
        return ""
    message = _TOKEN_RE.sub("[REDACTED_TOKEN]", message)
    message = _AUTH_RE.sub(r"\1=[REDACTED]", message)
    return message


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact(str(record.msg))
            if record.args:
                record.args = tuple(redact(str(a)) for a in record.args)
        except Exception:
            pass
        return True


class DbLogHandler(logging.Handler):
    """Mirror important log records into the database so the UI can show them."""

    def __init__(self, db, level: int = logging.INFO):
        super().__init__(level)
        self.db = db
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.levelno < logging.INFO:
                return
            message = redact(self.format(record))
            with self._lock:
                self.db.add_log(record.levelname.lower(), message, record.name)
        except Exception:
            pass


def setup_logging(db, log_dir, level: str = "INFO") -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for handler in list(root.handlers):
        root.removeHandler(handler)

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S"
    )

    file_handler = RotatingFileHandler(
        log_dir / "app.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    file_handler.addFilter(RedactingFilter())
    root.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    console.addFilter(RedactingFilter())
    root.addHandler(console)

    db_handler = DbLogHandler(db)
    db_handler.setFormatter(fmt)
    db_handler.addFilter(RedactingFilter())
    root.addHandler(db_handler)

    # Quiet down chatty third-party libraries.
    for noisy in ("urllib3", "curl_cffi", "PySide6", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return logging.getLogger("takhfifan")
