"""Digikala adapter — Amazing Deals and home-appliance discovery.

Verified contract (public web API, no key)
------------------------------------------
Digikala moved its read endpoints from ``/v1/search/`` and
``/v1/incredible-offers/products/`` to the *discovery* service on 2026-11-13.
The old paths now answer 404 for everyone, so this adapter only uses the paths
that were confirmed live on 2026-11-25:

    GET https://api.digikala.com/discovery/api/v1/search?q={q}&page=N

Card shape (confirmed)::

    data.products[]        id, title_fa, title_en, url.uri, images[].url,
                           status, default_variant.price.{selling_price,
                           rrp_price, discount_percent, is_incredible, badge},
                           default_variant.seller.title,
                           default_variant.status ("marketable"),
                           default_variant.warranty

There is no longer a public per-category listing path nor a per-product detail
path, so both discovery and detail work go through the search endpoint. The
Amazing Deals section is identified by ``price.is_incredible`` on search
results, which is the same flag the site itself renders its شگفت‌انگیز badge
from.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

from app.core.matching import build_identity, is_excluded
from app.util.text import norm
from app.sources.base import (
    BaseAdapter,
    HttpClient,
    Listing,
    SourceError,
    SourceStatus,
    parse_price,
    safe_int,
)

API = "https://api.digikala.com/discovery/api/v1"
SITE = "https://www.digikala.com"

# Search responses are reused between the "amazing deals" pass and the
# category pass so one scan never fetches the same page twice.
_CACHE_TTL = 180.0


@dataclass(frozen=True)
class CategorySpec:
    slug: str
    query: str
    label_fa: str


# Home appliances + TV/audio only. Mobile phones, laptops and gaming are
# deliberately absent (product requirement section 5).
DIGIKALA_CATEGORIES: list[CategorySpec] = [
    CategorySpec("refrigerator", "یخچال فریزر", "یخچال و فریزر"),
    CategorySpec("freezer", "فریزر", "فریزر"),
    CategorySpec("washing-machine", "ماشین لباسشویی", "لباسشویی"),
    CategorySpec("dishwasher", "ماشین ظرفشویی", "ظرفشویی"),
    CategorySpec("gas-stove", "اجاق گاز", "اجاق گاز و هود"),
    CategorySpec("oven", "فر برقی", "فر و اجاق توکار"),
    CategorySpec("microwave", "مایکروویو", "مایکروویو"),
    CategorySpec("air-conditioner", "کولر اسپلیت", "کولر و تهویه"),
    CategorySpec("heating-cooling", "بخاری برقی", "گرمایش و آبگرمکن"),
    CategorySpec("tv", "تلویزیون", "تلویزیون"),
    CategorySpec("soundbar", "ساندبار", "ساندبار و هوم تئاتر"),
    CategorySpec("vacuum-cleaner", "جاروبرقی", "جاروبرقی"),
    CategorySpec("air-fryer", "ایر فرایر", "ایر فرایر و سرخ‌کن"),
    CategorySpec("coffee-maker", "قهوه ساز", "قهوه‌ساز و اسپرسو"),
    CategorySpec("tea-maker", "چای ساز", "چای‌ساز و کتری"),
    CategorySpec("food-processor", "غذاساز", "غذاساز و آسیاب"),
    CategorySpec("blender", "مخلوط کن", "مخلوط‌کن و میکسر"),
    CategorySpec("iron", "اتو", "اتو و اتو بخار"),
]

AMAZING_LABEL = "شگفت‌انگیزهای دیجی‌کالا"

# Optional sports categories: mountaineering / camping and bodybuilding /
# home fitness gear. Discovered exactly like the appliance
# categories, so their شگفت‌انگیز offers are watched on every scan.
DIGIKALA_SPORT_CATEGORIES: list[CategorySpec] = [
    CategorySpec("hiking-backpack", "کوله پشتی کوهنوردی", "کوله پشتی و کوهنوردی"),
    CategorySpec("tent", "چادر مسافرتی", "چادر و کیسه خواب"),
    CategorySpec("sleeping-bag", "کیسه خواب", "چادر و کیسه خواب"),
    CategorySpec("hiking-shoes", "کفش کوهنوردی", "کفش کوهنوردی"),
    CategorySpec("headlamp", "هدلامپ و چراغ قوه", "روشنایی و ابزار کوهنوردی"),
    CategorySpec("trekking-pole", "عصای کوهنوردی", "عصا و ابزار کوهنوردی"),
    CategorySpec("flask", "قمقمه و فلاسک", "قمقمه و فلاسک"),
    CategorySpec("camping-stove", "اجاق سفری", "اجاق و ظروف سفری"),
    CategorySpec("dumbbell", "دمبل", "دمبل و هالتر"),
    CategorySpec("barbell", "هالتر و صفحه وزنه", "دمبل و هالتر"),
    CategorySpec("pull-up-bar", "میله بارفیکس", "بارفیکس و دستگاه بدنسازی"),
    CategorySpec("resistance-band", "کش بدنسازی", "کش و لوازم بدنسازی"),
    CategorySpec("treadmill", "تردمیل", "تردمیل و دوچرخه ثابت"),
    CategorySpec("sports-bag", "ساک ورزشی", "ساک و لوازم ورزشی"),
]

SPORT_LABELS_FA: frozenset[str] = frozenset(s.label_fa for s in DIGIKALA_SPORT_CATEGORIES)
ALL_CATEGORIES: list[CategorySpec] = DIGIKALA_CATEGORIES + DIGIKALA_SPORT_CATEGORIES


def is_sport_category(label: str | None) -> bool:
    """True when a listing belongs to one of the optional sports categories."""
    return bool(label) and label in SPORT_LABELS_FA


def _item_label(title: str, fallback: str) -> str:
    """Sport category label taken from the item's own title.

    A discovery search answers with loosely related cards: the «اجاق سفری»
    query also returns travel bags, and every card inheritted the query's label
    («اجاق و ظروف سفری»). That mislabel reached the advertising copy — a travel
    bag was published as a camp stove — and made shipping classification see a
    large «gas_stove» next to its real small class. The title is the reliable
    signal, so the longest query word found in it wins.
    """
    if not is_sport_category(fallback):
        return fallback
    text = norm(title or "")
    if not text:
        return fallback
    # The leading word of a query is its distinctive one («کوله»، «چادر»، «ساک»);
    # shared words like «کوهنوردی» must not move a backpack into hiking shoes.
    best_len = 0
    best = fallback
    for spec in DIGIKALA_SPORT_CATEGORIES:
        word = norm(spec.query).split()[0]
        if len(word) < 2:
            continue
        if re.search(rf"(?<![\w\u0600-\u06FF]){re.escape(word)}(?![\w\u0600-\u06FF])", text):
            if len(word) > best_len:
                best_len = len(word)
                best = spec.label_fa
    return best



class DigikalaAdapter(BaseAdapter):
    name = "digikala"
    display_name_fa = "دیجی‌کالا"
    kind = "discovery"

    def __init__(self, http: HttpClient | None = None, page_size: int = 24):
        super().__init__(http)
        self.page_size = page_size
        self._cache: dict[tuple[str, int], tuple[float, list[dict[str, Any]]]] = {}

    # ------------------------------------------------------------------ #
    def health_check(self) -> SourceStatus:
        start = time.perf_counter()
        try:
            cards = self._search_cards("یخچال", page=1, use_cache=False)
            ms = int((time.perf_counter() - start) * 1000)
            if not cards:
                return SourceStatus(False, ms, "پاسخی از دیجی‌کالا دریافت نشد", "empty search", 0)
            return SourceStatus(True, ms, "اتصال برقرار است", f"{len(cards)} کالا در پاسخ", len(cards))
        except SourceError as exc:
            return SourceStatus(False, int((time.perf_counter() - start) * 1000),
                                exc.message_fa, str(exc), 0)
        except Exception as exc:  # pragma: no cover
            return SourceStatus(False, int((time.perf_counter() - start) * 1000),
                                "خطای ناشناخته", str(exc), 0)

    # ------------------------------------------------------------------ #
    def _search_cards(self, query: str, page: int = 1, use_cache: bool = True) -> list[dict[str, Any]]:
        key = (query, page)
        if use_cache:
            hit = self._cache.get(key)
            if hit and time.monotonic() - hit[0] < _CACHE_TTL:
                return hit[1]

        payload = self.http.get_json(
            f"{API}/search",
            params={"q": query, "page": page},
            headers={"Origin": SITE, "Referer": f"{SITE}/"},
        )
        data = payload.get("data") or {}
        cards = [c for c in (data.get("products") or []) if isinstance(c, dict)]
        self._cache[key] = (time.monotonic(), cards)
        return cards

    # ------------------------------------------------------------------ #
    def fetch_amazing_deals(self, max_pages: int = 2) -> list[Listing]:
        """Source A — items carrying Digikala's شگفت‌انگیز flag.

        The dedicated deals feed endpoint is no longer public, so the flag is
        read from ordinary searches (appliances *and* the optional sports gear).
        This finds the same products the site badges as Amazing Deals, and never
        invents a discount.
        """
        out: list[Listing] = []
        seen: set[str] = set()
        for spec in ALL_CATEGORIES:
            # Sports items keep their own category so the UI can group them;
            # appliances stay under the شگفت‌انگیز label as before.
            label = spec.label_fa if is_sport_category(spec.label_fa) else AMAZING_LABEL
            for page in range(1, max_pages + 1):
                cards = self._search_cards(spec.query, page)
                if not cards:
                    break
                for card in cards:
                    if not _is_incredible(card):
                        continue
                    listing = self._to_listing(card, label)
                    if listing and listing.external_id not in seen:
                        seen.add(listing.external_id)
                        out.append(listing)
                if len(cards) < self.page_size:
                    break
        return out

    def fetch_category(self, spec: CategorySpec, max_pages: int = 1) -> list[Listing]:
        """Source B — one home-appliance category, read through search."""
        out: list[Listing] = []
        for page in range(1, max_pages + 1):
            cards = self._search_cards(spec.query, page)
            if not cards:
                break
            out.extend(self._parse_cards(cards, spec.label_fa))
            if len(cards) < self.page_size:
                break
        return out

    def search(self, query: str, max_pages: int = 1, label: str | None = None) -> list[Listing]:
        out: list[Listing] = []
        for page in range(1, max_pages + 1):
            cards = self._search_cards(query, page, use_cache=False)
            if not cards:
                break
            out.extend(self._parse_cards(cards, label or f"جست‌وجو: {query}"))
            if len(cards) < self.page_size:
                break
        return out

    def fetch_product(self, product_id: int | str) -> dict[str, Any]:
        """Digikala has no public per-product endpoint any more.

        Callers must treat this as "not available" rather than assume a price.
        """
        raise SourceError(
            "دیجی‌کالا دیگر اندپوینت عمومی جزئیات محصول ندارد",
            SourceError.NOT_FOUND,
            404,
        )

    # ------------------------------------------------------------------ #
    def _parse_cards(self, cards: list[dict[str, Any]], label: str) -> list[Listing]:
        out: list[Listing] = []
        for card in cards:
            listing = self._to_listing(card, label)
            if listing:
                out.append(listing)
        return out

    def _to_listing(self, card: dict[str, Any], label: str) -> Listing | None:
        item = card.get("product") if isinstance(card.get("product"), dict) else card
        if not isinstance(item, dict):
            return None
        title = item.get("title_fa") or item.get("title") or ""
        if not title or is_excluded(title):
            return None
        # Discovery returns loosely related cards, so an item's own title decides
        # its sport category (a travel bag found under «اجاق سفری» stays a bag).
        label = _item_label(title, label)

        external_id = safe_int(item.get("id")) or item.get("id")
        if external_id is None:
            return None

        variant = item.get("default_variant") or {}
        price_info = variant.get("price") or {}
        seller = variant.get("seller") or {}

        # Digikala's API reports prices in Rial while every other source in this
        # app reports Toman (Rial / 10). Verified on 2026-11-25: Philips DST5010
        # is 128,000,000 here and 11,290,000 Toman on Technolife.
        selling = _rial_to_toman(parse_price(price_info.get("selling_price")))
        rrp = _rial_to_toman(parse_price(price_info.get("rrp_price")))
        discount = price_info.get("discount_percent")
        if discount is None:
            discount = price_info.get("discount")

        url = item.get("url")
        if isinstance(url, dict):
            url = url.get("uri")
        if url and not str(url).startswith("http"):
            url = SITE + str(url)

        image_url = _first_image(item.get("images"))

        # "marketable" is the site's own in-stock state for the default variant.
        status = variant.get("status") or item.get("status")
        available = item.get("is_available")
        if available is None:
            available = str(status or "").lower() in ("marketable", "in_stock", "available")
        elif isinstance(available, str):
            available = available.lower() not in ("false", "0", "no")

        specs: dict[str, Any] = {}
        if _is_incredible(card):
            specs["is_incredible"] = True
        warranty = variant.get("warranty")
        if isinstance(warranty, dict):
            warranty = warranty.get("title_fa") or warranty.get("title_en")
        if warranty and isinstance(warranty, str):
            specs["warranty"] = warranty.strip()
        color = variant.get("color")
        if isinstance(color, dict) and color.get("title"):
            specs["color"] = color["title"]

        return Listing(
            source=self.name,
            external_id=str(external_id),
            title=title.strip(),
            url=url,
            image_url=image_url,
            price=selling,
            original_price=rrp,
            discount_pct=float(discount) if isinstance(discount, (int, float)) else None,
            is_available=bool(available),
            seller=(seller.get("title") if isinstance(seller, dict) else None) or "دیجی‌کالا",
            category=label,
            specs=specs,
        )


def _rial_to_toman(value: int | None) -> int | None:
    """Digikala prices are Rial; the rest of the app works in Toman."""
    if not value or value <= 0:
        return None
    return int(round(value / 10))


def _is_incredible(card: dict[str, Any]) -> bool:
    item = card.get("product") if isinstance(card.get("product"), dict) else card
    variant = (item or {}).get("default_variant") or {}
    price = variant.get("price") or {}
    if price.get("is_incredible"):
        return True
    badge = price.get("badge") or {}
    title = str(badge.get("title") or "")
    return "شگفت" in title


def _image_url_value(value: Any) -> str | None:
    """An image URL from a str, or the first URL of a list of candidates."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, (list, tuple)):
        for item in value:
            found = _image_url_value(item)
            if found:
                return found
    return None


def _first_image(images: Any) -> str | None:
    """First product image from either card shape.

    The discovery API returns ``images`` in two shapes: a list of
    ``{"url": ...}`` entries and ``{"main": {"url": ["..."], "webp_url": [...]}}``.
    Only the list shape used to be read, so a card with the dict shape was
    stored with no image at all and every Rubika post for it was blocked as
    "original image not retrieved".
    """
    fields = ("url", "webp_url", "src")
    if isinstance(images, dict):
        for key in ("main", "primary", "thumbnail"):
            entry = images.get(key)
            if isinstance(entry, dict):
                for field in fields:
                    found = _image_url_value(entry.get(field))
                    if found:
                        return found
            else:
                found = _image_url_value(entry)
                if found:
                    return found
        for entry in images.values():
            found = _image_url_value(entry)
            if found:
                return found
        return None
    if isinstance(images, list):
        for entry in images:
            if isinstance(entry, dict):
                for field in fields:
                    found = _image_url_value(entry.get(field))
                    if found:
                        return found
            else:
                found = _image_url_value(entry)
                if found:
                    return found
    return None


def build_digikala_listing_identity(listing: Listing):
    """Helper used by the pipeline to attach a comparable identity."""
    return build_identity(listing.title)
