"""The «دستیار هوشمند و رفع خطا» page: live diagnostics and a chat assistant.

The assistant can read the live status and run read-only/repair tools
(closing stuck scans, testing sources, reading logs). It never receives secrets.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.ai.assistant import AIAssistant
from app.ai.settings import AISettings
from app.ai.tools import SOURCE_NAMES_FA, HealingTools
from app.ui import icons, theme
from app.ui.context import AppContext
from app.util.dates import format_relative_fa

TOOL_LABELS_FA = {
    "system_status": "بررسی وضعیت زنده",
    "recent_logs": "خواندن لاگ‌ها",
    "close_stuck_scans": "بستن اسکن‌های گیرکرده",
    "test_sources": "تست اتصال منابع",
}


class _ChatWorker(QThread):
    event = Signal(dict)
    done = Signal(dict)

    def __init__(self, assistant: AIAssistant, text: str, parent=None):
        super().__init__(parent)
        self.assistant = assistant
        self.text = text

    def run(self) -> None:  # noqa: D401
        try:
            result = self.assistant.chat(self.text, on_event=self.event.emit)
        except Exception as exc:  # pragma: no cover - defensive
            result = {"ok": False, "message": f"خطای دستیار: {exc}", "events": []}
        self.done.emit(result)


class _FnWorker(QThread):
    done = Signal(object)

    def __init__(self, fn: Callable[[], Any], parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self) -> None:  # noqa: D401
        try:
            self.done.emit(self.fn())
        except Exception as exc:  # pragma: no cover - defensive
            self.done.emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"})


class AssistantPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setLayoutDirection(Qt.RightToLeft)
        self.ai_settings = AISettings(ctx.db, getattr(ctx.settings, "secrets", None))
        self.tools = HealingTools(
            db=ctx.db,
            settings=ctx.settings,
            pipeline=getattr(ctx, "pipeline", None),
            scheduler=getattr(ctx, "scheduler", None),
        )
        self.assistant = AIAssistant(self.ai_settings, self.tools)
        self._chat_worker: _ChatWorker | None = None
        self._busy_workers: list[_FnWorker] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 24)
        outer.setSpacing(12)

        head = QLabel("دستیار هوشمند و رفع خطا")
        head.setObjectName("H1")
        outer.addWidget(head)
        sub = QLabel("وضعیت زندهٔ برنامه را می‌بیند و با ابزارهای تعمیر داخلی، "
                     "اسکن گیرکرده و اتصال منابع را همان‌جا بررسی و اصلاح می‌کند.")
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        outer.addWidget(sub)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_chat_card(), 1)
        body.addWidget(self._build_status_card(), 0)
        outer.addLayout(body, 1)

        self.refresh()

    # ------------------------------------------------------------------ #
    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        card.setStyleSheet("QFrame#Card { background: #FFFFFF; border: 1px solid #E5E9F2;"
                           " border-radius: 14px; }")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        return card, layout

    def _build_chat_card(self) -> QWidget:
        card, layout = self._card()
        title = QLabel("گفتگو با دستیار")
        title.setObjectName("H2")
        layout.addWidget(title)

        self.config_status = QLabel("")
        self.config_status.setObjectName("MutedSmall")
        self.config_status.setWordWrap(True)
        layout.addWidget(self.config_status)

        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(False)
        self.chat.setMinimumHeight(300)
        self.chat.setStyleSheet(
            "QTextBrowser { background: #F8FAFC; border: 1px solid #E5E9F2;"
            " border-radius: 10px; padding: 8px; }")
        layout.addWidget(self.chat, 1)

        quick = QHBoxLayout()
        quick.setSpacing(8)
        for label, prompt in (
            ("اسکن‌ها گیر کرده", "اسکن‌ها گیر کرده‌اند و وضعیت به‌روز نمی‌شود؛ بررسی و رفع کن."),
            ("منبعی جواب نمی‌دهد", "یکی از منابع قیمت پاسخ نمی‌دهد؛ علت را پیدا کن."),
            ("وضعیت پایش", "خلاصه‌ای از وضعیت پایش و آخرین خطاها بده."),
        ):
            btn = QPushButton(label)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, p=prompt: self._prefill(p))
            quick.addWidget(btn)
        quick.addStretch(1)
        reset = QPushButton("گفتگوی جدید")
        reset.clicked.connect(self._reset_chat)
        quick.addWidget(reset)
        layout.addLayout(quick)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("مشکل را بنویسید…  مثلاً: اسکن‌ها گیر کرده یا منبعی خطا می‌دهد")
        self.input.setMaximumHeight(78)
        self.send_btn = QPushButton("  ارسال")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.setIcon(icons.icon("bolt", "#FFFFFF", 15))
        self.send_btn.clicked.connect(self._send)
        input_row.addWidget(self.input, 1)
        input_row.addWidget(self.send_btn, 0, Qt.AlignBottom)
        layout.addLayout(input_row)

        self.busy_label = QLabel("")
        self.busy_label.setObjectName("MutedSmall")
        layout.addWidget(self.busy_label)
        self._append("system", "سلام! وضعیت برنامه را می‌بینم و می‌توانم خطاهای پایش را "
                               "بررسی و رفع کنم.")
        return card

    def _build_status_card(self) -> QWidget:
        card, layout = self._card()
        card.setFixedWidth(340)
        title = QLabel("وضعیت زنده")
        title.setObjectName("H2")
        layout.addWidget(title)

        self.status_labels: dict[str, QLabel] = {}
        for key, label in (
            ("monitor", "پایش"),
            ("scans", "اسکن‌ها"),
            ("sources", "منابع"),
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            name = QLabel(label)
            name.setObjectName("Muted")
            name.setMinimumWidth(90)
            value = QLabel("—")
            value.setWordWrap(True)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            value.setStyleSheet("font-weight: 700;")
            row.addWidget(name)
            row.addWidget(value, 1)
            self.status_labels[key] = value
            layout.addLayout(row)

        tools_title = QLabel("آخرین خطاها")
        tools_title.setObjectName("Muted")
        layout.addWidget(tools_title)
        self.log_tail = QPlainTextEdit()
        self.log_tail.setReadOnly(True)
        self.log_tail.setFixedHeight(140)
        self.log_tail.setStyleSheet("font-size: 11px; background: #F8FAFC;")
        layout.addWidget(self.log_tail)

        buttons = QHBoxLayout()
        refresh = QPushButton("  به‌روزرسانی")
        refresh.setIcon(icons.icon("refresh", theme.ACCENT, 14))
        refresh.clicked.connect(self._refresh_status)
        scans = QPushButton("بستن اسکن‌های گیرکرده")
        scans.clicked.connect(self._close_scans)
        buttons.addWidget(refresh)
        buttons.addWidget(scans)
        layout.addLayout(buttons)
        layout.addStretch(1)
        return card

    # ------------------------------------------------------------------ #
    def refresh(self) -> None:
        configured = self.ai_settings.is_configured
        if configured:
            self.config_status.setText(
                f"دستیار فعال — مدل {self.ai_settings.model} · "
                f"کلید {self.ai_settings.masked_key()}")
            self.config_status.setStyleSheet(f"color: {theme.SUCCESS};")
        else:
            self.config_status.setText(
                "کلید API تنظیم نشده است. در «تنظیمات → دستیار هوشمند» آدرس، "
                "کلید و نام مدل را وارد کنید تا گفتگو فعال شود.")
            self.config_status.setStyleSheet(f"color: {theme.WARNING};")
        self.send_btn.setEnabled(configured)
        self._refresh_status()

    def _refresh_status(self) -> None:
        try:
            state = self.ctx.scheduler.status()
        except Exception:
            state = {}
        if state.get("paused"):
            monitor = "متوقف"
            color = theme.WARNING
        elif state.get("running"):
            monitor = "در حال پایش"
            color = theme.SUCCESS
        else:
            monitor = "غیرفعال"
            color = theme.DANGER
        self._set_label("monitor", monitor, color)

        try:
            running = self.ctx.db.running_scan_count()
        except Exception:
            running = 0
        try:
            recent = self.ctx.db.recent_scans(4)
            last = next((r for r in recent if r.get("status") != "running"), None)
            last_text = (f" · آخرین: {SOURCE_NAMES_FA.get(last.get('source'), last.get('source'))}"
                         f" {last.get('status')}") if last else ""
        except Exception:
            last_text = ""
        self._set_label("scans", f"{running} در حال اجرا{last_text}",
                        theme.DANGER if running > 6 else theme.TEXT)

        try:
            enabled = self.ctx.settings.enabled_sources
            names = "، ".join(SOURCE_NAMES_FA.get(n, n) for n in enabled) or "هیچ"
            adapter = getattr(getattr(self.ctx, "pipeline", None), "adapters", {}).get("torob")
            if adapter is not None and hasattr(adapter, "block_status"):
                block = adapter.block_status()
                if block.get("blocked"):
                    names += f" · ترب قفل ({block.get('seconds_left', 0) // 60} دقیقه)"
            self._set_label("sources", names)
        except Exception:
            self._set_label("sources", "نامشخص")

        try:
            errors = self.ctx.db.list_logs(6, level="error")
            lines = [f"{format_relative_fa(r.get('ts'))} — {r.get('message', '')[:160]}"
                     for r in errors]
            self.log_tail.setPlainText("\n".join(lines) if lines else "خطای ثبت‌شده‌ای نیست.")
        except Exception:
            self.log_tail.setPlainText("خواندن لاگ ناموفق بود.")

    def _set_label(self, key: str, text: str, color: str = theme.TEXT) -> None:
        label = self.status_labels.get(key)
        if label is None:
            return
        label.setText(str(text))
        label.setStyleSheet(f"font-weight: 700; color: {color};")

    # ------------------------------------------------------------------ #
    def _prefill(self, text: str) -> None:
        self.input.setPlainText(text)
        self.input.setFocus()

    def _reset_chat(self) -> None:
        self.assistant.reset()
        self.chat.clear()
        self._append("system", "گفتگوی جدید آغاز شد.")

    def _send(self) -> None:
        text = self.input.toPlainText().strip()
        if not text or (self._chat_worker is not None and self._chat_worker.isRunning()):
            return
        if not self.ai_settings.is_configured:
            self.ctx.toast("دستیار", "ابتدا در تنظیمات، کلید API دستیار را وارد کنید.")
            return
        self.input.clear()
        self._append("user", text)
        self.send_btn.setEnabled(False)
        self.busy_label.setText("در حال فکر کردن…")
        self._chat_worker = _ChatWorker(self.assistant, text, self)
        self._chat_worker.event.connect(self._on_event)
        self._chat_worker.done.connect(self._on_done)
        self._chat_worker.start()

    def _on_event(self, event: dict[str, Any]) -> None:
        tool = str(event.get("tool") or "")
        if tool:
            self.busy_label.setText(f"اجرای ابزار: {TOOL_LABELS_FA.get(tool, tool)}…")

    def _on_done(self, result: dict[str, Any]) -> None:
        self.send_btn.setEnabled(self.ai_settings.is_configured)
        self.busy_label.setText("")
        ok = bool(result.get("ok"))
        message = str(result.get("message") or "")
        self._append("assistant" if ok else "error", message)
        for event in result.get("events") or []:
            tool = str(event.get("tool") or "")
            outcome = event.get("result") or {}
            summary = outcome.get("message") or outcome.get("error") or ""
            if tool and summary:
                self._append("tool", f"• {TOOL_LABELS_FA.get(tool, tool)}: {summary}")
        self._refresh_status()

    def _append(self, role: str, text: str) -> None:
        if not text:
            return
        label = {
            "user": f"<b style='color:{theme.PRIMARY}'>شما:</b>",
            "assistant": "<b style='color:#059669'>دستیار:</b>",
            "system": "<b style='color:#64748B'>سیستم:</b>",
            "tool": "<b style='color:#2563EB'>ابزار:</b>",
            "error": "<b style='color:#DC2626'>خطا:</b>",
        }.get(role, "<b>:</b>")
        body = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
        self.chat.append(f"<p style='margin:6px 0'>{label} {body}</p>")

    # ------------------------------------------------------------------ #
    def _close_scans(self) -> None:
        self._run_tool(self.tools.close_stuck_scans, "بستن اسکن‌های گیرکرده")

    def _run_tool(self, fn: Callable[[], Any], title: str) -> None:
        self.busy_label.setText(f"{title}…")
        worker = _FnWorker(fn, self)
        self._busy_workers.append(worker)

        def finished(result: Any) -> None:
            self.busy_label.setText("")
            data = result if isinstance(result, dict) else {"ok": True, "result": result}
            ok = bool(data.get("ok"))
            detail = data.get("message") or data.get("error") or "انجام شد."
            self._append("tool", f"{'✅' if ok else '⚠️'} {title} — {detail}")
            self.ctx.toast(title if ok else "خطا", str(detail))
            self.refresh()
            if worker in self._busy_workers:
                self._busy_workers.remove(worker)

        worker.done.connect(finished)
        worker.start()
