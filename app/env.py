"""Environment configuration loaded from a local ``.env`` file.

Nothing secret is hard-coded in the source tree. Everything that depends on a
deployment (Telegram bot token, AI provider credentials, scan defaults) can be
supplied through environment variables instead, which is what a server or CI
checkout uses. Values saved from the in-app settings screen still win: the
environment only provides bootstrap defaults.

Lookup order for the ``.env`` file:

1. ``TAKHFIFAN_ENV_FILE`` (explicit path)
2. ``.env`` in the current working directory
3. ``.env`` in the repository root (next to ``requirements.txt``)

The parser is deliberately tiny and dependency-free: ``KEY=VALUE`` lines,
``#`` comments, optional single/double quotes, and ``export`` prefixes.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger("takhfifan.env")

_LOADED = False
_VALUES: dict[str, str] = {}


class ConfigError(RuntimeError):
    """Raised when a required setting is missing; the message is user-facing."""


def _candidate_paths() -> list[Path]:
    paths: list[Path] = []
    explicit = os.environ.get("TAKHFIFAN_ENV_FILE")
    if explicit:
        paths.append(Path(explicit))
    paths.append(Path.cwd() / ".env")
    paths.append(Path(__file__).resolve().parents[1] / ".env")
    return paths


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse a ``.env`` file. Malformed lines are skipped, never fatal."""
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return values
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or not key.replace("_", "").isalnum():
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def load(path: Path | None = None) -> dict[str, str]:
    """Load configuration once. Returns the merged key/value map.

    Real process environment variables are never overwritten; the file only
    fills in what is missing.
    """
    global _LOADED
    if _LOADED:
        return dict(_VALUES)
    _LOADED = True

    candidates = [path] if path is not None else _candidate_paths()
    for candidate in candidates:
        if candidate and candidate.is_file():
            parsed = parse_env_file(candidate)
            _VALUES.update(parsed)
            if parsed:
                log.info("loaded %d setting(s) from %s", len(parsed), candidate)
            break
    return dict(_VALUES)


def value(name: str, default: str = "") -> str:
    """Read a configuration value: process environment first, then ``.env``."""
    if not _LOADED:
        load()
    from_process = os.environ.get(name)
    if from_process is not None and from_process != "":
        return from_process
    return _VALUES.get(name, default) or default


def flag(name: str, default: bool = False) -> bool:
    raw = value(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


def require(names: list[str]) -> None:
    """Raise a clear, actionable error when required settings are missing."""
    missing = [name for name in names if not value(name)]
    if missing:
        raise ConfigError(
            "تنظیمات ضروری موجود نیست: "
            + ", ".join(missing)
            + "\nفایل .env.example را به .env کپی کنید و مقادیر را تنظیم کنید."
        )


def describe(logger: logging.Logger | None = None) -> dict[str, bool]:
    """Log which optional integrations are configured, without their values."""
    log_ = logger or log
    status = {
        "telegram": bool(value("TELEGRAM_BOT_TOKEN")),
        "ai_assistant": bool(value("AI_API_KEY")),
    }
    if status["telegram"]:
        log_.info("Telegram alerts are configured through the environment")
    if status["ai_assistant"]:
        log_.info("AI assistant credentials are configured through the environment")
    return status
