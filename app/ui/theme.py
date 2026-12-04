"""Design system: palette, typography, and the application stylesheet.

The interface is RTL Persian throughout. Vazirmatn is bundled with the app so
rendering is identical on every Windows machine regardless of installed fonts.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

APP_TITLE = "تخفیفیان"
ORG_NAME = "Takhfifan"

FONT_DIR = Path(getattr(__import__("sys", fromlist=["_MEIPASS"]), "_MEIPASS", ".")) \
    / "assets" / "fonts"
if not FONT_DIR.exists():
    FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"

# --------------------------------------------------------------------------- #
# Palette
# --------------------------------------------------------------------------- #
BG = "#F4F6FB"
SURFACE = "#FFFFFF"
BORDER = "#E5E9F2"
BORDER_STRONG = "#D3DAE6"
TEXT = "#0F172A"
TEXT_SOFT = "#334155"
MUTED = "#64748B"
PRIMARY = "#1E3A8A"
PRIMARY_LIGHT = "#EEF2FF"
ACCENT = "#2563EB"
SUCCESS = "#059669"
SUCCESS_BG = "#D1FAE5"
SUCCESS_TEXT = "#065F46"
WARNING = "#D97706"
WARNING_BG = "#FEF3C7"
WARNING_TEXT = "#92400E"
DANGER = "#DC2626"
DANGER_BG = "#FEE2E2"
DANGER_TEXT = "#991B1B"
SIDEBAR = "#0B1220"
SIDEBAR_TEXT = "#94A3B8"
SIDEBAR_ACTIVE = "#1E293B"
SIDEBAR_ACCENT = "#60A5FA"

COLORS = {
    "bg": BG, "surface": SURFACE, "border": BORDER, "text": TEXT,
    "muted": MUTED, "primary": PRIMARY, "success": SUCCESS, "warning": WARNING,
    "danger": DANGER,
}

STYLESHEET = f"""
* {{
    font-family: 'Vazirmatn';
    outline: none;
}}
QWidget {{
    background: {BG};
    color: {TEXT};
    font-size: 14px;
}}
QMainWindow, #Root {{ background: {BG}; }}

/* ---------- sidebar ---------- */
#Sidebar {{
    background: {SIDEBAR};
    border: none;
}}
#SidebarBrand {{
    color: #FFFFFF;
    font-size: 19px;
    font-weight: 800;
    padding: 6px 10px;
}}
#SidebarSub {{
    color: {SIDEBAR_TEXT};
    font-size: 11px;
    padding: 0 10px;
}}
QLabel {{ background: transparent; }}
#NavButton {{
    background: transparent;
    color: {SIDEBAR_TEXT};
    text-align: right;
    padding: 11px 16px;
    border-radius: 10px;
    font-size: 14px;
    font-weight: 600;
}}
#NavButton:hover {{
    background: {SIDEBAR_ACTIVE};
    color: #E2E8F0;
}}
#NavButton[active="true"] {{
    background: {SIDEBAR_ACTIVE};
    color: #FFFFFF;
    border-right: 3px solid {SIDEBAR_ACCENT};
}}
#NavButton[badge="true"] {{
    color: #FBBF24;
}}

/* ---------- cards ---------- */
#Card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
#CardHover {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
#CardHover:hover {{
    border: 1px solid {BORDER_STRONG};
    background: #FCFDFF;
}}
#H1 {{ font-size: 25px; font-weight: 800; color: {TEXT}; }}
#H2 {{ font-size: 17px; font-weight: 700; color: {TEXT}; }}
#H3 {{ font-size: 15px; font-weight: 700; color: {TEXT}; }}
#Muted {{ color: {MUTED}; font-size: 13px; }}
#MutedSmall {{ color: {MUTED}; font-size: 11px; }}
#StatValue {{ font-size: 30px; font-weight: 800; }}
#Price {{ font-size: 19px; font-weight: 800; color: {TEXT}; }}
#PriceMuted {{ font-size: 14px; font-weight: 600; color: {MUTED}; }}
#Discount {{ font-size: 25px; font-weight: 800; color: {SUCCESS}; }}
#Link {{ color: {ACCENT}; font-weight: 700; }}
#Error {{ color: {DANGER}; }}
#Mono {{ font-family: 'Consolas', 'Vazirmatn'; font-size: 12px; }}

/* ---------- badges ---------- */
#BadgeConfirmed {{
    background: {SUCCESS_BG};
    color: {SUCCESS_TEXT};
    border-radius: 9px;
    padding: 5px 13px;
    font-size: 12px;
    font-weight: 800;
}}
#BadgePotential {{
    background: {WARNING_BG};
    color: {WARNING_TEXT};
    border-radius: 9px;
    padding: 5px 13px;
    font-size: 12px;
    font-weight: 800;
}}
#BadgeNeutral {{
    background: #F1F5F9;
    color: {TEXT_SOFT};
    border-radius: 9px;
    padding: 5px 13px;
    font-size: 12px;
    font-weight: 700;
}}
#BadgeSource {{
    background: {PRIMARY_LIGHT};
    color: {PRIMARY};
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 700;
}}

