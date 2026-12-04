"""Notification dispatch with duplicate suppression.

A user must never be spammed. We notify when something *meaningful* happened:
a new deal, a level upgrade (potential -> confirmed), or a real price drop.
Anything else is recorded but stays silent.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.db import Database

log = logging.getLogger("takhfifan.notify")

MIN_PRICE_DROP_RATIO = 0.03   # 3%
MIN_PRICE_DROP_TOMAN = 50_000


@dataclass
class NotifyDecision:
    notify: bool
    reason: str


class NotificationManager:
    def __init__(self, db: Database, channels: dict[str, Any] | None = None,
                 enabled: dict[str, bool] | None = None):
        self.db = db
        self.channels = channels or {}
        self.enabled = enabled if enabled is not None else {
            "telegram": False, "windows": True,
        }

    # ------------------------------------------------------------------ #
    def set_enabled(self, channel: str, value: bool) -> None:
        self.enabled[channel] = bool(value)

    def should_notify(self, deal: dict[str, Any]) -> NotifyDecision:
        """Decide whether this deal is new information worth an alert."""
        key = f"notif:{deal.get('match_key') or deal.get('product_id')}:{deal.get('level')}"
        raw = self.db.get_state(key)
        new_price = deal.get("current_price")
        level = deal.get("level")

        if not raw:
            return NotifyDecision(True, "new_deal")
        try:
            state = json.loads(raw)
        except (TypeError, ValueError):
            state = {}

        old_price = state.get("price")
        old_level = state.get("level")

        if level == "confirmed" and old_level == "potential":
            return NotifyDecision(True, "level_upgrade")

        if isinstance(new_price, int) and isinstance(old_price, int) and old_price > 0:
            drop = old_price - new_price
            if new_price < old_price and (
                drop >= MIN_PRICE_DROP_TOMAN and drop / old_price >= MIN_PRICE_DROP_RATIO
            ):
                return NotifyDecision(True, "price_drop")

        return NotifyDecision(False, "duplicate")

    # ------------------------------------------------------------------ #
    def notify_deal(self, deal: dict[str, Any], evaluation: Any = None) -> list[dict[str, Any]]:
        decision = self.should_notify(deal)
        if not decision.notify:
            log.debug("suppressing duplicate notification for %s", deal.get("title"))
            return []

        payload = dict(deal)
        if evaluation is not None:
            payload["reason_fa"] = getattr(evaluation, "reason_fa", deal.get("reason_fa"))
            payload["discount_pct"] = getattr(evaluation, "discount", deal.get("discount_pct"))

        results: list[dict[str, Any]] = []
        if self.enabled.get("windows"):
            results.append(self._dispatch("windows", payload))
        if self.enabled.get("telegram"):
            results.append(self._dispatch("telegram", payload))

        self._mark_notified(payload, decision.reason)
        return results

    # ------------------------------------------------------------------ #
    def _dispatch(self, channel: str, deal: dict[str, Any]) -> dict[str, Any]:
        notifier = self.channels.get(channel)
        if notifier is None:
            return {"channel": channel, "ok": False, "message": "کانال در دسترس نیست"}

        ok, message = False, ""
        try:
            if channel == "telegram":
                ok, message = notifier.send_deal(deal)
            elif channel == "windows":
                title, body = notifier.format_deal(deal)
                ok, message = notifier.show(title, body, deal.get("image_url"), deal.get("url"))
            else:
                ok, message = notifier.send(deal)
        except Exception as exc:
            message = str(exc)
            log.exception("notification via %s failed", channel)

        self.db.add_notification(deal.get("deal_id"), channel, deal.get("title", "")[:120],
                                 ok, None if ok else message[:400])
        if ok:
            self.db.add_log("info", f"اعلان {'تلگرام' if channel == 'telegram' else 'ویندوز'}: "
                                    f"{deal.get('title', '')[:60]}", "notify")
        return {"channel": channel, "ok": ok, "message": message}

    def _mark_notified(self, deal: dict[str, Any], reason: str) -> None:
        key = f"notif:{deal.get('match_key') or deal.get('product_id')}:{deal.get('level')}"
        self.db.set_state(key, json.dumps({
            "price": deal.get("current_price"),
            "level": deal.get("level"),
            "deal_id": deal.get("deal_id"),
            "reason": reason,
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }, ensure_ascii=False))

    # ------------------------------------------------------------------ #
    def test_channels(self) -> list[dict[str, Any]]:
        """Used by the settings screen's «تست» buttons."""
        out: list[dict[str, Any]] = []
        tg = self.channels.get("telegram")
        if tg is not None:
            ok, message = tg.test_connection()
            out.append({"channel": "telegram", "ok": ok, "message": message})
        win = self.channels.get("windows")
        if win is not None:
            ok, message = win.show("تخفیفیان", "اعلان‌های ویندوز فعال است.")
            out.append({"channel": "windows", "ok": ok, "message": message})
        return out
