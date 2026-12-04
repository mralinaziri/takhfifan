"""AI assistant settings.

The Base URL and model name live in the regular ``settings`` table (non-secret).
The API key is stored only in the OS-protected :class:`~app.platform.SecretStore`
(Windows DPAPI) under ``ai_api_key`` and is never written to the database or logs.
"""

from __future__ import annotations

from typing import Any

from app import env
from app.platform import SecretStore

K_BASE_URL = "ai_base_url"
K_MODEL = "ai_model"
K_ENABLED = "ai_enabled"
SECRET_API_KEY = "ai_api_key"

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"

_CHAT_SUFFIX = "/chat/completions"


def normalize_base_url(raw: str | None) -> str:
    """Return the API root, without a trailing slash or endpoint path."""
    url = str(raw or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    url = url.rstrip("/")
    if url.lower().endswith(_CHAT_SUFFIX):
        url = url[: -len(_CHAT_SUFFIX)].rstrip("/")
    return url


def mask_api_key(key: str | None) -> str:
    """A safe display form — never the whole secret."""
    value = str(key or "")
    if not value:
        return ""
    if len(value) <= 8:
        return "•" * len(value)
    return f"{'•' * 6}{value[-4:]}"


class AISettings:
    """Typed access to the AI configuration (key kept out of the database)."""

    def __init__(self, db: Any, secrets: SecretStore | None = None):
        self.db = db
        self.secrets = secrets or SecretStore()

    # ------------------------------------------------------------------ #
    @property
    def base_url(self) -> str:
        stored = self.db.get_setting(K_BASE_URL)
        return normalize_base_url(stored or env.value("AI_BASE_URL") or DEFAULT_BASE_URL)

    @base_url.setter
    def base_url(self, value: str | None) -> None:
        self.db.set_setting(K_BASE_URL, normalize_base_url(value))

    @property
    def model(self) -> str:
        stored = self.db.get_setting(K_MODEL)
        return str(stored or env.value("AI_MODEL") or DEFAULT_MODEL).strip()

    @model.setter
    def model(self, value: str | None) -> None:
        self.db.set_setting(K_MODEL, str(value or "").strip() or DEFAULT_MODEL)

    @property
    def enabled(self) -> bool:
        raw = str(self.db.get_setting(K_ENABLED, "1")).strip().lower()
        return raw in ("1", "true", "yes", "on")

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self.db.set_setting(K_ENABLED, "1" if value else "0")

    # ------------------------------------------------------------------ #
    @property
    def api_key(self) -> str:
        """Key saved from the UI, or the one supplied by the environment."""
        return self.secrets.get(SECRET_API_KEY, "") or env.value("AI_API_KEY")

    @api_key.setter
    def api_key(self, value: str | None) -> None:
        clean = (value or "").strip()
        if clean:
            self.secrets.set(SECRET_API_KEY, clean)

    def clear_api_key(self) -> None:
        self.secrets.delete(SECRET_API_KEY)

    # ------------------------------------------------------------------ #
    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.model and self.api_key)

    def masked_key(self) -> str:
        return mask_api_key(self.api_key)

    def summary(self) -> dict[str, Any]:
        """Non-secret description, safe to put in prompts, logs and UI."""
        return {
            "enabled": self.enabled,
            "configured": self.is_configured,
            "base_url": self.base_url,
            "model": self.model,
            "api_key": "set" if self.api_key else "missing",
        }
