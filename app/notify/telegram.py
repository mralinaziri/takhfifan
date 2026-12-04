"""Telegram notification channel.

Uses the user's own bot (BotFather). The token is stored encrypted on disk and
is never written to logs. Messages are HTML-formatted Persian with Toman prices.
"""

from __future__ import annotations

import html
import logging
from typing import Any

from app.util.text import format_int, format_percent, format_toman

log = logging.getLogger("takhfifan.telegram")

API = "https://api.telegram.org"


class TelegramError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def format_deal_message(deal: dict[str, Any], max_len: int = 3800) -> str:
    """Build the Persian HTML message for one deal."""
    level = deal.get("level")
    confirmed = level == "confirmed"
    icon = "✅" if confirmed else "⚠️"
    title_label = "تخفیف تأییدشده" if confirmed else "فرصت نیازمند بررسی"

    title = html.escape(str(deal.get("title") or "کالا"))
    brand = html.escape(str(deal.get("brand") or "") or "")
    model = html.escape(str(deal.get("model") or "") or "")
    seller = html.escape(str(deal.get("seller") or "") or "")
    reason = html.escape(str(deal.get("reason_fa") or "") or "")
    url = str(deal.get("url") or "")

    discount = deal.get("discount_pct")
    header = f"{icon} <b>{html.escape(title_label)}</b>"
    if discount is not None:
        header += f" — <b>{format_percent(float(discount))}</b>"

    lines = [header, "", f"<b>{title}</b>", ""]
    if brand or model:
        parts = [p for p in (brand, model) if p]
        lines.append(f"🏷 برند/مدل: {' — '.join(parts)}")
    lines.append(f"💰 قیمت فعلی: <b>{format_toman(deal.get('current_price'))}</b>")
    if deal.get("original_price"):
        lines.append(f"🏷 قیمت اعلام‌شده: {format_toman(deal.get('original_price'))}")
    reference = deal.get("reference_price") or deal.get("lowest_price")
    if reference:
        lines.append(f"📊 قیمت مرجع (کمترین بازار): {format_toman(reference)}")
    for key, label in (("digikala", "دیجی‌کالا"), ("technolife", "تکنولایف"),
                       ("torob", "ترب")):
        price = (deal.get("source_prices") or {}).get(key)
        if price:
            lines.append(f"🏪 قیمت در {label}: {format_toman(price)}")
    if deal.get("evidence_count"):
        lines.append(f"🔎 تعداد شواهد بازار: {format_int(int(deal['evidence_count']))} فروشنده")
    if seller:
        lines.append(f"🏬 فروشنده: {seller}")
    if reason:
        lines.append(f"📝 {reason}")
    if url:
        lines += ["", f'🔗 <a href="{html.escape(url)}">مشاهده کالا</a>']

    text = "\n".join(lines)
    return text[:max_len]


class TelegramNotifier:
    name = "telegram"
    label_fa = "تلگرام"

    def __init__(self, token: str = "", chat_id: str = "", http=None):
        self.token = (token or "").strip()
        self.chat_id = (chat_id or "").strip()
        self._http = http
        if self._http is None:
            from app.sources.base import HttpClient

            self._http = HttpClient(min_interval=0.8, timeout=20, max_retries=2)

    @property
    def is_configured(self) -> bool:
        return bool(self.token and self.chat_id and ":" in self.token)

    # ------------------------------------------------------------------ #
    def _call(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.token:
            raise TelegramError("توکن تلگرام تنظیم نشده است")
        try:
            body = self._http.post_json(f"{API}/bot{self.token}/{method}", payload)
        except Exception as exc:
            raise TelegramError(f"ارتباط با تلگرام ناموفق: {exc}") from exc
        if not isinstance(body, dict):
            raise TelegramError("پاسخ نامعتبر از تلگرام")
        if not body.get("ok"):
            raise TelegramError(str(body.get("description") or "خطای تلگرام"))
        return body

    def test_connection(self) -> tuple[bool, str]:
        """Validate the token with getMe (never logs the token)."""
        if not self.is_configured:
            return False, "توکن یا شناسه گفتگو تنظیم نشده است"
        try:
            body = self._call("getMe", {})
            user = body.get("result") or {}
            return True, f"اتصال برقرار است — ربات: @{user.get('username', '?')}"
        except TelegramError as exc:
            return False, str(exc)
        except Exception as exc:  # pragma: no cover
            return False, f"خطا: {exc}"

    def send_deal(self, deal: dict[str, Any]) -> tuple[bool, str]:
        if not self.is_configured:
            return False, "تلگرام پیکربندی نشده است"
        text = format_deal_message(deal)
        image_url = deal.get("image_url")
        payload: dict[str, Any] = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        try:
            if image_url:
                # A broken image link or an over-long caption must not lose the
                # alert: fall back to the plain text message below.
                try:
                    photo_payload = {
                        "chat_id": self.chat_id,
                        "photo": image_url,
                        "caption": text[:1024],
                        "parse_mode": "HTML",
                    }
                    body = self._http.post_json(
                        f"{API}/bot{self.token}/sendPhoto", photo_payload
                    )
                    if isinstance(body, dict) and body.get("ok"):
                        return True, "ارسال با تصویر"
                except Exception as exc:
                    log.warning("telegram sendPhoto failed, sending text instead: %s", exc)
            self._call("sendMessage", payload)
            return True, "ارسال شد"
        except TelegramError as exc:
            return False, str(exc)
        except Exception as exc:  # pragma: no cover
            return False, f"خطا: {exc}"

    def send_text(self, text: str) -> tuple[bool, str]:
        if not self.is_configured:
            return False, "تلگرام پیکربندی نشده است"
        try:
            self._call("sendMessage", {
                "chat_id": self.chat_id, "text": text, "parse_mode": "HTML",
                "disable_web_page_preview": True,
            })
            return True, "ارسال شد"
        except TelegramError as exc:
            return False, str(exc)
