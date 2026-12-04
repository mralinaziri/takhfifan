"""Technolife adapter — home-appliance discovery (Source C) and price evidence.

Technolife is a *primary discovery source*, not merely a price-comparison site:
products may appear here that never appeared on Digikala first.

Verified contract (public GraphQL, no key) — confirmed live 2026-11-25:

    POST https://www.technolife.com/searchapi   -> search_page_results
    POST https://www.technolife.com/catalog     -> getNavBar,
                                                   get_menu_products,
                                                   marketing_group_results
    POST https://www.technolife.com/shop_product -> get_product_page

Body: {"query": "...", "variables": {...}}. Card fields are:

    name, code ("TLP-65272"), image, normal_price, discount ("11%" string),
    discounted_price, deadline (epoch ms string), available (stock count),
    score_avg, score_count, marketing_group

Some services answer 503/400 to the public while the site still renders the
same data server-side, so a Next.js ``__NEXT_DATA__`` fallback is kept.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

from app.core.matching import is_excluded
from app.sources.base import (
    BaseAdapter,
    HttpClient,
    Listing,
    MarketOffer,
    SourceError,
    SourceStatus,
    parse_price,
    safe_int,
)

BASE = "https://www.technolife.com"

CARD_FIELDS = (
    "name code image normal_price discount discounted_price deadline "
    "score_count score_avg available marketing_group"
)

OFFER_FIELDS = (
    "_id seller seller_code price discounted_price discount guarantee available "
    "stock_text delivery_text insurance { bill } score on_schedule faultless "
    "is_techno is_turbo deadline marketing_group"
)

Q_MENU_PRODUCTS = (
    "query get_menu_products ($url: String, $filterObj: filter_obj) { "
    "get_menu_products (url: $url, filterObj: $filterObj) { "
    f"results {{ {CARD_FIELDS} }} count }} }}"
)

Q_SEARCH = (
    "query search_page_results ($text: String!, $filter: filter_obj) { "
    "search_page_results (text: $text, filter: $filter) { "
    f"results {{ {CARD_FIELDS} }} count }} }}"
)

Q_PRODUCT = (
    "query get_product_page ($code: String) { get_product_page (code: $code) { "
    "has_insurance product_info { _id code title model main_image { image } "
    "sub_images { image } is_available score_avg score_count "
    "category { code name } brand { name enName code } } "
    f"seller_items_component {{ color {{ value }} seller_items {{ {OFFER_FIELDS} }} "
    "cluster_seller_items { cluster_type { name } seller_items { _id seller_code "
    "price discounted_price available } } } "
    "configurations_component { title info { item value } } } }"
)

Q_NAV = "query { getNavBar }"

Q_DEALS = (
    "query marketing_group_results ($marketing_group: String, $filter: filter_obj) { "
    "marketing_group_results (marketing_group: $marketing_group, filter: $filter) { "
    f"results {{ {CARD_FIELDS} }} count }} }}"
)

# Categories we must monitor; matched against the live navbar tree.
APPLIANCE_BRANCH_KEYWORDS = ("لوازم خانگی", "خانه و آشپزخانه", "لوازم خانه", "صوتی تصویری")
APPLIANCE_SUBCATEGORY_KEYWORDS = (
    "یخچال", "فریزر", "لباسشویی", "ظرفشویی", "اجاق", "فر", "مایکروویو",
    "کولر", "تهویه", "بخاری", "تلویزیون", "ساندبار", "هوم تئاتر", "جارو",
    "ایر فرایر", "ایرفرایر", "سرخ کن", "قهوه", "اسپرسو", "چای ساز", "کتری",
    "غذاساز", "آسیاب", "مخلوط کن", "میکسر", "اتو",
)

_NEXT_DATA = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S
)
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def product_url(code: str | None) -> str | None:
    if not code:
        return None
    return f"{BASE}/product-{str(code).removeprefix('TLP-')}"


def _abs_image(path: str | None) -> str | None:
    if not path:
        return None
    if str(path).startswith("http"):
        return str(path)
    return f"{BASE}{path}" if str(path).startswith("/") else f"{BASE}/{path}"


def _discount_number(value: Any) -> float | None:
    """Live cards send the discount as a string such as "11%"."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"[\d۰-۹٠-٩]+(?:[.,][\d۰-۹٠-٩]+)?", str(value))
    if not match:
        return None
    try:
        return float(match.group(0).translate(_DIGITS).replace(",", "."))
    except ValueError:
        return None


@dataclass(frozen=True)
class TlCategory:
    title: str
    url: str


