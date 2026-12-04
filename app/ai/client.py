"""OpenAI-compatible chat client (stdlib only).

Works with any provider exposing ``POST {base_url}/chat/completions`` and the
standard ``tools`` / ``tool_calls`` protocol. No secret is ever logged: error
messages are sanitised before they reach the UI or the log handlers.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any

from app.ai.settings import normalize_base_url

log = logging.getLogger("takhfifan.ai.client")

_KEY_MARKERS = ("sk-", "bearer ")


def _sanitize(text: Any, key: str = "") -> str:
    out = "" if text is None else str(text)
    if key:
        out = out.replace(key, "[REDACTED]")
    lowered = out.lower()
    for marker in _KEY_MARKERS:
        index = lowered.find(marker)
        while index != -1:
            end = index + len(marker)
            while end < len(out) and not out[end].isspace() and out[end] not in '",}':
                end += 1
            out = out[:index] + "[REDACTED]" + out[end:]
            lowered = out.lower()
            index = lowered.find(marker)
    return out[:1500]


class AIError(Exception):
    """A provider/transport failure with a user-safe Persian message."""


class AIClient:
    def __init__(self, base_url: str, api_key: str, model: str,
                 timeout: float = 90.0):
        self.base_url = normalize_base_url(base_url)
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.timeout = timeout

    # ------------------------------------------------------------------ #
    def endpoint(self) -> str:
        if not self.base_url:
            raise AIError("آدرس Base URL تنظیم نشده است.")
        return self.base_url.rstrip("/") + "/chat/completions"

    def chat(self, messages: list[dict[str, Any]], *,
             tools: list[dict[str, Any]] | None = None,
             max_tokens: int | None = None,
             temperature: float = 0.2) -> dict[str, Any]:
        if not self.api_key:
            raise AIError("کلید API هوش مصنوعی تنظیم نشده است.")
        if not self.model:
            raise AIError("نام مدل تنظیم نشده است.")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if max_tokens:
            payload["max_tokens"] = int(max_tokens)

        request = urllib.request.Request(
            self.endpoint(),
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")
            except Exception:
                pass
            detail = _read_error(body) or _sanitize(exc.reason, self.api_key)
            raise AIError(f"پاسخ خطای سرویس ({exc.code}): {detail}") from None
        except urllib.error.URLError as exc:
            raise AIError(
                f"اتصال به سرویس هوش مصنوعی برقرار نشد: "
                f"{_sanitize(getattr(exc, 'reason', exc), self.api_key)}"
            ) from None
        except TimeoutError:
            raise AIError("زمان پاسخ سرویس هوش مصنوعی به پایان رسید.") from None
        except OSError as exc:
            raise AIError(f"خطای شبکه: {_sanitize(exc, self.api_key)}") from None

        try:
            data = json.loads(raw)
        except ValueError:
            raise AIError(f"پاسخ سرویس JSON معتبر نبود: {_sanitize(raw, self.api_key)}") from None
        if not isinstance(data, dict):
            raise AIError("پاسخ سرویس ساختار مورد انتظار را ندارد.")
        if data.get("error"):
            raise AIError(_sanitize(data.get("error"), self.api_key))
        return data

    # ------------------------------------------------------------------ #
    def test_connection(self) -> tuple[bool, str]:
        started = time.perf_counter()
        try:
            data = self.chat(
                [{"role": "user", "content": "پاسخ فقط: OK"}],
                max_tokens=8,
                temperature=0.0,
            )
        except AIError as exc:
            return False, str(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return False, _sanitize(exc, self.api_key)
        latency = int((time.perf_counter() - started) * 1000)
        text = extract_content(data).strip()
        if not text:
            return False, "پاسخ سرویس خالی بود؛ نام مدل را بررسی کنید."
        snippet = text[:80]
        return True, f"اتصال برقرار است — {self.model} · {latency} میلی‌ثانیه · {snippet}"


def extract_content(data: dict[str, Any]) -> str:
    """Best-effort assistant text from a chat completion response."""
    try:
        choices = data.get("choices") or []
        message = (choices[0] or {}).get("message") or {}
        content = message.get("content")
        if isinstance(content, list):  # some providers return parts
            return "".join(str(part.get("text") or "") for part in content
                           if isinstance(part, dict))
        return str(content or "")
    except Exception:
        return ""


def _read_error(body: str) -> str:
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            error = parsed.get("error")
            if isinstance(error, dict):
                return str(error.get("message") or error)[:400]
            if error:
                return str(error)[:400]
            return str(parsed.get("message") or parsed)[:400]
    except (ValueError, TypeError):
        pass
    return body.strip()[:400]
