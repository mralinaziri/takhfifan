"""Application settings.

Non-secret settings live in the database; the Telegram token lives in the
OS-protected secret store. Everything is editable at runtime from the settings
screen and takes effect without a restart.
"""

from __future__ import annotations

import logging
from typing import Any

from app import env
from app.db import Database
from app.platform import SecretStore

log = logging.getLogger("takhfifan.config")

DEFAULTS: dict[str, Any] = {
    "interval_minutes": 30,
    "amazing_interval_minutes": 15,
    "threshold_percent": 30.0,
    "potential_threshold_percent": 15.0,
    "min_sellers": 3,
    "min_offers": 2,
    "source_digikala": True,
    "source_technolife": True,
    "source_torob": True,
    "source_emalls": True,
    "windows_notifications": True,
    "telegram_enabled": False,
    "telegram_chat_id": "",
    "start_with_windows": False,
    "close_to_tray": True,
    "notify_confirmed_only": False,
    "max_scan_pages": 2,
    "focus_sports": False,
    "max_evaluations": 60,
    "first_run_done": False,
}

BOOL_KEYS = {
    "source_digikala", "source_technolife", "source_torob", "source_emalls",
    "windows_notifications", "telegram_enabled", "start_with_windows",
    "close_to_tray", "notify_confirmed_only", "first_run_done",
    "focus_sports",
}

INT_KEYS = {"interval_minutes", "amazing_interval_minutes", "min_sellers",
            "min_offers", "max_scan_pages", "max_evaluations"}

FLOAT_KEYS = {"threshold_percent", "potential_threshold_percent"}

#: Bootstrap defaults from the environment (see ``.env.example``). A value
#: saved by the user always wins; the environment only fills the gap.
ENV_DEFAULTS: dict[str, str] = {
    "telegram_chat_id": "TELEGRAM_CHAT_ID",
    "telegram_enabled": "TELEGRAM_ENABLED",
    "interval_minutes": "SCAN_INTERVAL_MINUTES",
    "amazing_interval_minutes": "AMAZING_INTERVAL_MINUTES",
    "threshold_percent": "CONFIRMED_DISCOUNT_PERCENT",
    "potential_threshold_percent": "POTENTIAL_DISCOUNT_PERCENT",
    "max_evaluations": "MAX_EVALUATIONS",
    "max_scan_pages": "MAX_SCAN_PAGES",
}


class Settings:
    """Typed access to settings with DB persistence."""

    def __init__(self, db: Database, secrets: SecretStore | None = None):
        self.db = db
        self.secrets = secrets or SecretStore()
        self._cache: dict[str, Any] = {}
        self._load()

    # ------------------------------------------------------------------ #
    def _load(self) -> None:
        stored = self.db.all_settings()
        for key, default in DEFAULTS.items():
            if key in stored:
                self._cache[key] = self._coerce(key, stored[key])
                continue
            env_name = ENV_DEFAULTS.get(key)
            env_value = env.value(env_name) if env_name else ""
            self._cache[key] = self._coerce(key, env_value) if env_value else default
        self._load_enabled_sources(stored)

    def _load_enabled_sources(self, stored: dict[str, str]) -> None:
        """Seed the per-source switches from ``ENABLED_SOURCES`` when unset."""
        raw = env.value("ENABLED_SOURCES")
        if not raw:
            return
        wanted = {name.strip().lower() for name in raw.split(",") if name.strip()}
        for name in ("digikala", "technolife", "torob", "emalls"):
            key = f"source_{name}"
            if key not in stored:
                self._cache[key] = name in wanted

    @staticmethod
    def _coerce(key: str, value: Any) -> Any:
        if key in BOOL_KEYS:
            return str(value).strip().lower() in ("1", "true", "yes", "on")
        if key in INT_KEYS:
            try:
                return int(float(value))
            except (TypeError, ValueError):
                return DEFAULTS[key]
        if key in FLOAT_KEYS:
            try:
                return float(value)
            except (TypeError, ValueError):
                return DEFAULTS[key]
        return value

    # ------------------------------------------------------------------ #
    def get(self, key: str, default: Any = None) -> Any:
        return self._cache.get(key, default if default is not None else DEFAULTS.get(key))

    def set(self, key: str, value: Any, persist: bool = True) -> None:
        self._cache[key] = self._coerce(key, value) if key in DEFAULTS else value
        if persist:
            self.db.set_setting(key, self._cache[key])

    def update(self, values: dict[str, Any]) -> None:
        for key, value in values.items():
            self.set(key, value)

    def all(self) -> dict[str, Any]:
        return dict(self._cache)

    # ------------------------------------------------------------------ #
    # Secrets
    # ------------------------------------------------------------------ #
    @property
    def telegram_token(self) -> str:
        """Token saved from the UI, or the one supplied by the environment."""
        return self.secrets.get("telegram_token", "") or env.value("TELEGRAM_BOT_TOKEN")

    @telegram_token.setter
    def telegram_token(self, value: str) -> None:
        self.secrets.set("telegram_token", (value or "").strip())

    def clear_telegram_token(self) -> None:
        self.secrets.delete("telegram_token")

    @property
    def telegram_chat_id(self) -> str:
        return str(self.get("telegram_chat_id", ""))

    @telegram_chat_id.setter
    def telegram_chat_id(self, value: str) -> None:
        self.set("telegram_chat_id", str(value).strip())

    # ------------------------------------------------------------------ #
    @property
    def thresholds(self):
        from app.core.deals import DealThresholds

        return DealThresholds(
            confirmed_discount=float(self.get("threshold_percent", 30.0)),
            potential_discount=float(self.get("potential_threshold_percent", 15.0)),
            min_sellers=int(self.get("min_sellers", 3)),
            min_offers=int(self.get("min_offers", 2)),
        )

    @property
    def enabled_sources(self) -> list[str]:
        out = []
        for key, name in (
            ("source_digikala", "digikala"),
            ("source_technolife", "technolife"),
            ("source_torob", "torob"),
            ("source_emalls", "emalls"),
        ):
            if self.get(key, True):
                out.append(name)
        return out

    def reset_to_defaults(self) -> None:
        for key, value in DEFAULTS.items():
            self.set(key, value)
