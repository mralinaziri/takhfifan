"""Main application window: RTL sidebar navigation, pages, and system tray."""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from app.ui import icons, theme
from app.ui.context import AppContext
from app.ui.page_assistant import AssistantPage
from app.ui.pages import DashboardPage, DealsPage, ProductDetailPage, ProductsPage
from app.ui.pages_settings import LogsPage, NotificationsPage, SelfTestPage, SettingsPage
from app.util.text import format_int

log = logging.getLogger("takhfifan.ui")

NAV_ITEMS = [
    ("dashboard", "داشبورد", "dashboard"),
    ("deals_confirmed", "تخفیف‌های تأییدشده", "tag"),
    ("deals_potential", "نیازمند بررسی", "alert"),
    ("products", "محصولات", "box"),
    ("notifications", "اعلان‌ها", "bell"),
    ("selftest", "تست اتصال", "plug"),
    ("logs", "لاگ‌ها", "list"),
    ("assistant", "دستیار هوشمند و رفع خطا", "shield"),
    ("settings", "تنظیمات", "gear"),
]


class MainWindow(QWidget):
    quit_requested = Signal()

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("تخفیفیان — ردیاب قیمت و تخفیف واقعی")
        self.setWindowIcon(icons.app_icon(64))
        self.setMinimumSize(1180, 720)
        self.resize(1320, 820)
        self.setObjectName("Root")
        self._quitting = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- sidebar -----------------------------------------------------
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(238)
        s_layout = QVBoxLayout(sidebar)
        s_layout.setContentsMargins(12, 22, 12, 18)
        s_layout.setSpacing(4)

        brand_row = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(icons.app_icon(30).pixmap(34, 34))
        brand_row.addWidget(logo)
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        brand = QLabel("تخفیفیان")
        brand.setObjectName("SidebarBrand")
        tagline = QLabel("ردیاب قیمت و تخفیف واقعی")
        tagline.setObjectName("SidebarSub")
        brand_col.addWidget(brand)
        brand_col.addWidget(tagline)
        brand_row.addLayout(brand_col, 1)
        s_layout.addLayout(brand_row)
        s_layout.addSpacing(18)

        self.nav_buttons: dict[str, QPushButton] = {}
        for key, label, icon_name in NAV_ITEMS:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavButton")
            btn.setIcon(icons.icon(icon_name, theme.SIDEBAR_TEXT, 17))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setProperty("active", "false")
            btn.clicked.connect(lambda _=False, k=key: self.navigate(k))
            s_layout.addWidget(btn)
            self.nav_buttons[key] = btn

        s_layout.addStretch(1)

        self.tray_status = QLabel("● در حال پایش")
        self.tray_status.setStyleSheet(
            f"color: {theme.SUCCESS}; font-size: 12px; font-weight: 700; padding: 6px 10px;")
        self.tray_status.setAlignment(Qt.AlignCenter)
        s_layout.addWidget(self.tray_status)

        root.addWidget(sidebar)

        # ---- content -----------------------------------------------------
        content = QFrame()
        content.setObjectName("ContentArea")
        # Keep the page background scoped to this frame: a bare
        # ``background: ...`` rule here would cascade into every child and
        # override primary-button backgrounds (white text on white).
        content.setStyleSheet("QFrame#ContentArea { background: #F4F6FB; border: none; }")
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(0)

        self.stack = QStackedWidget()
        c_layout.addWidget(self.stack)
        root.addWidget(content, 1)

        # ---- pages -------------------------------------------------------
        self.pages: dict[str, QWidget] = {}
        self._register("dashboard", DashboardPage(ctx))
        self._register("deals_confirmed", DealsPage(ctx, level="confirmed"))
        self._register("deals_potential", DealsPage(ctx, level="potential"))
        self._register("products", ProductsPage(ctx))
        self._register("notifications", NotificationsPage(ctx))
        self._register("selftest", SelfTestPage(ctx))
        self._register("logs", LogsPage(ctx))
        self._register("assistant", AssistantPage(ctx))
        self._register("settings", SettingsPage(ctx))

        self.detail_page = ProductDetailPage(ctx)
        self.detail_page.back_requested.connect(lambda: self.navigate("products"))
        self.stack.addWidget(self.detail_page)

        self.ctx.navigate = self.navigate
        self.ctx.open_product = self.open_product
        self.ctx.refresh_all = self.refresh_all
        self.navigate("dashboard")

        self._auto_refresh = QTimer(self)
        self._auto_refresh.setInterval(45_000)
        self._auto_refresh.timeout.connect(self.refresh_all)
        self._auto_refresh.start()

    # ------------------------------------------------------------------ #
    def _register(self, key: str, page: QWidget) -> None:
        self.pages[key] = page
        self.stack.addWidget(page)

    def navigate(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        for nav_key, btn in self.nav_buttons.items():
            btn.setProperty("active", "true" if nav_key == key else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if hasattr(page, "refresh"):
            try:
                page.refresh()
            except Exception:  # pragma: no cover
                log.exception("refresh failed for %s", key)

    def open_product(self, product_id: int) -> None:
        self.detail_page.load(product_id)
        self.stack.setCurrentWidget(self.detail_page)
        for btn in self.nav_buttons.values():
            btn.setProperty("active", "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def refresh_all(self) -> None:
        current = self.stack.currentWidget()
        for page in (current, self.pages.get("dashboard")):
            if page is not None and hasattr(page, "refresh"):
                try:
                    page.refresh()
                except Exception:  # pragma: no cover
                    log.exception("page refresh failed")

    # ------------------------------------------------------------------ #
    def set_monitoring_state(self, state: dict[str, Any]) -> None:
        if state.get("paused"):
            self.tray_status.setText("● پایش متوقف")
            self.tray_status.setStyleSheet(
                f"color: {theme.WARNING}; font-size: 12px; font-weight: 700; padding: 6px 10px;")
        elif state.get("running"):
            self.tray_status.setText("● در حال پایش")
            self.tray_status.setStyleSheet(
                f"color: {theme.SUCCESS}; font-size: 12px; font-weight: 700; padding: 6px 10px;")
        else:
            self.tray_status.setText("● متوقف")
            self.tray_status.setStyleSheet(
                f"color: {theme.DANGER}; font-size: 12px; font-weight: 700; padding: 6px 10px;")

    def prepare_quit(self) -> None:
        self._quitting = True

    # ------------------------------------------------------------------ #
    def closeEvent(self, event) -> None:  # noqa: N802
        close_to_tray = bool(self.ctx.settings.get("close_to_tray", True))
        if close_to_tray and not self._quitting:
            event.ignore()
            self.hide()
            self.ctx.toast("تخفیفیان", "برنامه در نوار سیستم فعال ماند.")
            return
        event.accept()
