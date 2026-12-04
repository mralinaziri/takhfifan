"""Reusable UI components: cards, badges, charts, empty states."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from PySide6.QtCharts import QChart, QChartView, QLineSeries, QValueAxis, QCategoryAxis
from PySide6.QtCore import QMargins, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui import icons, theme
from app.util.dates import format_jalali_day, parse_iso
from app.util.text import format_int, format_percent, format_toman, truncate

#: Sites the price breakdown always reports, in display order.
SOURCE_PRICE_LABELS: tuple[tuple[str, str], ...] = (
    ("digikala", "دیجی‌کالا"),
    ("technolife", "تکنولایف"),
    ("torob", "ترب"),
)

#: Persian display names for every source, used in badges and tables.
SOURCE_NAMES_FA: dict[str, str] = {
    "digikala": "دیجیکالا",
    "technolife": "تکنولایف",
    "torob": "ترب",
    "emalls": "ایمالز",
}


def badge(text: str, kind: str = "neutral") -> QLabel:
    label = QLabel(text)
    label.setObjectName(
        {"confirmed": "BadgeConfirmed", "potential": "BadgePotential",
         "source": "BadgeSource", "neutral": "BadgeNeutral"}.get(kind, "BadgeNeutral")
    )
    label.setAlignment(Qt.AlignCenter)
    label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return label


class StatCard(QFrame):
    def __init__(self, title: str, value: str, color: str = theme.PRIMARY,
                 icon_name: str = "chart", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumHeight(104)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        icon_label = QLabel()
        icon_label.setPixmap(icons.icon(icon_name, color, 22).pixmap(44, 44))
        icon_label.setFixedSize(46, 46)
        icon_label.setAlignment(Qt.AlignCenter)
        icon_label.setStyleSheet(
            f"background: {color}14; border-radius: 12px;"
        )

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        value_label = QLabel(value)
        value_label.setObjectName("StatValue")
        # NOTE: the app stylesheet sets `QWidget { font-size }`, which overrides
        # QFont — so the size must be declared in CSS, not via setFont().
        value_label.setStyleSheet(f"color: {color}; font-size: 26px; font-weight: 800;")
        title_label = QLabel(title)
        title_label.setObjectName("Muted")

        text_col.addWidget(value_label)
        text_col.addWidget(title_label)

        layout.addLayout(text_col, 1)
        layout.addWidget(icon_label, 0, Qt.AlignRight | Qt.AlignVCenter)


class SectionHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", action: QWidget | None = None,
                 parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 6)
        layout.setSpacing(10)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        t = QLabel(title)
        t.setObjectName("H2")
        titles.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("MutedSmall")
            titles.addWidget(s)

        layout.addLayout(titles, 1)
        if action is not None:
            layout.addWidget(action, 0, Qt.AlignLeft | Qt.AlignVCenter)


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, message: str,
                 action_text: str = "", on_action: Callable[[], None] | None = None,
                 parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 46, 24, 46)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignCenter)

        icon_label = QLabel()
        icon_label.setPixmap(icons.icon(icon_name, "#94A3B8", 34).pixmap(88, 88))
        icon_label.setAlignment(Qt.AlignCenter)
        icon_label.setStyleSheet("background: #F1F5F9; border-radius: 22px; padding: 20px;")

        t = QLabel(title)
        t.setObjectName("H2")
        t.setAlignment(Qt.AlignCenter)
        m = QLabel(message)
        m.setObjectName("Muted")
        m.setAlignment(Qt.AlignCenter)
        m.setWordWrap(True)

        layout.addWidget(icon_label, 0, Qt.AlignCenter)
        layout.addWidget(t)
        layout.addWidget(m)
        if action_text and on_action:
            btn = QPushButton(action_text)
            btn.setObjectName("PrimaryButton")
            btn.setMaximumWidth(240)
            btn.clicked.connect(on_action)
            layout.addSpacing(10)
            layout.addWidget(btn, 0, Qt.AlignCenter)


class DealCard(QFrame):
    clicked = Signal(int)

    def __init__(self, deal: dict[str, Any], source_prices: dict[str, int] | None = None,
                 parent=None):
        super().__init__(parent)
        self.deal = deal
        self.source_prices = dict(source_prices or {})
        self.deal_id = int(deal.get("id") or deal.get("deal_id") or 0)
        self.setObjectName("CardHover")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(132)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(9)

        # ---- row 1: title + badges ------------------------------------
        top = QHBoxLayout()
        top.setSpacing(10)
        title = QLabel(truncate(deal.get("title") or "—", 95))
        title.setObjectName("H3")
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 15px; font-weight: 700;")

        top.addWidget(title, 1)
        level = deal.get("level")
        if level == "confirmed":
            top.addWidget(badge("تأییدشده", "confirmed"))
        elif level == "potential":
            top.addWidget(badge("نیازمند بررسی", "potential"))
        source = deal.get("source") or ""
        if source:
            source_fa = SOURCE_NAMES_FA.get(source, source)
            top.addWidget(badge(source_fa, "source"))
        root.addLayout(top)

        # ---- row 2: prices --------------------------------------------
        mid = QHBoxLayout()
        mid.setSpacing(18)

        discount = deal.get("discount_pct")
        if discount is not None:
            disc_wrap = QVBoxLayout()
            disc_wrap.setSpacing(0)
            disc_value = QLabel(format_percent(float(discount)))
            disc_value.setObjectName("Discount")
            disc_caption = QLabel("تخفیف واقعی")
            disc_caption.setObjectName("MutedSmall")
            disc_wrap.addWidget(disc_value)
            disc_wrap.addWidget(disc_caption)
            mid.addLayout(disc_wrap)

        price_wrap = QVBoxLayout()
        price_wrap.setSpacing(1)
        now = QLabel(format_toman(deal.get("current_price")))
        now.setObjectName("Price")
        caption = QLabel("قیمت فعلی")
        caption.setObjectName("MutedSmall")
        price_wrap.addWidget(now)
        price_wrap.addWidget(caption)
        mid.addLayout(price_wrap)

        mid.addStretch(1)

        def price_line(text: str) -> QLabel:
            line = QLabel(text)
            line.setObjectName("PriceMuted")
            line.setAlignment(Qt.AlignLeft)
            return line

        meta = QVBoxLayout()
        meta.setSpacing(2)
        reference = deal.get("reference_price") or deal.get("lowest_price")
        if reference:
            ref_label = price_line(f"مرجع بازار (کمترین): {format_toman(reference)}")
            ref_label.setStyleSheet(
                f"font-size: 14px; font-weight: 800; color: {theme.TEXT};")
            meta.addWidget(ref_label)
        for key, label in SOURCE_PRICE_LABELS:
            meta.addWidget(price_line(
                f"قیمت در {label}: {format_toman(self.source_prices.get(key))}"))
        emalls_price = self.source_prices.get("emalls")
        if emalls_price:
            meta.addWidget(price_line(f"قیمت در ایمالز: {format_toman(emalls_price)}"))
        mid.addLayout(meta)

        root.addLayout(mid)

        # ---- row 3: reason + footer -----------------------------------
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        reason = QLabel(truncate(deal.get("reason_fa") or "—", 110))
        reason.setObjectName("Muted")
        reason.setWordWrap(True)
        bottom.addWidget(reason, 1)

        seller = deal.get("seller")
        if seller:
            seller_label = QLabel(f"فروشنده: {seller}")
            seller_label.setObjectName("MutedSmall")
            bottom.addWidget(seller_label)

        root.addLayout(bottom)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.deal_id)
        super().mouseReleaseEvent(event)


class PriceChart(QChartView):
    """Historical price line chart with Persian labels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHint(QPainter.Antialiasing)
        self.setMinimumHeight(220)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet("background: transparent; border: none;")
        chart = self.chart()
        chart.setBackgroundVisible(False)
        chart.setPlotAreaBackgroundVisible(False)
        chart.legend().hide()
        chart.setMargins(QMargins(4, 6, 4, 6))
        chart.setTitleBrush(QColor(theme.TEXT))

    def plot(self, snapshots: list[dict[str, Any]]) -> None:
        chart = self.chart()
        chart.removeAllSeries()
        for axis in list(chart.axes()):
            chart.removeAxis(axis)

        points = []
        for snap in snapshots or []:
            dt = parse_iso(snap.get("captured_at") or snap.get("day"))
            price = snap.get("price")
            if dt is None or price is None:
                continue
            points.append((dt, float(price)))
        if not points:
            return

        series = QLineSeries()
        series.setPen(QPen(QColor(theme.ACCENT), 2.4))
        # Index-based X keeps the category axis mapping exact.
        for index, (_dt, price) in enumerate(points):
            series.append(QPointF(index, price))
        chart.addSeries(series)

        # ---- X: Persian day labels -------------------------------------
        axis_x = QCategoryAxis()
        axis_x.setLabelsColor(QColor(theme.MUTED))
        axis_x.setGridLineColor(QColor("#EDF1F7"))
        axis_x.setLinePen(QPen(QColor(theme.BORDER), 1))
        axis_x.setLabelsFont(QFont("Vazirmatn", 8))
        step = max(1, len(points) // 6)
        for index in range(0, len(points), step):
            axis_x.append(format_jalali_day(points[index][0]), index)
        axis_x.append(format_jalali_day(points[-1][0]), len(points))
        axis_x.setRange(0, len(points))
        chart.addAxis(axis_x, Qt.AlignBottom)
        series.attachAxis(axis_x)

        # ---- Y: Persian Toman labels -----------------------------------
        axis_y = QCategoryAxis()
        axis_y.setLabelsColor(QColor(theme.MUTED))
        axis_y.setGridLineColor(QColor("#EDF1F7"))
        axis_y.setLinePen(QPen(QColor(theme.BORDER), 1))
        axis_y.setLabelsFont(QFont("Vazirmatn", 8))

        values = [p[1] for p in points]
        lo, hi = min(values), max(values)
        pad = (hi - lo) * 0.12 or max(hi * 0.05, 1)
        lo, hi = lo - pad, hi + pad
        bands = 4
        for i in range(bands + 1):
            value = lo + (hi - lo) * i / bands
            axis_y.append(format_toman(value, with_unit=False), value)
        axis_y.setRange(lo, hi)
        chart.addAxis(axis_y, Qt.AlignLeft)
        series.attachAxis(axis_y)


class KeyValueRow(QWidget):
    def __init__(self, key: str, value: str, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 6)
        k = QLabel(key)
        k.setObjectName("Muted")
        v = QLabel(value)
        v.setStyleSheet("font-weight: 700;")
        v.setWordWrap(True)
        v.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        layout.addWidget(k)
        layout.addStretch(1)
        layout.addWidget(v, 1)