class TechnolifeAdapter(BaseAdapter):
    name = "technolife"
    display_name_fa = "تکنولایف"
    kind = "discovery"

    def __init__(self, http: HttpClient | None = None, page_size: int = 24):
        super().__init__(http)
        self.page_size = page_size

    # ------------------------------------------------------------------ #
    def _gql(self, service: str, query: str, variables: dict[str, Any] | None = None) -> dict:
        try:
            body = self.http.post_json(
                f"{BASE}/{service}",
                {"query": query, "variables": variables or {}},
                headers={"Origin": BASE, "Referer": f"{BASE}/"},
            )
        except SourceError as exc:
            if exc.status in (503, 400):
                return {}
            raise
        if not isinstance(body, dict):
            raise SourceError("پاسخ غیرمنتظره از تکنولایف", SourceError.PARSE)
        if body.get("errors"):
            # Unknown filter/ordering values come back as GraphQL errors on HTTP 200.
            raise SourceError("درخواست GraphQL رد شد", SourceError.PARSE, 400)
        return body.get("data") or {}

    def _gql_or_empty(self, service: str, query: str,
                      variables: dict[str, Any] | None = None) -> dict:
        """GraphQL call that tolerates a rejected filter (returns no rows)."""
        try:
            return self._gql(service, query, variables)
        except SourceError as exc:
            if exc.kind == SourceError.BLOCKED:
                raise
            return {}

    def _page_data(self, path: str, query_name: str) -> dict[str, Any]:
        """Read a GraphQL answer that the site rendered into __NEXT_DATA__."""
        try:
            html = self.http.get_text(f"{BASE}{path}")
        except SourceError:
            return {}
        match = _NEXT_DATA.search(html)
        if not match:
            return {}
        try:
            queries = json.loads(match.group(1))["props"]["pageProps"]["dehydratedState"]["queries"]
        except (ValueError, KeyError, TypeError):
            return {}
        for entry in queries:
            key = entry.get("queryKey") or []
            query = key[1].get("query") if len(key) > 1 and isinstance(key[1], dict) else None
            if not isinstance(query, dict):
                continue
            name = query.get("__name") or next(iter(query), None)
            if name != query_name:
                continue
            data = (entry.get("state") or {}).get("data")
            if isinstance(data, dict) and isinstance(data.get("pages"), list) and "pageParams" in data:
                return data["pages"][0] if data["pages"] else {}
            return data if isinstance(data, dict) else {}
        return {}

    # ------------------------------------------------------------------ #
    def health_check(self) -> SourceStatus:
        start = time.perf_counter()
        try:
            data = self._gql("catalog", Q_NAV) or self._page_data("/", "getNavBar")
            ms = int((time.perf_counter() - start) * 1000)
            if not data:
                return SourceStatus(False, ms, "پاسخی از تکنولایف دریافت نشد", "empty navbar", 0)
            return SourceStatus(True, ms, "اتصال برقرار است", "getNavBar پاسخ داد", 1)
        except SourceError as exc:
            return SourceStatus(False, int((time.perf_counter() - start) * 1000),
                                exc.message_fa, str(exc), 0)
        except Exception as exc:  # pragma: no cover
            return SourceStatus(False, int((time.perf_counter() - start) * 1000),
                                "خطای ناشناخته", str(exc), 0)

    # ------------------------------------------------------------------ #
    def discover_appliance_categories(self) -> list[TlCategory]:
        """Find home-appliance category pages in the live navigation tree.

        Dynamic discovery keeps monitoring alive when Technolife reorganises its
        menu instead of depending on hard-coded paths.
        """
        data = self._gql_or_empty("catalog", Q_NAV) or self._page_data("/", "getNavBar")
        root = (data or {}).get("getNavBar") or {}
        found: list[TlCategory] = []

        def walk(node: dict[str, Any], inside: bool) -> None:
            title = str(node.get("title") or "")
            url = node.get("url_name") or ""
            hit = inside or any(k in title for k in APPLIANCE_BRANCH_KEYWORDS)
            if hit and url and str(url).startswith("/category"):
                if inside and any(k in title for k in APPLIANCE_SUBCATEGORY_KEYWORDS):
                    found.append(TlCategory(title.strip(), str(url)))
                elif any(k in title for k in APPLIANCE_BRANCH_KEYWORDS):
                    found.append(TlCategory(title.strip(), str(url)))
            for child in node.get("children") or []:
                if isinstance(child, dict):
                    walk(child, hit)

        for child in root.get("children") or []:
            if isinstance(child, dict):
                walk(child, False)

        seen: set[str] = set()
        uniq: list[TlCategory] = []
        for cat in found:
            if cat.url not in seen:
                seen.add(cat.url)
                uniq.append(cat)
        return uniq

    def fetch_category(self, url: str, max_pages: int = 1) -> list[Listing]:
        out: list[Listing] = []
        for page in range(max_pages):
            variables = {"url": url,
                         "filterObj": {"skip": page * self.page_size,
                                       "limit": self.page_size}}
            data = self._gql_or_empty("catalog", Q_MENU_PRODUCTS, variables)
            if not data:
                data = self._page_data(url, "get_menu_products")
            node = (data or {}).get("get_menu_products") or {}
            results = node.get("results") or []
            if not results:
                break
            out.extend(self._parse_cards(results, url))
            if len(results) < self.page_size:
                break
        return out

    def search(self, query: str, max_pages: int = 1) -> list[Listing]:
        out: list[Listing] = []
        for page in range(max_pages):
            variables = {
                "text": query,
                "filter": {
                    "skip": page * self.page_size,
                    "limit": self.page_size,
                    "ordering": "kalascore",
                    "available": True,
                },
            }
            data = self._gql_or_empty("searchapi", Q_SEARCH, variables)
            if not data:
                break
            node = (data or {}).get("search_page_results") or {}
            results = node.get("results") or []
            if not results:
                break
            out.extend(self._parse_cards(results, f"جست‌وجو: {query}"))
            if len(results) < self.page_size:
                break
        return out

    def fetch_deals(self, max_pages: int = 1) -> list[Listing]:
        """Technolife's own promotion feed — a real discovery feed."""
        out: list[Listing] = []
        for page in range(max_pages):
            data = self._gql_or_empty(
                "catalog",
                Q_DEALS,
                {"marketing_group": "special",
                 "filter": {"skip": page * self.page_size,
                            "limit": self.page_size}},
            )
            node = (data or {}).get("marketing_group_results") or {}
            results = node.get("results") or []
            if not results:
                break
            deals = self._parse_cards(results, "پیشنهادهای ویژه تکنولایف")
            for item in deals:
                # The promotion feed itself is the "amazing" signal, so focus
                # mode keeps these while the bulk category crawl is skipped.
                item.specs["is_incredible"] = True
            out.extend(deals)
            if len(results) < self.page_size:
                break
        return out

    def fetch_product(self, code: str) -> dict[str, Any]:
        """Full product page including every seller offer (price evidence)."""
        clean = str(code).removeprefix("TLP-")
        data = self._gql_or_empty("shop_product", Q_PRODUCT, {"code": clean})
        if not data:
            data = self._page_data(f"/product-{clean}", "get_product_page")
        return (data or {}).get("get_product_page") or {}

    def fetch_offers(self, code: str) -> list[MarketOffer]:
        """All seller offers for a product — used as market-price evidence."""
        page = self.fetch_product(code)
        return self.parse_offers(page, code)

    def parse_offers(self, page: dict[str, Any], code: str) -> list[MarketOffer]:
        """Parse a ``get_product_page`` payload into market offers (no network)."""
        info = (page or {}).get("product_info") or {}
        title = info.get("title") or ""
        offers: list[MarketOffer] = []
        for component in (page or {}).get("seller_items_component") or []:
            if not isinstance(component, dict):
                continue
            for item in component.get("seller_items") or []:
                if not isinstance(item, dict):
                    continue
                price = parse_price(item.get("price"))
                discounted = parse_price(item.get("discounted_price"))
                effective = discounted or price
                if effective is None:
                    continue
                available = item.get("available")
                offers.append(MarketOffer(
                    source=self.name,
                    seller=str(item.get("seller") or "تکنولایف").strip(),
                    price=effective,
                    is_available=bool(available) if available is not None else True,
                    warranty=item.get("guarantee"),
                    shipping_cost=0,
                    url=product_url(code),
                    product_title=title,
                    product_url=product_url(code),
                ))
        return offers

    # ------------------------------------------------------------------ #
    def _parse_cards(self, results: list[dict[str, Any]], label: str) -> list[Listing]:
        out: list[Listing] = []
        for card in results:
            listing = self._to_listing(card, label)
            if listing:
                out.append(listing)
        return out

    def _to_listing(self, card: dict[str, Any], label: str) -> Listing | None:
        title = card.get("name") or ""
        if not title or is_excluded(title):
            return None
        code = card.get("code")
        if not code:
            return None

        normal = parse_price(card.get("normal_price"))
        discounted = parse_price(card.get("discounted_price"))
        available = card.get("available")
        if available is None or isinstance(available, bool):
            # ``available`` is a stock count on live replies, but a plain flag in
            # some answers; ``safe_int(True)`` is None, which used to mark a
            # sellable product as out of stock and skip it entirely.
            is_available = True if available is None else bool(available)
        else:
            is_available = (safe_int(available) or 0) > 0

        price = discounted or normal
        specs: dict[str, Any] = {}
        if card.get("marketing_group"):
            specs["marketing_group"] = card["marketing_group"]

        return Listing(
            source=self.name,
            external_id=str(code),
            title=str(title).strip(),
            url=product_url(str(code)),
            image_url=_abs_image(card.get("image")),
            price=price,
            original_price=normal if (discounted and normal and normal > discounted) else None,
            discount_pct=_discount_number(card.get("discount")),
            is_available=is_available,
            seller="تکنولایف",
            category=label,
            specs=specs,
        )
