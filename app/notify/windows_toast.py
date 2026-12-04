"""Native Windows toast notifications.

Uses WinRT toast XML through ``winotify`` (pure Python, no build step) so
notifications appear even when the window is closed and the app lives in the
tray. Falls back to a Qt tray balloon when WinRT is unavailable.
"""

from __future__ import annotations

import logging
import platform
from typing import Any, Callable

log = logging.getLogger("takhfifan.toast")

APP_ID = "Takhfifan"


def _is_windows() -> bool:
    return platform.system() == "Windows"


class WindowsNotifier:
    name = "windows"
    label_fa = "اعلان ویندوز"

    def __init__(self, tray_show: Callable[[str, str], None] | None = None):
        self._tray_show = tray_show
        self._available = _is_windows()

    @property
    def is_supported(self) -> bool:
        return self._available

    # ------------------------------------------------------------------ #
    def show(self, title: str, message: str, image_path: str | None = None,
             launch_url: str | None = None) -> tuple[bool, str]:
        if not self._available:
            return self._fallback(title, message)

        try:
            from winotify import Notification, audio

            toast = Notification(
                app_id=APP_ID,
                title=title,
                msg=message,
                icon=image_path or "",
            )
            try:
                toast.set_audio(audio.Default)
            except Exception:
                pass
            if launch_url:
                try:
                    toast.add_actions(label="مشاهده کالا", launch=launch_url)
                except Exception:
                    pass
            toast.show()
            return True, "اعلان ویندوز ارسال شد"
        except Exception as exc:
            log.info("winotify unavailable (%s); falling back to tray", exc)
            return self._fallback(title, message)

    def _fallback(self, title: str, message: str) -> tuple[bool, str]:
        if self._tray_show is not None:
            try:
                self._tray_show(title, message)
                return True, "اعلان از طریق آیکون سیستم ارسال شد"
            except Exception as exc:  # pragma: no cover
                return False, f"خطا: {exc}"
        return False, "اعلان ویندوز در این سیستم در دسترس نیست"

    # ------------------------------------------------------------------ #
    @staticmethod
    def format_deal(deal: dict[str, Any]) -> tuple[str, str]:
        from app.util.text import format_percent, format_toman

        confirmed = deal.get("level") == "confirmed"
        level_fa = "تخفیف تأییدشده" if confirmed else "فرصت نیازمند بررسی"
        discount = deal.get("discount_pct")
        title = f"{level_fa} — {format_percent(discount) if discount is not None else ''}".strip(" —")
        title = f"{title} — {deal.get('title', '')[:60]}"
        lines = [
            f"قیمت: {format_toman(deal.get('current_price'))}",
        ]
        reference = deal.get("reference_price") or deal.get("lowest_price")
        if reference:
            lines.append(f"مرجع بازار (کمترین): {format_toman(reference)}")
        for key, label in (("digikala", "دیجی‌کالا"), ("technolife", "تکنولایف"),
                           ("torob", "ترب")):
            price = (deal.get("source_prices") or {}).get(key)
            if price:
                lines.append(f"{label}: {format_toman(price)}")
        if deal.get("seller"):
            lines.append(f"فروشنده: {deal['seller']}")
        return title, "\n".join(lines)
