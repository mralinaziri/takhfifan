"""Chat orchestration: live status + OpenAI tool-calling over the healing tools.

The model never receives secrets, purchase prices or source HTML — only the
compact status snapshot and the results of the tools it calls. Every tool round
is bounded so a misbehaving provider cannot loop for ever.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from app.ai.client import AIClient, AIError, extract_content
from app.ai.settings import AISettings
from app.ai.tools import HealingTools, status_as_json

log = logging.getLogger("takhfifan.ai.assistant")

MAX_TOOL_ROUNDS = 6
MAX_HISTORY = 30

SYSTEM_PROMPT = """تو «دستیار هوشمند و رفع خطا»ی برنامهٔ دسکتاپ «تخفیفیان» هستی.
این برنامه قیمت محصولات را از منابع قیمت آنلاین پایش می‌کند و تخفیف واقعی را
از تخفیف صوری جدا می‌کند.

قواعد:
- همیشه فارسی، کوتاه، دقیق و عملی پاسخ بده. اول علت را بگو، بعد اقدام.
- برای تشخیص، ابتدا وضعیت زنده را از context بخوان؛ برای هر تغییری فقط از ابزارها
  (tools) استفاده کن. هیچ‌وقت ادعا نکن کاری انجام شده مگر نتیجهٔ ابزار آن را نشان دهد.
- اگر ابزاری خطا داد، همان خطا را شفاف بگو و راه جایگزین پیشنهاد بده.
- هرگز کلید API یا توکن را در پاسخ تکرار نکن.
- منبعی را دستی خاموش نکن؛ auto_disable فقط برای کپچا/بلاک قطعی است، نه خطای موقتی.
- برای «اسکن‌ها گیر کرده» از close_stuck_scans و برای خطای اتصال/کپچا از
  test_sources استفاده کن.
"""


class AIAssistant:
    def __init__(self, settings: AISettings, tools: HealingTools):
        self.settings = settings
        self.tools = tools
        self.history: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ #
    def reset(self) -> None:
        self.history = []

    def _client(self) -> AIClient:
        return AIClient(self.settings.base_url, self.settings.api_key, self.settings.model)

    def _system_message(self) -> dict[str, str]:
        try:
            status = self.tools.system_status()
            snapshot = status_as_json(status)
        except Exception as exc:  # pragma: no cover - status must never block chat
            snapshot = json.dumps({"error": str(exc)[:300]}, ensure_ascii=False)
        return {
            "role": "system",
            "content": SYSTEM_PROMPT + "\nوضعیت زندهٔ همین لحظه (JSON):\n" + snapshot,
        }

    def test_connection(self) -> tuple[bool, str]:
        if not self.settings.base_url or not self.settings.model:
            return False, "آدرس Base URL و نام مدل را وارد کنید."
        if not self.settings.api_key:
            return False, "کلید API تنظیم نشده است."
        return self._client().test_connection()

    # ------------------------------------------------------------------ #
    def chat(self, user_text: str, on_event: Callable[[dict[str, Any]], None] | None = None
             ) -> dict[str, Any]:
        text = str(user_text or "").strip()
        if not text:
            return {"ok": False, "message": "پیام خالی است.", "events": []}
        if not self.settings.api_key:
            return {
                "ok": False,
                "message": "کلید API هوش مصنوعی تنظیم نشده است. "
                           "در «تنظیمات → دستیار هوشمند» آدرس، کلید و نام مدل را وارد کنید.",
                "events": [],
            }
        if not self.settings.base_url or not self.settings.model:
            return {"ok": False, "message": "آدرس Base URL یا نام مدل تنظیم نشده است.",
                    "events": []}

        events: list[dict[str, Any]] = []
        self.history.append({"role": "user", "content": text})
        self._trim()

        try:
            client = self._client()
            for _round in range(MAX_TOOL_ROUNDS):
                messages = [self._system_message(), *self.history]
                data = client.chat(messages, tools=self.tools.schemas())
                choice = (data.get("choices") or [{}])[0] or {}
                message = choice.get("message") or {}
                content = str(message.get("content") or "").strip()
                raw_tool_calls = message.get("tool_calls") or []

                assistant_message: dict[str, Any] = {
                    "role": "assistant", "content": content,
                }
                if raw_tool_calls:
                    assistant_message["tool_calls"] = raw_tool_calls
                self.history.append(assistant_message)

                if not raw_tool_calls:
                    if not content:
                        content = "پاسخی از مدل دریافت نشد. نام مدل و آدرس سرویس را بررسی کنید."
                    self._trim()
                    return {"ok": True, "message": content, "events": events}

                for call in raw_tool_calls:
                    function = (call or {}).get("function") or {}
                    name = str(function.get("name") or "")
                    arguments = _parse_arguments(function.get("arguments"))
                    result = self.tools.execute(name, arguments)
                    event = {"tool": name, "arguments": arguments, "result": result}
                    events.append(event)
                    if on_event is not None:
                        try:
                            on_event(event)
                        except Exception:  # pragma: no cover - UI callback only
                            pass
                    self.history.append({
                        "role": "tool",
                        "tool_call_id": str((call or {}).get("id") or ""),
                        "content": status_as_json(result, limit=4000),
                    })
                self._trim()

            fallback = events[-1]["result"] if events else {}
            return {
                "ok": True,
                "message": "درخواست انجام شد اما مدل به سقف گام‌های ابزار رسید. "
                           "خلاصهٔ آخرین نتیجه:\n" + status_as_json(fallback, limit=1200),
                "events": events,
            }
        except AIError as exc:
            log.warning("AI request failed: %s", exc)
            return {"ok": False, "message": str(exc), "events": events}
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("AI assistant failed")
            return {"ok": False, "message": f"خطای دستیار: {exc}", "events": events}

    # ------------------------------------------------------------------ #
    def _trim(self) -> None:
        if len(self.history) <= MAX_HISTORY:
            return
        # Keep pairs intact: drop from the front until a user turn starts.
        trimmed = self.history[-MAX_HISTORY:]
        while trimmed and trimmed[0].get("role") not in ("user",):
            trimmed.pop(0)
        self.history = trimmed


def _parse_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}
