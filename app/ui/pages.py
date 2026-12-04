"""Main application pages: dashboard, deal lists, products, product detail."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QTabWidget,
)

from app.core.pricing import reference_from_sources
from app.ui import icons, theme
from app.ui.context import AppContext
from app.ui.widgets import (
    SOURCE_NAMES_FA,
    SOURCE_PRICE_LABELS,
    DealCard,
    EmptyState,
    KeyValueRow,
    PriceChart,
    SectionHeader,
    StatCard,
    badge,
)
from app.util.dates import format_date_fa, format_relative_fa
from app.util.text import format_int, format_percent, format_toman, truncate

SOURCE_LABELS = {
    "digikala": ("دیجیکالا", "شگفت‌انگیزها، لوازم ورزشی و لوازم خانگی"),
    "technolife": ("تکنولایف", "پیشنهادهای ویژه و کشف محصولات"),
    "torob": ("ترب", "تأیید قیمت مرجع بازار"),
    "emalls": ("ایمالز", "تأیید ثانویه قیمت بازار"),
}


class Page(QWidget):
    """Base page: a scrollable column with standard margins."""

    def __init__(self, ctx: AppContext, title: str = "", subtitle: str = "", parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.body = QWidget()
        self.body.setObjectName("PageBody")
        self.body.setStyleSheet("QWidget#PageBody { background: transparent; border: none; }")
        self._scroll.setWidget(self.body)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._scroll)

        self.layout = QVBoxLayout(self.body)
        self.layout.setContentsMargins(26, 22, 26, 26)
        self.layout.setSpacing(16)

        if title:
            head = QLabel(title)
            head.setObjectName("H1")
            self.layout.addWidget(head)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("Muted")
            sub.setWordWrap(True)
            self.layout.addWidget(sub)
        # NOTE: subclasses append their own content here; a trailing stretch is
        # added by `finish()` so it never lands in the middle of the layout.
        self._finished = False

    def finish(self) -> None:
        """Push trailing whitespace to the bottom once the page is built."""
        if not self._finished:
            self.layout.addStretch(1)
            self._finished = True

    def refresh(self) -> None:  # overridden by subclasses
        return None


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
class DashboardPage(Page):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, "داشبورد", "نمای کلی پایش، وضعیت منابع و آخرین تخفیف‌های واقعی", parent)
        self._build()

    def _build(self) -> None:
        # ---- action row -------------------------------------------------
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.status_label = QLabel("در حال پایش خودکار…")
        self.status_label.setObjectName("Muted")
        self.status_label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.status_label.setStyleSheet(
            f"background: {theme.SUCCESS_BG}; color: {theme.SUCCESS_TEXT};"
            "border-radius: 9px; padding: 6px 14px; font-weight: 700;"
        )
        actions.addWidget(self.status_label)
        actions.addStretch(1)

        scan_btn = QPushButton("  اسکن دستی همه منابع")
        scan_btn.setObjectName("PrimaryButton")
        scan_btn.setIcon(icons.icon("refresh", "#FFFFFF", 16))
        scan_btn.clicked.connect(lambda: self.ctx.request_scan(None))
        actions.addWidget(scan_btn)
        self.layout.addLayout(actions)

        # ---- stat cards --------------------------------------------------
        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.card_products = StatCard("محصولات تحت پایش", "—", theme.PRIMARY, "box")
        self.card_confirmed = StatCard("تخفیف تأییدشده", "—", theme.SUCCESS, "check")
        self.card_potential = StatCard("نیازمند بررسی", "—", theme.WARNING, "alert")
        self.card_offers = StatCard("شواهد قیمت بازار", "—", "#7C3AED", "chart")
        for card in (self.card_products, self.card_confirmed,
                     self.card_potential, self.card_offers):
            stats.addWidget(card, 1)
        self.layout.addLayout(stats)

        # ---- source status ----------------------------------------------
        self.layout.addWidget(SectionHeader("وضعیت منابع", "اتصال، آخرین اسکن و تعداد کشف"))
        self.source_grid = QHBoxLayout()
        self.source_grid.setSpacing(14)
        self.source_cards: dict[str, dict[str, QLabel]] = {}
        for key, (label, desc) in SOURCE_LABELS.items():
            card = QFrame()
            card.setObjectName("Card")
            card.setMinimumHeight(138)
            v = QVBoxLayout(card)
            v.setContentsMargins(16, 14, 16, 14)
            v.setSpacing(5)
            title_row = QHBoxLayout()
            title_row.setSpacing(8)
            name = QLabel(label)
            name.setObjectName("H3")
            name.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            state = QLabel("در انتظار")
            state.setObjectName("MutedSmall")
            state.setStyleSheet("font-weight: 700;")
            state.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            title_row.addWidget(name)
            title_row.addStretch(1)
            title_row.addWidget(state)
            v.addLayout(title_row)

            desc_label = QLabel(desc)
            desc_label.setObjectName("MutedSmall")
            desc_label.setWordWrap(True)
            desc_label.setAlignment(Qt.AlignRight)
            v.addWidget(desc_label)

            last = QLabel("هنوز اسکن نشده")
            last.setObjectName("MutedSmall")
            last.setWordWrap(True)
            last.setAlignment(Qt.AlignRight)
            v.addWidget(last)
            v.addStretch(1)
            self.source_grid.addWidget(card, 1)
            self.source_cards[key] = {"state": state, "last": last}
        self.layout.addLayout(self.source_grid)

        # ---- confirmed deals --------------------------------------------
        self.layout.addWidget(SectionHeader("تخفیف‌های تأییدشده", "تطبیق دقیق + شواهد کافی بازار"))
        self.confirmed_wrap = QVBoxLayout()
        self.confirmed_wrap.setSpacing(10)
        self.layout.addLayout(self.confirmed_wrap)

        self.layout.addWidget(SectionHeader("فرصت‌های نیازمند بررسی",
                                            "قیمت پایین اما شواهد بازار کافی نیست"))
        self.potential_wrap = QVBoxLayout()
        self.potential_wrap.setSpacing(10)
        self.layout.addLayout(self.potential_wrap)
        self.finish()

    # ------------------------------------------------------------------ #
    def refresh(self) -> None:
        stats = self.ctx.db.stats()
        self.card_products.findChild(QLabel, "StatValue").setText(format_int(stats["products"]))
        for card, key in ((self.card_confirmed, "confirmed"), (self.card_potential, "potential"),
                          (self.card_offers, "offers")):
            label = card.findChild(QLabel, "StatValue")
            label.setText(format_int(stats[key]))

        status = self.ctx.scheduler.status()
        if status["paused"]:
            self.status_label.setText("پایش متوقف شده است")
            self.status_label.setStyleSheet(
                f"background: {theme.WARNING_BG}; color: {theme.WARNING_TEXT};"
                "border-radius: 9px; padding: 6px 14px; font-weight: 700;")
        elif status["running"]:
            nxt = format_relative_fa(status["next_run"]) if status.get("next_run") else "به‌زودی"
            self.status_label.setText(f"در حال پایش خودکار — اجرای بعدی {nxt}")
            self.status_label.setStyleSheet(
                f"background: {theme.SUCCESS_BG}; color: {theme.SUCCESS_TEXT};"
                "border-radius: 9px; padding: 6px 14px; font-weight: 700;")
        else:
            self.status_label.setText("پایش متوقف است")
            self.status_label.setStyleSheet(
                f"background: {theme.DANGER_BG}; color: {theme.DANGER_TEXT};"
                "border-radius: 9px; padding: 6px 14px; font-weight: 700;")

        for key, widgets in self.source_cards.items():
            scan = self.ctx.db.last_scan(key)
            enabled = self.ctx.settings.get(f"source_{key}", True)
            if not enabled:
                widgets["state"].setText("غیرفعال")
                widgets["state"].setStyleSheet(f"color: {theme.MUTED}; font-weight: 700;")
                widgets["last"].setText("در تنظیمات غیرفعال شده")
                continue
            if not scan:
                widgets["state"].setText("در انتظار اولین اسکن")
                widgets["state"].setStyleSheet(f"color: {theme.MUTED}; font-weight: 700;")
                widgets["last"].setText("—")
            elif scan["status"] == "failed":
                widgets["state"].setText("خطا")
                widgets["state"].setStyleSheet(f"color: {theme.DANGER}; font-weight: 800;")
                widgets["last"].setText(
                    truncate(scan.get("error") or "ناموفق", 70))
            elif scan["status"] == "partial":
                widgets["state"].setText("نسبتاً موفق")
                widgets["state"].setStyleSheet(f"color: {theme.WARNING}; font-weight: 800;")
                widgets["last"].setText(
                    f"{format_relative_fa(scan['started_at'])} · {format_int(scan['items_found'])} کالا")
            else:
                widgets["state"].setText("فعال")
                widgets["state"].setStyleSheet(f"color: {theme.SUCCESS}; font-weight: 800;")
                widgets["last"].setText(
                    f"{format_relative_fa(scan['started_at'])} · {format_int(scan['items_found'])} کالا")

        self._fill_deals(self.confirmed_wrap, "confirmed", self._open_confirmed)
        self._fill_deals(self.potential_wrap, "potential", self._open_potential)

    def _fill_deals(self, layout: QVBoxLayout, level: str, callback) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        deals = self.ctx.db.list_deals(level=level, limit=3)
        if not deals:
            empty = QLabel("هنوز چیزی ثبت نشده است")
            empty.setObjectName("Muted")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(
                f"background: {theme.SURFACE}; border: 1px dashed {theme.BORDER};"
                "border-radius: 12px; padding: 18px;")
            layout.addWidget(empty)
            return
        prices = self.ctx.db.source_prices([d.get("match_key") for d in deals])
        for deal in deals:
            card = DealCard(deal, prices.get(deal.get("match_key") or "", {}))
            card.clicked.connect(callback)
            layout.addWidget(card)

    def _open_confirmed(self, deal_id: int) -> None:
        self.ctx.navigate("deals_confirmed")

    def _open_potential(self, deal_id: int) -> None:
        self.ctx.navigate("deals_potential")


# --------------------------------------------------------------------------- #
# Deal lists
# --------------------------------------------------------------------------- #
class DealsPage(Page):
    def __init__(self, ctx: AppContext, level: str = "confirmed", parent=None):
        title = "تخفیف‌های تأییدشده" if level == "confirmed" else "فرصت‌های نیازمند بررسی"
        subtitle = ("تطبیق دقیق مدل، شواهد کافی بازار و تخفیف واقعیِ دست‌کم ۳۰٪"
                    if level == "confirmed"
                    else "قیمت پایین اما شواهد بازار کامل نیست — تأیید نشده")
        super().__init__(ctx, title, subtitle, parent)
        self.level = level
        self._build()

    def _build(self) -> None:
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)
        self.search = QLineEdit()
        self.search.setObjectName("SearchField")
        self.search.setPlaceholderText("جست‌وجو در نام کالا، برند یا فروشنده…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self.refresh())
        filter_row.addWidget(self.search, 1)

        self.sort = QComboBox()
        self.sort.addItems(["جدیدترین", "بیشترین تخفیف", "کمترین قیمت"])
        self.sort.currentIndexChanged.connect(lambda _i: self.refresh())
        filter_row.addWidget(self.sort)
        self.layout.addLayout(filter_row)

        self.list_wrap = QVBoxLayout()
        self.list_wrap.setSpacing(10)
        self.layout.addLayout(self.list_wrap)
        self.finish()

    def refresh(self) -> None:
        while self.list_wrap.count():
            item = self.list_wrap.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        deals = self.ctx.db.list_deals(level=self.level, limit=200)
        query = self.search.text().strip()
        if query:
            deals = [d for d in deals if query in (d.get("title") or "")
                     or query in (d.get("seller") or "")
                     or query in (d.get("brand") or "")]

        mode = self.sort.currentText()
        if mode == "بیشترین تخفیف":
            deals.sort(key=lambda d: d.get("discount_pct") or 0, reverse=True)
        elif mode == "کمترین قیمت":
            deals.sort(key=lambda d: d.get("current_price") or 0)
        else:
            deals.sort(key=lambda d: d.get("created_at") or "", reverse=True)

        if not deals:
            empty = EmptyState(
                "tag", "موردی یافت نشد",
                "هنوز تخفیفی با این شرایط ثبت نشده است. پایش خودکار در جریان است." if not query
                else "عبارت جست‌وجو را تغییر دهید.",
            )
            self.list_wrap.addWidget(empty)
            return

        prices = self.ctx.db.source_prices([d.get("match_key") for d in deals])
        for deal in deals:
            card = DealCard(deal, prices.get(deal.get("match_key") or "", {}))
            card.clicked.connect(lambda pid, d=deal: self._open(d))
            self.list_wrap.addWidget(card)

    def _open(self, deal: dict[str, Any]) -> None:
        self.ctx.open_product(int(deal["product_id"]))


# --------------------------------------------------------------------------- #
# Products
# --------------------------------------------------------------------------- #
class ProductsPage(Page):
    COLS = ("کالا", "منبع", "قیمت فعلی", "کمترین قیمت ثبت‌شده", "پایش")

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, "محصولات تحت پایش",
                         "همه کالاهای کشف‌شده از دیجیکالا و تکنولایف", parent)
        self._loading = False
        self._build()

    def _build(self) -> None:
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)
        self.search = QLineEdit()
        self.search.setObjectName("SearchField")
        self.search.setPlaceholderText("جست‌وجوی محصول…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self.refresh())
        filter_row.addWidget(self.search, 1)

        self.category = QComboBox()
        self.category.addItem("همه دسته‌ها", None)
        for key, label in (
            ("refrigerator", "یخچال و فریزر"), ("washing_machine", "لباسشویی"),
            ("dishwasher", "ظرفشویی"), ("gas_stove", "اجاق و هود"),
            ("oven", "فر و اجاق توکار"), ("microwave", "مایکروویو"),
            ("air_conditioner", "کولر و تهویه"), ("heating", "گرمایش"),
            ("tv", "تلویزیون"), ("soundbar", "ساندبار و هوم تئاتر"),
            ("vacuum_cleaner", "جاروبرقی"), ("air_fryer", "ایر فرایر"),
            ("coffee_maker", "قهوه‌ساز و اسپرسو"), ("tea_maker", "چای‌ساز"),
            ("food_processor", "غذاساز"), ("blender", "مخلوط‌کن"),
            ("iron", "اتو"),
        ):
            self.category.addItem(label, key)
        self.category.currentIndexChanged.connect(lambda _i: self.refresh())
        filter_row.addWidget(self.category)

        self.watch_filter = QComboBox()
        self.watch_filter.addItem("همه کالاها", None)
        self.watch_filter.addItem("فقط تحت پایش", True)
        self.watch_filter.addItem("فقط متوقف‌شده", False)
        self.watch_filter.currentIndexChanged.connect(lambda _i: self.refresh())
        filter_row.addWidget(self.watch_filter)
        self.layout.addLayout(filter_row)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setLayoutDirection(Qt.RightToLeft)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setStyleSheet(self.table.styleSheet())
        self.table.cellClicked.connect(self._row_clicked)
        self.table.itemChanged.connect(self._item_changed)
        self.layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        category = self.category.currentData()
        products = self.ctx.db.list_products(
            search=self.search.text().strip(), category=category,
            watched=self.watch_filter.currentData(), limit=400)
        self._loading = True
        try:
            self.table.setRowCount(len(products))
            for row, product in enumerate(products):
                source_fa = {"digikala": "دیجی‌کالا", "technolife": "تکنولایف"}.get(
                    product.get("source"), product.get("source") or "—")
                values = (
                    truncate(product.get("title") or "—", 90),
                    source_fa,
                    format_toman(product.get("last_price")) if product.get("last_price") else "—",
                    format_toman(product.get("min_price")) if product.get("min_price") else "—",
                )
                for col, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item.setData(Qt.UserRole, int(product["id"]))
                    self.table.setItem(row, col, item)

                watching = bool(product.get("watched", 1))
                watch_item = QTableWidgetItem("در حال پایش" if watching else "پایش متوقف")
                watch_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                watch_item.setData(Qt.UserRole, int(product["id"]))
                watch_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable
                                    | Qt.ItemIsUserCheckable)
                watch_item.setCheckState(Qt.Checked if watching else Qt.Unchecked)
                watch_item.setForeground(QBrush(QColor(
                    theme.TEXT_SOFT if watching else theme.MUTED)))
                self.table.setItem(row, 4, watch_item)
                self.table.setRowHeight(row, 46)
        finally:
            self._loading = False

    def _item_changed(self, item: QTableWidgetItem) -> None:
        """The user ticked or cleared the «پایش» switch of a row."""
        if self._loading or item.column() != 4:
            return
        product_id = item.data(Qt.UserRole)
        if not product_id:
            return
        watching = item.checkState() == Qt.Checked
        self.ctx.db.set_product_watched(int(product_id), watching)
        self._loading = True
        try:
            item.setText("در حال پایش" if watching else "پایش متوقف")
            item.setForeground(QBrush(QColor(
                theme.TEXT_SOFT if watching else theme.MUTED)))
        finally:
            self._loading = False
        self.ctx.toast(
            "پایش کالا",
            "پایش این کالا دوباره فعال شد." if watching
            else "پایش این کالا متوقف شد؛ دیگر بررسی نمی‌شود.")

    def _row_clicked(self, row: int, col: int) -> None:
        if col == 4:
            return  # the switch is not a navigation target
        item = self.table.item(row, 0)
        if item is None:
            return
        product_id = item.data(Qt.UserRole)
        if product_id:
            self.ctx.open_product(int(product_id))


# --------------------------------------------------------------------------- #
# Product detail
# --------------------------------------------------------------------------- #
class ProductDetailPage(Page):
    back_requested = Signal()

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(ctx, "", "", parent)
        self.product_id: int | None = None
        self._build()

    def _build(self) -> None:
        top = QHBoxLayout()
        back = QPushButton("  بازگشت")
        back.setObjectName("GhostButton")
        back.setIcon(icons.icon("back", theme.ACCENT, 16))
        back.clicked.connect(self.back_requested.emit)
        top.addWidget(back)

        self.watch_btn = QPushButton("  توقف پایش")
        self.watch_btn.setObjectName("DangerButton")
        self.watch_btn.clicked.connect(self._toggle_watch)
        top.addWidget(self.watch_btn)
        top.addStretch(1)
        self.layout.addLayout(top)

        self.title_label = QLabel("—")
        self.title_label.setObjectName("H1")
        self.title_label.setWordWrap(True)
        self.layout.addWidget(self.title_label)

        meta_row = QHBoxLayout()
        self.source_badge = badge("—", "source")
        self.match_badge = badge("—", "neutral")
        self.link_btn = QPushButton("  مشاهده در سایت")
        self.link_btn.setIcon(icons.icon("external", theme.ACCENT, 15))
        self.link_btn.clicked.connect(self._open_url)
        meta_row.addWidget(self.link_btn)
        meta_row.addStretch(1)
        meta_row.addWidget(self.match_badge)
        meta_row.addWidget(self.source_badge)
        self.layout.addLayout(meta_row)

        # price summary
        price_card = QFrame()
        price_card.setObjectName("Card")
        pv = QHBoxLayout(price_card)
        pv.setContentsMargins(20, 16, 20, 16)
        self.price_now = QLabel("—")
        self.price_now.setObjectName("Price")
        self.price_now.setStyleSheet("font-size: 24px; font-weight: 800;")
        self.price_ref = QLabel("—")
        self.price_ref.setObjectName("PriceMuted")
        self.price_ref.setStyleSheet(
            f"font-size: 17px; font-weight: 800; color: {theme.TEXT};")
        blocks = [(self.price_now, "قیمت فعلی"),
                  (self.price_ref, "مرجع بازار (کمترین)")]
        self.price_sources: dict[str, QLabel] = {}
        for key, label in SOURCE_PRICE_LABELS:
            value = QLabel("—")
            value.setObjectName("PriceMuted")
            self.price_sources[key] = value
            blocks.append((value, f"قیمت در {label}"))
        for label, caption in blocks:
            wrap = QVBoxLayout()
            wrap.setSpacing(2)
            cap = QLabel(caption)
            cap.setObjectName("MutedSmall")
            wrap.addWidget(cap)
            wrap.addWidget(label)
            pv.addLayout(wrap)
        pv.addStretch(1)
        self.layout.addWidget(price_card)

        tabs = QTabWidget()
        tabs.addTab(self._build_chart_tab(), "نمودار تاریخچه قیمت")
        tabs.addTab(self._build_offers_tab(), "مقایسه فروشنده‌ها")
        tabs.addTab(self._build_specs_tab(), "مشخصات")
        self.layout.addWidget(tabs, 1)

    def _build_chart_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 12, 8, 8)
        self.chart = PriceChart()
        v.addWidget(self.chart, 1)
        self.chart_hint = QLabel("داده‌ای برای نمایش نیست")
        self.chart_hint.setObjectName("Muted")
        self.chart_hint.setAlignment(Qt.AlignCenter)
        v.addWidget(self.chart_hint)
        return w

    def _build_offers_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 12, 8, 8)
        self.offers_table = QTableWidget(0, 4)
        self.offers_table.setHorizontalHeaderLabels(
            ["فروشنده", "قیمت", "موجودی", "منبع"])
        self.offers_table.verticalHeader().setVisible(False)
        self.offers_table.setShowGrid(False)
        self.offers_table.setAlternatingRowColors(True)
        self.offers_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.offers_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.offers_table.horizontalHeader().setDefaultAlignment(Qt.AlignRight | Qt.AlignVCenter)
        v.addWidget(self.offers_table, 1)
        return w

    def _build_specs_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 12, 8, 8)
        self.specs_wrap = QVBoxLayout()
        self.specs_wrap.setSpacing(0)
        v.addLayout(self.specs_wrap)
        v.addStretch(1)
        return w

    # ------------------------------------------------------------------ #
    def load(self, product_id: int) -> None:
        self.product_id = product_id
        self.refresh()

    def refresh(self) -> None:
        if self.product_id is None:
            return
        db = self.ctx.db
        product = db.get_product(self.product_id)
        if not product:
            return

        self.title_label.setText(product.get("title") or "—")
        source_fa = SOURCE_NAMES_FA.get(
            product.get("source"), product.get("source") or "—")
        self.source_badge.setText(source_fa)

        if product.get("url"):
            self.link_btn.setEnabled(True)
        else:
            self.link_btn.setText("  لینک در دسترس نیست")
            self.link_btn.setEnabled(False)

        # current price from latest snapshot
        history = db.price_history(self.product_id, days=365)
        last_price = history[-1]["price"] if history else None
        self.price_now.setText(format_toman(last_price))

        offers = db.offers_for_product(self.product_id)
        # Cheapest live price per site across the same matched product group.
        group_key = product.get("match_key") or ""
        prices_by_source = db.source_prices([group_key]).get(group_key, {})
        reference = reference_from_sources(prices_by_source, product.get("source"))
        self.price_ref.setText(format_toman(reference))
        for key, value_label in self.price_sources.items():
            value_label.setText(format_toman(prices_by_source.get(key)))

        match_kind = product.get("match_kind") or ("exact" if product.get("match_key") else None)
        self.match_badge.setText("تطبیق دقیق" if match_kind == "exact" else "در انتظار تطبیق")

        watching = bool(product.get("watched", 1))
        self.watch_btn.setText("  توقف پایش" if watching else "  شروع پایش")
        self.watch_btn.setObjectName("DangerButton" if watching else "SuccessButton")
        self.watch_btn.style().unpolish(self.watch_btn)
        self.watch_btn.style().polish(self.watch_btn)

        if history:
            self.chart.plot(history)
            self.chart_hint.setVisible(False)
        else:
            self.chart_hint.setVisible(True)

        self.offers_table.setRowCount(len(offers))
        for row, offer in enumerate(offers[:200]):
            values = (
                offer.get("seller") or "—",
                format_toman(offer.get("price")),
                "موجود" if offer.get("is_available") else "ناموجود",
                SOURCE_NAMES_FA.get(offer.get("source"), "—"),
            )
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.offers_table.setItem(row, col, item)
            self.offers_table.setRowHeight(row, 40)

        while self.specs_wrap.count():
            item = self.specs_wrap.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        specs = db.product_specs(self.product_id)
        if specs:
            for spec in specs:
                self.specs_wrap.addWidget(KeyValueRow(str(spec["key"]), str(spec["value"])))
        else:
            hint = KeyValueRow("دسته‌بندی", product.get("category") or "—")
            self.specs_wrap.addWidget(hint)
            hint2 = KeyValueRow("منبع کشف", source_fa)
            self.specs_wrap.addWidget(hint2)
            if product.get("model"):
                hint3 = KeyValueRow("مدل", str(product["model"]))
                self.specs_wrap.addWidget(hint3)

    def _toggle_watch(self) -> None:
        if self.product_id is None:
            return
        product = self.ctx.db.get_product(self.product_id)
        if not product:
            return
        watching = bool(product.get("watched", 1))
        self.ctx.db.set_product_watched(self.product_id, not watching)
        self.ctx.toast(
            "پایش کالا",
            "پایش این کالا متوقف شد؛ دیگر بررسی نمی‌شود." if watching
            else "پایش این کالا دوباره فعال شد.")
        self.refresh()
        self.ctx.refresh_all()

    def _open_url(self) -> None:
        if self.product_id is None:
            return
        product = self.ctx.db.get_product(self.product_id)
        if product and product.get("url"):
            from app.platform import open_external

            open_external(product["url"])
