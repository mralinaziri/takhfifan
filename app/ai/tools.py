"""Diagnostic and repair tools the AI assistant may call.

Every tool is defensive: a failure returns ``{"ok": False, "error": ...}``
instead of raising, so a broken source can never crash the chat. Tools only use
the application's own services (database, scheduler, source adapters); nothing
here bypasses their validation or touches secrets.
"""

from __future__ import annotations

import json
import logging
import socket
from typing import Any

from app.db import utcnow

log = logging.getLogger("takhfifan.ai.tools")

SOURCE_NAMES_FA = {
    "digikala": "دیجی‌کالا",
    "technolife": "تکنولایف",
    "torob": "ترب",
    "emalls": "ایمالز",
}

#: DNS host checked by :meth:`HealingTools.test_sources`. Adapters may override
#: it with their own ``dns_host`` attribute.
SOURCE_HOSTS = {
    "digikala": "api.digikala.com",
    "technolife": "www.technolife.com",
    "torob": "api.torob.com",
    "emalls": "emalls.ir",
}

#: Only an actual captcha wall means the source must be switched off.
_CAPTCHA_HINTS = ("captcha", "arcaptcha", "کپچا", "کپ‌چا")

#: Explicit provider blocks. Transient failures (DNS, timeout, empty response,
#: 5xx, 429 rate limit) are deliberately absent: disabling a source for them
#: would silently drop coverage until the user notices.
_BLOCK_HINTS = (
    "http 403", "403:", "(403)", "http 490", "490:", "(490)",
    "forbidden", "access denied", "مسدود شده", "دسترسی مسدود", "blocked",
)


def _clip(value: Any, limit: int = 700) -> str:
    text = str(value or "")
    return text[:limit]


def _int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _has_captcha(text: str) -> bool:
    lowered = (text or "").lower()
    return any(hint in lowered for hint in _CAPTCHA_HINTS)


def _definite_block(text: str) -> bool:
    """A captcha wall or an explicit 403/490 block — never a transient error."""
    lowered = (text or "").lower()
    return _has_captcha(lowered) or any(hint in lowered for hint in _BLOCK_HINTS)


