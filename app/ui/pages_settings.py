"""Settings, notifications history, logs and the source self-test page."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QDoubleSpinBox,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui import icons, theme
from app.ui.context import AppContext
from app.ui.widgets import EmptyState, SectionHeader, badge
from app.util.dates import format_date_fa, format_relative_fa
from app.util.text import format_int


class SettingsPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 26)
        outer.setSpacing(14)

        head = QLabel("تنظیمات")
        head.setObjectName("H1")
        outer.addWidget(head)
        sub = QLabel("همه تنظیمات بلافاصله اعمال می‌شود")
        sub.setObjectName("Muted")
        outer.addWidget(sub)

        from PySide6.QtWidgets import QScrollArea

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("SettingsInner")
        inner.setStyleSheet("QWidget#SettingsInner { background: transparent; }")
        scroll.setWidget(inner)
        self.inner_layout = QVBoxLayout(inner)
        self.inner_layout.setContentsMargins(0, 0, 0, 0)
        self.inner_layout.setSpacing(14)
        outer.addWidget(scroll, 1)

        self._build_monitoring()
        self._build_detection()
        self._build_blocklist()
        self._build_notifications()
        self._build_ai()
        self._build_startup()
        self._build_data()
        self.inner_layout.addStretch(1)

    # ------------------------------------------------------------------ #
    def _section(self, title: str, subtitle: str = "") -> QVBoxLayout:
        card = QFrame()
        card.setObjectName("Card")
        card.setStyleSheet("QFrame#Card { background: #FFFFFF; border: 1px solid #E5E9F2;"
                           " border-radius: 14px; }")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        header = QLabel(title)
        header.setObjectName("H2")
        layout.addWidget(header)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("MutedSmall")
            s.setWordWrap(True)
            layout.addWidget(s)
        self.inner_layout.addWidget(card)
        return layout

    # ------------------------------------------------------------------ #
    def _form_row(self, label_text: str, field: QWidget, field_width: int = 200,
                  hint: str = "") -> QHBoxLayout:
        """A single RTL form row: label on the right, field to its left."""
        row = QHBoxLayout()
        row.setSpacing(18)
        lbl = QLabel(label_text)
        lbl.setObjectName("Muted")
        lbl.setMinimumWidth(180)
        lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        field.setFixedWidth(field_width)
        row.addWidget(lbl)
        row.addWidget(field)
        if hint:
            hint_label = QLabel(hint)
            hint_label.setObjectName("MutedSmall")
            row.addWidget(hint_label)
        row.addStretch(1)
        return row

    def _checkbox_row(self, *checks: QCheckBox) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(38)
        for check in checks:
            check.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            row.addWidget(check)
        row.addStretch(1)
        return row

    # ------------------------------------------------------------------ #
    def _build_monitoring(self) -> None:
        layout = self._section("پایش منابع", "منابعی که به‌صورت خودکار بررسی می‌شوند")

        self.source_checks: dict[str, QCheckBox] = {}
        checks = []
        for key, label in (("digikala", "دیجیکالا — شگفت‌انگیزها"),
                           ("technolife", "تکنولایف — لوازم خانگی"),
                           ("torob", "ترب — تأیید قیمت"),
                           ("emalls", "ایمالز — تأیید ثانویه")):
            check = QCheckBox(label)
            check.setChecked(bool(self.ctx.settings.get(f"source_{key}", True)))
            check.toggled.connect(lambda v, k=key: self.ctx.settings.set(f"source_{k}", v))
            self.source_checks[key] = check
            checks.append(check)
        layout.addLayout(self._checkbox_row(checks[0], checks[1]))
        layout.addLayout(self._checkbox_row(checks[2], checks[3]))

        self.interval = QSpinBox()
        self.interval.setRange(1, 1440)
        self.interval.setSuffix(" دقیقه")
        self.interval.setValue(int(self.ctx.settings.get("interval_minutes", 30)))
        self.interval.valueChanged.connect(
            lambda v: self.ctx.settings.set("interval_minutes", v))
        layout.addLayout(self._form_row("فاصله اسکن کامل", self.interval))

        self.amazing_interval = QSpinBox()
        self.amazing_interval.setRange(1, 1440)
        self.amazing_interval.setSuffix(" دقیقه")
        self.amazing_interval.setValue(int(self.ctx.settings.get("amazing_interval_minutes", 15)))
        self.amazing_interval.valueChanged.connect(
            lambda v: self.ctx.settings.set("amazing_interval_minutes", v))
        layout.addLayout(self._form_row("فاصله اسکن تخفیف‌ها", self.amazing_interval))

        self.max_pages = QSpinBox()
        self.max_pages.setRange(1, 10)
        self.max_pages.setSuffix(" صفحه")
        self.max_pages.setValue(int(self.ctx.settings.get("max_scan_pages", 2)))
        self.max_pages.valueChanged.connect(
            lambda v: self.ctx.settings.set("max_scan_pages", v))
        layout.addLayout(self._form_row("عمق هر اسکن", self.max_pages))

        focus = QCheckBox("تمرکز روی لوازم ورزشی (کوهنوردی و بدنسازی)")
        focus.setChecked(bool(self.ctx.settings.get("focus_sports", True)))
        focus.toggled.connect(lambda v: self.ctx.settings.set("focus_sports", v))
        layout.addLayout(self._checkbox_row(focus))

        self.max_evaluations = QSpinBox()
        self.max_evaluations.setRange(1, 500)
        self.max_evaluations.setSuffix(" کالا")
        self.max_evaluations.setValue(int(self.ctx.settings.get("max_evaluations", 60)))
        self.max_evaluations.valueChanged.connect(
            lambda v: self.ctx.settings.set("max_evaluations", v))
        layout.addLayout(self._form_row("حداکثر کالا در هر اسکن", self.max_evaluations,
                                        hint="کالاهای ورزشی و شگفت‌انگیز در اولویت‌اند"))

    def _build_detection(self) -> None:
        layout = self._section("تشخیص تخفیف واقعی", "قواعد احراز تخفیف و مرجع قیمت")

        self.threshold = QDoubleSpinBox()
        self.threshold.setRange(1, 95)
        self.threshold.setDecimals(0)
        self.threshold.setSuffix(" ٪")
        self.threshold.setValue(float(self.ctx.settings.get("threshold_percent", 30)))
        self.threshold.valueChanged.connect(
            lambda v: self.ctx.settings.set("threshold_percent", v))
        layout.addLayout(self._form_row("آستانه تخفیف تأییدشده", self.threshold))

        self.potential = QDoubleSpinBox()
        self.potential.setRange(1, 95)
        self.potential.setDecimals(0)
        self.potential.setSuffix(" ٪")
        self.potential.setValue(float(self.ctx.settings.get("potential_threshold_percent", 15)))
        self.potential.valueChanged.connect(
            lambda v: self.ctx.settings.set("potential_threshold_percent", v))
        layout.addLayout(self._form_row("آستانه نیازمند بررسی", self.potential))

        self.min_sellers = QSpinBox()
        self.min_sellers.setRange(1, 20)
        self.min_sellers.setSuffix(" فروشنده")
        self.min_sellers.setValue(int(self.ctx.settings.get("min_sellers", 3)))
        self.min_sellers.valueChanged.connect(
            lambda v: self.ctx.settings.set("min_sellers", v))
        layout.addLayout(self._form_row("حداقل فروشنده برای تأیید", self.min_sellers))

        note = QLabel("قیمت «اصلی» اعلام‌شده توسط فروشنده هرگز به‌عنوان مبنای تخفیف استفاده نمی‌شود؛ "
                      "مرجع، کمترین قیمت معتبر بازار است و قیمت دیجی‌کالا، تکنولایف و ترب "
                      "در کنار آن نمایش داده می‌شود.")
        note.setObjectName("MutedSmall")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignRight)
        layout.addWidget(note)

    # ------------------------------------------------------------------ #
    def _build_blocklist(self) -> None:
        layout = self._section(
            "فهرست سیاه فروشندگان",
            "قیمت این فروشندگان در محاسبهٔ «کمترین قیمت معتبر بازار» نادیده گرفته می‌شود."
            " نام باید همان‌طور نوشته شود که در منابع بازار دیده می‌شود.")

        self.blocklist_table = QTableWidget(0, 2)
        self.blocklist_table.setHorizontalHeaderLabels(["فروشنده", "دلیل"])
        self.blocklist_table.verticalHeader().setVisible(False)
        self.blocklist_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.blocklist_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.blocklist_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.blocklist_table.setFixedHeight(160)
        layout.addWidget(self.blocklist_table)
        self._fill_blocklist()

        buttons = QHBoxLayout()
        add = QPushButton("افزودن فروشنده")
        add.setObjectName("PrimaryButton")
        add.clicked.connect(self._add_blocked_seller)
        remove = QPushButton("حذف انتخاب‌شده")
        remove.setObjectName("DangerButton")
        remove.clicked.connect(self._remove_blocked_seller)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addLayout(buttons)

    def _fill_blocklist(self) -> None:
        rows = list(self.ctx.db.blocked_sellers().items())
        self.blocklist_table.setRowCount(len(rows))
        for i, (seller, reason) in enumerate(rows):
            for col, text in enumerate((seller, reason or "—")):
                item = QTableWidgetItem(str(text))
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.blocklist_table.setItem(i, col, item)
            self.blocklist_table.setRowHeight(i, 34)

    def _add_blocked_seller(self) -> None:
        name, accepted = QInputDialog.getText(
            self, "افزودن فروشنده به فهرست سیاه", "نام فروشنده:")
        name = (name or "").strip()
        if not accepted or not name:
            return
        if name in self.ctx.db.blocked_sellers():
            self.ctx.toast("فهرست سیاه", "این فروشنده از قبل در فهرست است.")
            return
        reason, accepted = QInputDialog.getText(
            self, "دلیل", "دلیل (اختیاری):")
        self.ctx.db.add_blocked_seller(name, (reason or "").strip() if accepted else "")
        self._fill_blocklist()
        self.ctx.toast("ذخیره شد", f"«{name}» به فهرست سیاه افزوده شد.")

    def _remove_blocked_seller(self) -> None:
        row = self.blocklist_table.currentRow()
        if row < 0:
            self.ctx.toast("فهرست سیاه", "ابتدا یک ردیف را انتخاب کنید.")
            return
        item = self.blocklist_table.item(row, 0)
        seller = item.text() if item is not None else ""
        if not seller:
            return
        self.ctx.db.remove_blocked_seller(seller)
        self._fill_blocklist()
        self.ctx.toast("حذف شد", f"«{seller}» از فهرست سیاه حذف شد.")

    # ------------------------------------------------------------------ #
    def _build_notifications(self) -> None:
        layout = self._section("اعلان‌ها", "کانال‌های اطلاع‌رسانی تخفیف‌ها")

        self.windows_check = QCheckBox("اعلان ویندوز (حتی در حالت پس‌زمینه)")
        self.windows_check.setChecked(bool(self.ctx.settings.get("windows_notifications", True)))
        self.windows_check.toggled.connect(self._toggle_windows)
        layout.addLayout(self._checkbox_row(self.windows_check))

        self.telegram_enable = QCheckBox("ارسال به تلگرام")
        self.telegram_enable.setChecked(bool(self.ctx.settings.get("telegram_enabled", False)))
        self.telegram_enable.toggled.connect(self._toggle_telegram)
        self.telegram_status = QLabel("پیکربندی نشده")
        self.telegram_status.setObjectName("MutedSmall")
        tg_row = QHBoxLayout()
        tg_row.setSpacing(12)
        self.telegram_enable.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        tg_row.addWidget(self.telegram_enable)
        tg_row.addWidget(self.telegram_status)
        tg_row.addStretch(1)
        layout.addLayout(tg_row)

        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.Password)
        self.token_edit.setPlaceholderText("۱۲۳۴۵۶۷۸۹:AA…")
        self.token_edit.setText(self.ctx.settings.telegram_token)
        layout.addLayout(self._form_row("توکن ربات", self.token_edit, field_width=300))

        self.chat_edit = QLineEdit()
        self.chat_edit.setPlaceholderText("۱۰۰۱۲۳۴۵۶۷۸۹ یا @channel")
        self.chat_edit.setText(self.ctx.settings.telegram_chat_id)
        layout.addLayout(self._form_row("شناسه گفتگو", self.chat_edit, field_width=300))

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        save = QPushButton("ذخیره توکن")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self._save_telegram)
        test = QPushButton("تست اتصال تلگرام")
        test.clicked.connect(self._test_telegram)
        clear = QPushButton("حذف توکن")
        clear.setObjectName("DangerButton")
        clear.clicked.connect(self._clear_telegram)
        btn_row.addWidget(save)
        btn_row.addWidget(test)
        btn_row.addWidget(clear)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        hint = QLabel("توکن با DPAPI ویندوز رمزنگاری می‌شود و هرگز در لاگ ثبت نمی‌شود.")
        hint.setObjectName("MutedSmall")
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignRight)
        layout.addWidget(hint)

        self.notify_confirmed_only = QCheckBox("فقط تخفیف‌های تأییدشده را اعلان کن")
        self.notify_confirmed_only.setChecked(
            bool(self.ctx.settings.get("notify_confirmed_only", False)))
        self.notify_confirmed_only.toggled.connect(
            lambda v: self.ctx.settings.set("notify_confirmed_only", v))
        layout.addLayout(self._checkbox_row(self.notify_confirmed_only))

        self._update_telegram_status()

    def _toggle_windows(self, checked: bool) -> None:
        self.ctx.settings.set("windows_notifications", checked)
        self.ctx.notifier.set_enabled("windows", checked)

    def _toggle_telegram(self, checked: bool) -> None:
        self.ctx.settings.set("telegram_enabled", checked)
        self.ctx.notifier.set_enabled("telegram", checked)
        self._update_telegram_status()

    def _save_telegram(self) -> None:
        self.ctx.settings.telegram_token = self.token_edit.text().strip()
        self.ctx.settings.telegram_chat_id = self.chat_edit.text().strip()
        self._update_telegram_status()
        self.ctx.toast("ذخیره شد", "تنظیمات تلگرام ذخیره شد.")

    def _clear_telegram(self) -> None:
        self.ctx.settings.clear_telegram_token()
        self.token_edit.clear()
        self.ctx.settings.set("telegram_enabled", False)
        self.telegram_enable.setChecked(False)
        self.ctx.notifier.set_enabled("telegram", False)
        self._update_telegram_status()
        self.ctx.toast("حذف شد", "توکن تلگرام حذف شد.")

    def _test_telegram(self) -> None:
        self._save_telegram()
        tg = self.ctx.notifier.channels.get("telegram")
        if tg is None:
            self.ctx.toast("خطا", "کانال تلگرام در دسترس نیست.")
            return
        tg.token = self.ctx.settings.telegram_token
        tg.chat_id = self.ctx.settings.telegram_chat_id
        ok, message = tg.test_connection()
        self.ctx.toast("اتصال تلگرام" if ok else "خطای تلگرام", message)
        self._update_telegram_status()

    def _update_telegram_status(self) -> None:
        token = self.ctx.settings.telegram_token
        if not token:
            self.telegram_status.setText("توکن تنظیم نشده")
            self.telegram_status.setStyleSheet(f"color: {theme.MUTED};")
        elif not self.ctx.settings.get("telegram_enabled", False):
            self.telegram_status.setText("توکن ذخیره شده — ارسال غیرفعال")
            self.telegram_status.setStyleSheet(f"color: {theme.WARNING};")
        else:
            self.telegram_status.setText("فعال")
            self.telegram_status.setStyleSheet(f"color: {theme.SUCCESS}; font-weight: 700;")

    # ------------------------------------------------------------------ #
    def _build_ai(self) -> None:
        """Self-healing AI assistant: Base URL, masked key, model + connection test."""
        from app.ai.settings import AISettings

        layout = self._section(
            "دستیار هوشمند و رفع خطا",
            "اتصال به یک سرویس سازگار با OpenAI برای چت عیب‌یابی و تعمیر خودکار. "
            "کلید API با DPAPI ویندوز ذخیره می‌شود و در لاگ‌ها نوشته نمی‌شود.")

        self.ai = AISettings(self.ctx.db, getattr(self.ctx.settings, "secrets", None))

        self.ai_base = QLineEdit()
        self.ai_base.setPlaceholderText("https://api.openai.com/v1")
        self.ai_base.setText(self.ai.base_url)
        layout.addLayout(self._form_row("Base URL", self.ai_base, field_width=320))

        self.ai_key = QLineEdit()
        self.ai_key.setEchoMode(QLineEdit.Password)
        self.ai_key.setPlaceholderText(
            "کلید ذخیره شده است — برای تغییر، کلید جدید را وارد کنید"
            if self.ai.api_key else "کلید API")
        layout.addLayout(self._form_row("API Key", self.ai_key, field_width=320))

        self.ai_model = QLineEdit()
        self.ai_model.setPlaceholderText("gpt-4o-mini")
        self.ai_model.setText(self.ai.model)
        layout.addLayout(self._form_row("Model Name", self.ai_model, field_width=240))

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        save = QPushButton("ذخیره تنظیمات هوش مصنوعی")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self._save_ai)
        self.ai_test_btn = QPushButton("  تست اتصال هوش مصنوعی")
        self.ai_test_btn.setIcon(icons.icon("plug", theme.ACCENT, 15))
        self.ai_test_btn.clicked.connect(self._test_ai)
        clear = QPushButton("حذف کلید")
        clear.setObjectName("DangerButton")
        clear.clicked.connect(self._clear_ai_key)
        buttons.addWidget(save)
        buttons.addWidget(self.ai_test_btn)
        buttons.addWidget(clear)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.ai_status = QLabel("")
        self.ai_status.setObjectName("MutedSmall")
        self.ai_status.setWordWrap(True)
        layout.addWidget(self.ai_status)
        self._update_ai_status()

    def _update_ai_status(self) -> None:
        if not hasattr(self, "ai_status"):
            return
        if self.ai.is_configured:
            self.ai_status.setText(
                f"پیکربندی‌شده — مدل {self.ai.model} · کلید {self.ai.masked_key()}")
            self.ai_status.setStyleSheet(f"color: {theme.SUCCESS};")
        elif self.ai.api_key:
            self.ai_status.setText("کلید ذخیره شده اما Base URL یا نام مدل کامل نیست.")
            self.ai_status.setStyleSheet(f"color: {theme.WARNING};")
        else:
            self.ai_status.setText("کلید API تنظیم نشده — دستیار غیرفعال است.")
            self.ai_status.setStyleSheet(f"color: {theme.DANGER};")

    def _save_ai(self) -> dict:
        self.ai.base_url = self.ai_base.text().strip()
        self.ai.model = self.ai_model.text().strip()
        new_key = self.ai_key.text().strip()
        if new_key:
            self.ai.api_key = new_key
            self.ai_key.clear()
            self.ai_key.setPlaceholderText(
                "کلید ذخیره شده است — برای تغییر، کلید جدید را وارد کنید")
        self.ai_base.setText(self.ai.base_url)
        self.ai_model.setText(self.ai.model)
        self._update_ai_status()
        return self.ai.summary()

    def _test_ai(self) -> None:
        self._save_ai()
        if not self.ai.is_configured:
            self.ctx.toast("هوش مصنوعی", "ابتدا Base URL، کلید API و نام مدل را کامل کنید.")
            return
        self.ai_test_btn.setEnabled(False)
        self.ai_status.setText("در حال تست اتصال…")
        self.ai_status.setStyleSheet(f"color: {theme.ACCENT};")
        self._ai_worker = _AITestWorker(
            self.ai.base_url, self.ai.api_key, self.ai.model, self)
        self._ai_worker.done.connect(self._ai_test_done)
        self._ai_worker.start()

    def _ai_test_done(self, ok: bool, message: str) -> None:
        self.ai_test_btn.setEnabled(True)
        self.ai_status.setText(message)
        self.ai_status.setStyleSheet(
            f"color: {theme.SUCCESS if ok else theme.DANGER};")
        self.ctx.toast("اتصال هوش مصنوعی" if ok else "خطای هوش مصنوعی", message)

    def _clear_ai_key(self) -> None:
        self.ai.clear_api_key()
        self.ai_key.clear()
        self.ai_key.setPlaceholderText("کلید API")
        self._update_ai_status()
        self.ctx.toast("حذف شد", "کلید API هوش مصنوعی حذف شد.")

    # ------------------------------------------------------------------ #
    def _build_startup(self) -> None:
        layout = self._section("راه‌اندازی و پس‌زمینه", "رفتار برنامه هنگام بسته شدن پنجره")

        from app.platform import is_autostart_enabled, set_autostart

        self.autostart_check = QCheckBox("اجرای خودکار با ویندوز")
        self.autostart_check.setChecked(is_autostart_enabled())
        self.autostart_check.toggled.connect(
            lambda v: set_autostart(v) or self.ctx.toast(
                "راهنمایی", "اجرای خودکار فقط در نسخه نصب‌شده ویندوز فعال می‌شود."))
        layout.addWidget(self.autostart_check)

        self.tray_check = QCheckBox("با بستن پنجره، در نوار سیستم باقی بماند")
        self.tray_check.setChecked(bool(self.ctx.settings.get("close_to_tray", True)))
        self.tray_check.toggled.connect(
            lambda v: self.ctx.settings.set("close_to_tray", v))
        layout.addWidget(self.tray_check)

    # ------------------------------------------------------------------ #
    def _build_data(self) -> None:
        layout = self._section("داده و پشتیبان‌گیری", "پایگاه داده محلی و بازیابی")

        row = QHBoxLayout()
        row.setSpacing(10)
        backup = QPushButton("  پشتیبان‌گیری")
        backup.setIcon(icons.icon("download", theme.ACCENT, 15))
        backup.clicked.connect(self._backup)
        restore = QPushButton("  بازیابی پشتیبان")
        restore.setIcon(icons.icon("upload", theme.ACCENT, 15))
        restore.clicked.connect(self._restore)
        folder = QPushButton("  پوشه داده‌ها")
        folder.setIcon(icons.icon("database", theme.ACCENT, 15))
        folder.clicked.connect(self._open_data_dir)
        row.addWidget(backup)
        row.addWidget(restore)
        row.addWidget(folder)
        row.addStretch(1)
        layout.addLayout(row)

        info = QLabel(f"محل داده‌ها: {self.ctx.db.path}")
        info.setObjectName("MutedSmall")
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(info)

        reset = QPushButton("بازنشانی تنظیمات به پیش‌فرض")
        reset.setObjectName("DangerButton")
        reset.clicked.connect(self._reset_settings)
        layout.addWidget(reset, 0, Qt.AlignLeft)

    # ------------------------------------------------------------------ #
    def _backup(self) -> None:
        default = str(Path.home() / "Desktop" / "takhfifan-backup.db")
        path, _ = QFileDialog.getSaveFileName(self, "ذخیره پشتیبان", default, "SQLite (*.db)")
        if not path:
            return
        try:
            self.ctx.db.backup_to(path)
            self.ctx.toast("پشتیبان‌گیری انجام شد", f"فایل ذخیره شد:\n{path}")
        except Exception as exc:
            self.ctx.toast("خطا", f"پشتیبان‌گیری ناموفق: {exc}")

    def _restore(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "بازیابی پشتیبان", "", "SQLite (*.db)")
        if not path:
            return
        if not self.ctx.confirm("بازیابی پشتیبان",
                                "داده‌های فعلی با فایل پشتیبان جایگزین می‌شوند. ادامه می‌دهید؟"):
            return
        try:
            self.ctx.db.restore_from(path)
            self.ctx.refresh_all()
            self.ctx.toast("بازیابی انجام شد", "داده‌ها با موفقیت بازیابی شدند.")
        except Exception as exc:
            self.ctx.toast("خطا", f"بازیابی ناموفق: {exc}")

    def _open_data_dir(self) -> None:
        from app.platform import open_external

        open_external(str(self.ctx.db.path.parent))

    def _reset_settings(self) -> None:
        if not self.ctx.confirm("بازنشانی تنظیمات", "همه تنظیمات به پیش‌فرض برمی‌گردند. ادامه می‌دهید؟"):
            return
        self.ctx.settings.reset_to_defaults()
        self.ctx.toast("انجام شد", "تنظیمات بازنشانی شد.")
        self.ctx.refresh_all()

    @staticmethod
    def _field(label: str, widget: QWidget) -> QWidget:
        wrap = QWidget()
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(5)
        lbl = QLabel(label)
        lbl.setObjectName("MutedSmall")
        v.addWidget(lbl)
        v.addWidget(widget)
        return wrap


# --------------------------------------------------------------------------- #
class _AITestWorker(QThread):
    done = Signal(bool, str)

    def __init__(self, base_url: str, api_key: str, model: str, parent=None):
        super().__init__(parent)
        self.base_url = base_url
        self.api_key = api_key
        self.model = model

    def run(self) -> None:  # noqa: D401
        from app.ai.client import AIClient

        ok, message = AIClient(self.base_url, self.api_key, self.model).test_connection()
        self.done.emit(ok, message)


# --------------------------------------------------------------------------- #
class NotificationsPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 26)
        outer.setSpacing(12)

        head = QLabel("تاریخچه اعلان‌ها")
        head.setObjectName("H1")
        outer.addWidget(head)
        sub = QLabel("اعلان‌های ارسال‌شده به تلگرام و ویندوز")
        sub.setObjectName("Muted")
        outer.addWidget(sub)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["زمان", "کانال", "عنوان", "وضعیت"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignRight | Qt.AlignVCenter)
        outer.addWidget(self.table, 1)

    def refresh(self) -> None:
        rows = self.ctx.db.list_notifications(200)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            channel = {"telegram": "تلگرام", "windows": "ویندوز"}.get(
                row.get("channel"), row.get("channel") or "—")
            status = "✅ موفق" if row.get("success") else f"❌ {row.get('error') or 'ناموفق'}"
            values = (
                format_relative_fa(row.get("sent_at")),
                channel,
                (row.get("title") or "—")[:90],
                status,
            )
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(i, col, item)
            self.table.setRowHeight(i, 42)


# --------------------------------------------------------------------------- #
class LogsPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 26)
        outer.setSpacing(12)

        head = QLabel("لاگ‌ها")
        head.setObjectName("H1")
        outer.addWidget(head)
        sub = QLabel("رویدادهای عملیاتی و خطاها — بدون اطلاعات محرمانه")
        sub.setObjectName("Muted")
        outer.addWidget(sub)

        tools = QHBoxLayout()
        self.level_filter = QComboBox()
        self.level_filter.addItems(["همه", "info", "warning", "error"])
        self.level_filter.currentIndexChanged.connect(lambda _i: self.refresh())
        tools.addWidget(self.level_filter)
        refresh_btn = QPushButton("  به‌روزرسانی")
        refresh_btn.setIcon(icons.icon("refresh", theme.ACCENT, 15))
        refresh_btn.clicked.connect(self.refresh)
        tools.addWidget(refresh_btn)
        open_btn = QPushButton("  پوشه لاگ‌ها")
        open_btn.setIcon(icons.icon("database", theme.ACCENT, 15))
        open_btn.clicked.connect(self._open_dir)
        tools.addWidget(open_btn)
        clear_btn = QPushButton("پاک کردن لاگ‌ها")
        clear_btn.setObjectName("DangerButton")
        clear_btn.clicked.connect(self._clear)
        tools.addWidget(clear_btn)
        tools.addStretch(1)
        outer.addLayout(tools)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["زمان", "سطح", "پیام"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignRight | Qt.AlignVCenter)
        outer.addWidget(self.table, 1)

    def refresh(self) -> None:
        level = self.level_filter.currentText()
        rows = self.ctx.db.list_logs(400, level=None if level == "همه" else level)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            lvl = row.get("level") or "info"
            color = {"error": theme.DANGER, "warning": theme.WARNING}.get(lvl, theme.MUTED)
            values = (format_date_fa(row.get("ts")), lvl, row.get("message") or "")
            for col, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if col == 1:
                    item.setForeground(QColor(color))
            self.table.setItem(i, col, item)
            self.table.setRowHeight(i, 38)

    def _open_dir(self) -> None:
        from app.platform import log_dir, open_external

        open_external(str(log_dir()))

    def _clear(self) -> None:
        if not self.ctx.confirm("پاک کردن لاگ‌ها", "همه لاگ‌ها حذف می‌شوند. ادامه می‌دهید؟"):
            return
        self.ctx.db.clear_logs()
        self.refresh()
        self.ctx.toast("انجام شد", "لاگ‌ها پاک شدند.")


# --------------------------------------------------------------------------- #
class _SelfTestWorker(QThread):
    progress = Signal(str)
    finished_with = Signal(dict)

    def __init__(self, adapters: dict[str, Any], parent=None):
        super().__init__(parent)
        self.adapters = adapters

    def run(self) -> None:  # noqa: D401
        results: dict[str, Any] = {}
        for name, adapter in self.adapters.items():
            self.progress.emit(name)
            try:
                status = adapter.health_check()
                results[name] = status.to_dict()
            except Exception as exc:  # pragma: no cover
                results[name] = {"ok": False, "latency_ms": 0,
                                 "message": "خطای ناشناخته", "detail": str(exc), "items": 0}
        self.finished_with.emit(results)


class SelfTestPage(QWidget):
    """One-click verification of every source on the user's own connection."""

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.worker: _SelfTestWorker | None = None
        self.rows: dict[str, dict[str, QLabel]] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 26)
        outer.setSpacing(14)

        head = QLabel("تست اتصال منابع")
        head.setObjectName("H1")
        outer.addWidget(head)
        sub = QLabel("وضعیت هر منبع را روی همین اتصال بررسی می‌کند. "
                     "اگر منبعی در دسترس نباشد، برنامه آن را دور نمی‌زند و فقط گزارش می‌دهد.")
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        outer.addWidget(sub)

        self.run_btn = QPushButton("  تست همه منابع")
        self.run_btn.setObjectName("PrimaryButton")
        self.run_btn.setIcon(icons.icon("plug", "#FFFFFF", 16))
        self.run_btn.clicked.connect(self._run_all)
        outer.addWidget(self.run_btn, 0, Qt.AlignLeft)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        outer.addWidget(self.progress)

        for key, label in (
            ("digikala", "دیجیکالا — شگفت‌انگیزها و دسته‌ها"),
            ("technolife", "تکنولایف — لوازم خانگی"),
            ("torob", "ترب — تأیید قیمت بازار"),
            ("emalls", "ایمالز — تأیید ثانویه"),
        ):
            card = QFrame()
            card.setObjectName("Card")
            v = QVBoxLayout(card)
            v.setContentsMargins(18, 13, 18, 13)
            v.setSpacing(4)
            title_row = QHBoxLayout()
            name = QLabel(label)
            name.setObjectName("H3")
            state = QLabel("بررسی نشده")
            state.setStyleSheet(f"color: {theme.MUTED}; font-weight: 800;")
            title_row.addWidget(name)
            title_row.addStretch(1)
            title_row.addWidget(state)
            v.addLayout(title_row)
            detail = QLabel("—")
            detail.setObjectName("MutedSmall")
            detail.setWordWrap(True)
            v.addWidget(detail)
            outer.addWidget(card)
            self.rows[key] = {"state": state, "detail": detail}

        outer.addStretch(1)

    def _run_all(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        adapters = {
            "digikala": self.ctx.pipeline.adapters.get("digikala"),
            "technolife": self.ctx.pipeline.adapters.get("technolife"),
            "torob": self.ctx.pipeline.adapters.get("torob"),
            "emalls": self.ctx.pipeline.adapters.get("emalls"),
        }
        adapters = {k: v for k, v in adapters.items() if v is not None}
        self.run_btn.setEnabled(False)
        self.progress.setVisible(True)
        for key in self.rows:
            self.rows[key]["state"].setText("در حال بررسی…")
            self.rows[key]["state"].setStyleSheet(f"color: {theme.ACCENT}; font-weight: 800;")
            self.rows[key]["detail"].setText("—")

        self.worker = _SelfTestWorker(adapters, self)
        self.worker.finished_with.connect(self._done)
        self.worker.start()

    def _done(self, results: dict[str, Any]) -> None:
        self.run_btn.setEnabled(True)
        self.progress.setVisible(False)
        for key, widgets in self.rows.items():
            status = results.get(key)
            if not status:
                continue
            if status["ok"]:
                widgets["state"].setText("متصل")
                widgets["state"].setStyleSheet(f"color: {theme.SUCCESS}; font-weight: 800;")
                widgets["detail"].setText(
                    f"{status['message']} · {format_int(status['latency_ms'])} میلی‌ثانیه")
            else:
                widgets["state"].setText("در دسترس نیست")
                widgets["state"].setStyleSheet(f"color: {theme.DANGER}; font-weight: 800;")
                detail = status.get("detail") or ""
                widgets["detail"].setText(f"{status['message']} — {detail[:160]}")
        self.ctx.db.add_log("info", "تست اتصال منابع اجرا شد", "selftest")
