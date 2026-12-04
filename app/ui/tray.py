"""System tray controller: background operation, status, and quick actions."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from app.ui import icons, theme


class TrayController(QObject):
    show_requested = Signal()
    scan_requested = Signal()
    pause_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.icon = QSystemTrayIcon(icons.app_icon(32), parent)
        self.icon.setToolTip("تخفیفیان — در حال پایش")
        self._build_menu()
        self.icon.activated.connect(self._activated)
        self._paused = False

    # ------------------------------------------------------------------ #
    def _build_menu(self) -> None:
        menu = QMenu()

        self.title_action = QAction("تخفیفیان", self)
        self.title_action.setEnabled(False)
        menu.addAction(self.title_action)
        menu.addSeparator()

        open_action = QAction("باز کردن برنامه", self)
        open_action.triggered.connect(self.show_requested.emit)
        menu.addAction(open_action)

        scan_action = QAction("اسکن دستی", self)
        scan_action.triggered.connect(self.scan_requested.emit)
        menu.addAction(scan_action)

        self.pause_action = QAction("توقف پایش", self)
        self.pause_action.triggered.connect(self._toggle_pause)
        menu.addAction(self.pause_action)
        menu.addSeparator()

        quit_action = QAction("خروج", self)
        quit_action.triggered.connect(self.quit_requested.emit)
        menu.addAction(quit_action)

        self.menu = menu
        self.icon.setContextMenu(menu)

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_requested.emit()

    def _toggle_pause(self) -> None:
        self._paused = not self._paused
        self.pause_action.setText("ادامه پایش" if self._paused else "توقف پایش")
        self.pause_toggled.emit(self._paused)

    # ------------------------------------------------------------------ #
    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()

    def set_state(self, running: bool, paused: bool) -> None:
        if paused:
            self.icon.setToolTip("تخفیفیان — پایش متوقف")
        elif running:
            self.icon.setToolTip("تخفیفیان — در حال پایش")
        else:
            self.icon.setToolTip("تخفیفیان — متوقف")

    def notify(self, title: str, message: str, icon_path: str | None = None) -> None:
        """Balloon notification fallback when WinRT toasts are unavailable."""
        try:
            self.icon.showMessage(title, message, QSystemTrayIcon.Information, 7000)
        except Exception:
            pass

    def set_badge_count(self, count: int) -> None:
        """Overlay the number of confirmed deals on the tray icon."""
        if count <= 0:
            self.icon.setIcon(icons.app_icon(32))
            return
        base = icons.app_icon(48).pixmap(48, 48)
        pixmap = QPixmap(base.size())
        pixmap.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pixmap)
        painter.drawPixmap(0, 0, base)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(QColor("#059669"))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawEllipse(28, 2, 20, 20)
        painter.setPen(QColor("#FFFFFF"))
        from PySide6.QtGui import QFont

        painter.setFont(QFont("Vazirmatn", 8, QFont.Bold))
        painter.drawText(28, 2, 20, 20, 0x84, str(count))  # 0x84 = AlignCenter
        painter.end()
        self.icon.setIcon(QIcon(pixmap))