class HealingTools:
    """Registry of read-only diagnostics and repair actions."""

    def __init__(self, *, db, settings, pipeline: Any = None, scheduler: Any = None):
        self.db = db
        self.settings = settings
        self.pipeline = pipeline
        self.scheduler = scheduler

    # ------------------------------------------------------------------ #
    # OpenAI tool definitions
    # ------------------------------------------------------------------ #
    def schemas(self) -> list[dict[str, Any]]:
        def tool(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
            return {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "additionalProperties": False,
                    },
                },
            }

        return [
            tool("system_status",
                 "Live status: monitor loop, scan runs, enabled sources and their "
                 "block state. Call before diagnosing anything.",
                 {}),
            tool("recent_logs",
                 "Recent application log lines (secrets already redacted).",
                 {"limit": {"type": "integer", "minimum": 1, "maximum": 200},
                  "level": {"type": "string",
                            "enum": ["all", "info", "warning", "error"]}}),
            tool("close_stuck_scans",
                 "Close every scan row stuck in status='running' so reports and the "
                 "monitor stop looking frozen. This is the fix for 'scans are stuck'.",
                 {}),
            tool("test_sources",
                 "DNS + live connectivity test of every price source. "
                 "When disable_broken is true, a source that fails with a captcha or "
                 "an explicit block is switched off in settings so scans stop failing.",
                 {"disable_broken": {"type": "boolean"},
                  "sources": {"type": "array", "items": {"type": "string"}}}),
        ]

    # ------------------------------------------------------------------ #
    def execute(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = dict(arguments or {})
        handler = {
            "system_status": self.system_status,
            "recent_logs": self.recent_logs,
            "close_stuck_scans": self.close_stuck_scans,
            "test_sources": self.test_sources,
        }.get(name)
        if handler is None:
            return {"ok": False, "error": f"ابزار ناشناخته: {name}"}
        try:
            result = handler(**args)
        except TypeError as exc:
            return {"ok": False, "error": f"پارامترهای نامعتبر برای {name}: {exc}"}
        except Exception as exc:  # never let a tool break the chat
            log.exception("healing tool %s failed", name)
            return {"ok": False, "error": f"{type(exc).__name__}: {_clip(exc, 300)}"}
        return result if isinstance(result, dict) else {"ok": True, "result": result}

    # ------------------------------------------------------------------ #
    # Diagnostics
    # ------------------------------------------------------------------ #
    def system_status(self) -> dict[str, Any]:
        running = self._running_scans()
        recent = [
            {
                "id": row.get("id"), "source": row.get("source"),
                "status": row.get("status"), "started_at": row.get("started_at"),
                "finished_at": row.get("finished_at"),
                "items_found": row.get("items_found"), "error": _clip(row.get("error"), 200),
            }
            for row in self.db.recent_scans(12)
        ]
        monitor: dict[str, Any] = {}
        if self.scheduler is not None:
            try:
                monitor = self.scheduler.status()
            except Exception as exc:
                monitor = {"error": _clip(exc, 200)}
        sources = {}
        try:
            enabled = set(self.settings.enabled_sources)
        except Exception:
            enabled = set()
        for name in ("digikala", "technolife", "torob", "emalls"):
            last = None
            try:
                last = self.db.last_scan(name)
            except Exception:
                pass
            sources[name] = {
                "name_fa": SOURCE_NAMES_FA.get(name, name),
                "enabled": name in enabled,
                "last_scan": ({k: last.get(k) for k in
                               ("status", "started_at", "finished_at", "items_found", "error")}
                              if last else None),
                "block_status": self._block_status(name),
            }
        errors = [row.get("message") for row in self.db.list_logs(8, level="error")]
        return {
            "ok": True,
            "now": utcnow(),
            "monitor": monitor,
            "scans": {"running": running, "recent": recent},
            "sources": sources,
            "last_errors": errors,
        }

    def recent_logs(self, limit: int = 60, level: str = "all") -> dict[str, Any]:
        rows = self.db.list_logs(max(1, min(_int(limit, 60), 200)),
                                 level=None if level in (None, "", "all") else level)
        return {
            "ok": True,
            "logs": [
                {"ts": row.get("ts"), "level": row.get("level"),
                 "source": row.get("source"), "message": _clip(row.get("message"), 500)}
                for row in rows
            ],
        }

    def _running_scans(self) -> int:
        try:
            return int(self.db.running_scan_count())
        except Exception:
            rows = self.db.recent_scans(500)
            return sum(1 for row in rows if row.get("status") == "running")

    def _block_status(self, name: str) -> dict[str, Any] | None:
        adapter = None
        if self.pipeline is not None:
            try:
                adapter = self.pipeline.adapters.get(name)
            except Exception:
                adapter = None
        getter = getattr(adapter, "block_status", None)
        if callable(getter):
            try:
                return getter()
            except Exception:
                return None
        return None

    # ------------------------------------------------------------------ #
    # Repairs
    # ------------------------------------------------------------------ #
    def close_stuck_scans(self) -> dict[str, Any]:
        before = self._running_scans()
        closed = int(self.db.close_stale_scans(
            "دستیار هوشمند: اسکن گیرکرده بسته شد") or 0)
        after = self._running_scans()
        try:
            self.db.add_log("warning",
                            f"دستیار هوشمند {closed} اسکن گیرکرده را بست", "ai")
        except Exception:
            pass
        return {
            "ok": True,
            "found": before,
            "closed": closed,
            "remaining": after,
            "message": (f"{closed} اسکن گیرکرده بسته شد." if closed
                        else "هیچ اسکن گیرکرده‌ای پیدا نشد."),
        }

    def test_sources(self, disable_broken: bool = True,
                     sources: list[str] | None = None) -> dict[str, Any]:
        if sources:
            names = [name for name in sources if name in SOURCE_HOSTS]
        else:
            try:
                names = list(self.settings.enabled_sources)
            except Exception:
                names = list(SOURCE_HOSTS)
        if not names:
            names = list(SOURCE_HOSTS)

        results: dict[str, Any] = {}
        disabled: list[str] = []
        for name in names:
            adapter = None
            if self.pipeline is not None:
                try:
                    adapter = self.pipeline.adapters.get(name)
                except Exception:
                    adapter = None
            host = getattr(adapter, "dns_host", None) or SOURCE_HOSTS.get(name)
            dns_ok = False
            dns_error = ""
            try:
                socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
                dns_ok = True
            except Exception as exc:
                dns_error = _clip(exc, 200)
            status: dict[str, Any] = {"dns_ok": dns_ok, "dns_error": dns_error}
            if adapter is None:
                status.update({"ok": dns_ok,
                               "message": "آداپتور منبع در دسترس نیست" if not dns_ok
                               else "DNS پاسخ داد اما آداپتور منبع بارگذاری نشده است"})
            else:
                try:
                    health = adapter.health_check()
                    status.update(health.to_dict() if hasattr(health, "to_dict")
                                  else {"ok": bool(health)})
                except Exception as exc:
                    status.update({"ok": False, "message": "خطای تست اتصال",
                                   "detail": _clip(exc, 300)})
            text = f"{status.get('message', '')} {status.get('detail', '')} {dns_error}"
            captcha = _has_captcha(text)
            blocked = _definite_block(text)
            status["captcha"] = captcha
            status["definite_block"] = blocked
            if not status.get("ok"):
                status.setdefault("suggestion",
                                  "خاموش کردن موقت منبع تا رفع کپچا/بلاک" if blocked
                                  else "بررسی اتصال اینترنت یا DNS؛ خطا موقتی است")
                if blocked and disable_broken:
                    try:
                        self.settings.set(f"source_{name}", False)
                        disabled.append(name)
                        status["auto_disable"] = "disabled"
                    except Exception as exc:
                        status["disable_error"] = _clip(exc, 200)
                elif blocked:
                    status["auto_disable"] = "skipped"
                else:
                    # Never switch a source off for a temporary failure.
                    status["auto_disable"] = "skipped_transient"
            results[name] = status

        if disabled:
            try:
                self.db.add_log("warning",
                                "دستیار هوشمند منابع خراب را خاموش کرد: "
                                + ", ".join(SOURCE_NAMES_FA.get(n, n) for n in disabled),
                                "ai")
            except Exception:
                pass
        return {
            "ok": all(bool(item.get("ok")) for item in results.values()),
            "results": results,
            "disabled": disabled,
            "message": ("همه منابع پاسخ دادند." if not disabled and
                        all(bool(i.get("ok")) for i in results.values())
                        else f"{len(disabled)} منبع خراب خاموش شد."),
        }


def status_as_json(status: dict[str, Any], limit: int = 6000) -> str:
    """Compact JSON for the model prompt (bounded)."""
    try:
        text = json.dumps(status, ensure_ascii=False, default=str)
    except Exception:
        text = str(status)
    return text[:limit]