/* ---------- buttons ---------- */
QPushButton {{
    background: {SURFACE};
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    padding: 9px 20px;
    font-size: 13px;
    font-weight: 700;
    color: {TEXT_SOFT};
}}
QPushButton:hover {{
    background: #F8FAFC;
    border-color: #B6C2D6;
}}
QPushButton:pressed {{ background: #EEF2F7; }}
QPushButton:disabled {{ color: #A8B2C1; background: #F8FAFC; }}

#PrimaryButton {{
    background: {PRIMARY};
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 10px 24px;
    font-size: 13px;
    font-weight: 800;
}}
#PrimaryButton:hover {{ background: #1B3478; }}
#PrimaryButton:pressed {{ background: #162B62; }}
#PrimaryButton:disabled {{ background: #93A3C4; }}

#SuccessButton {{
    background: {SUCCESS};
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 10px 24px;
    font-size: 13px;
    font-weight: 800;
}}
#SuccessButton:hover {{ background: #047857; }}

#DangerButton {{
    background: {DANGER_BG};
    color: {DANGER_TEXT};
    border: none;
    border-radius: 10px;
    padding: 9px 20px;
    font-size: 13px;
    font-weight: 700;
}}
#DangerButton:hover {{ background: #FECACA; }}

#GhostButton {{
    background: transparent;
    color: {ACCENT};
    border: none;
    padding: 6px 10px;
    font-size: 13px;
    font-weight: 700;
}}
#GhostButton:hover {{ background: {PRIMARY_LIGHT}; border-radius: 8px; }}

/* ---------- inputs ---------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit {{
    background: {SURFACE};
    border: 1px solid #B9C4D6;
    border-radius: 10px;
    padding: 9px 14px;
    color: {TEXT};
    font-size: 13px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 2px solid {ACCENT};
    padding: 8px 13px;
}}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    selection-background-color: {PRIMARY_LIGHT};
    selection-color: {TEXT};
    padding: 6px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}

#SearchField {{
    background: {SURFACE};
    border: 1px solid #B9C4D6;
    border-radius: 11px;
    padding: 10px 16px;
    font-size: 13px;
}}

/* ---------- tables ---------- */
QTableWidget, QTableView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
    gridline-color: #EEF1F7;
    selection-background-color: {PRIMARY_LIGHT};
    selection-color: {TEXT};
    alternate-background-color: #FAFBFD;
}}
QTableWidget::item, QTableView::item {{
    padding: 10px 12px;
    border: none;
}}
QHeaderView::section {{
    background: #F7F9FC;
    color: {TEXT_SOFT};
    font-size: 12px;
    font-weight: 800;
    padding: 11px 12px;
    border: none;
    border-bottom: 1px solid {BORDER};
}}
QTableCornerButton::section {{ background: #F7F9FC; border: none; }}

/* ---------- scrollbars ---------- */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #CBD5E1;
    border-radius: 5px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: #94A3B8; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #CBD5E1;
    border-radius: 5px;
    min-width: 30px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

/* ---------- progress ---------- */
QProgressBar {{
    background: #EAEFF7;
    border: none;
    border-radius: 6px;
    height: 8px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 6px; }}

/* ---------- tooltips ---------- */
QToolTip {{
    background: {TEXT};
    color: #FFFFFF;
    border: none;
    padding: 6px 10px;
    border-radius: 6px;
    font-size: 12px;
}}

/* ---------- checkboxes ---------- */
QCheckBox {{ spacing: 9px; font-size: 13px; color: {TEXT_SOFT}; }}
QCheckBox::indicator {{
    width: 19px;
    height: 19px;
    border-radius: 6px;
    border: 1.5px solid {BORDER_STRONG};
    background: {SURFACE};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    image: none;
}}

/* ---------- group box ---------- */
QGroupBox {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
    margin-top: 14px;
    padding: 18px 16px 14px 16px;
    font-size: 14px;
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top right;
    padding: 2px 10px;
    color: {TEXT_SOFT};
    background: {SURFACE};
    border-radius: 6px;
}}

/* ---------- tab bar ---------- */
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    padding: 9px 18px;
    margin-right: 4px;
    border-radius: 9px;
    font-weight: 700;
}}
QTabBar::tab:selected {{
    background: {PRIMARY_LIGHT};
    color: {PRIMARY};
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
"""


def load_fonts() -> dict[str, bool]:
    """Register the bundled Vazirmatn weights with Qt. Returns what loaded."""
    loaded: dict[str, bool] = {}
    weights = {
        "Vazirmatn-Light.ttf": "Vazirmatn Light",
        "Vazirmatn-Regular.ttf": "Vazirmatn",
        "Vazirmatn-Medium.ttf": "Vazirmatn Medium",
        "Vazirmatn-SemiBold.ttf": "Vazirmatn SemiBold",
        "Vazirmatn-Bold.ttf": "Vazirmatn Bold",
    }
    for filename, label in weights.items():
        path = FONT_DIR / filename
        if not path.exists():
            loaded[label] = False
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        loaded[label] = font_id >= 0
    return loaded


def apply_theme(app: QApplication) -> None:
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName(ORG_NAME)
    app.setLayoutDirection(Qt.RightToLeft)
    load_fonts()
    font = QFont("Vazirmatn", 10)
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)


def tint(color: str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c
