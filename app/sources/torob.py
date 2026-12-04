"""Torob adapter — primary market-price verification source.

Contract (public web API used by torob.com itself, no key):

    GET https://api.torob.com/v4/base-product/search/?page=0&sort=popularity&size=24&q={q}
    GET https://api.torob.com/v4/base-product/details/?prk={random_key}
    GET https://api.torob.com/v4/base-product/sellers/?prk={random_key}&list_type=products_info

Seller rows expose exactly the trust signals we need: ``shop_name``, ``price``,
``availability``, ``is_price_unreliable``, ``shop_score``, ``free_shipping``.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

from app.core.matching import ProductIdentity, build_identity, compare_identities
from app.sources.base import (
    BaseAdapter,
    HttpClient,
    MarketOffer,
    SourceError,
    SourceStatus,
    parse_price,
    safe_int,
)

API = "https://api.torob.com"
SITE = "https://torob.com"

#: After a 490/403 the captcha wall (arcaptcha) is up; it does not clear on
#: its own within minutes. Retrying every 10 minutes for every product only
#: floods the log and wastes the scan, so back off for hours and let the other
#: verifiers (Emalls) carry the scan meanwhile.
BLOCK_COOLDOWN = 6 * 3600.0

log = logging.getLogger("takhfifan.sources.torob")

_UUID_RE = __import__("re").compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


def _absolute_url(path: Any) -> str | None:
    """Torob returns some product links absolute and some relative.

    Prefixing an already-absolute link produced ``https://torob.comhttps://…``,
    so the link in the notification opened a broken page.
    """
    if not path:
        return None
    text = str(path).strip()
    if not text:
        return None
    if text.startswith("http"):
        return text
    return f"{SITE}{text if text.startswith('/') else '/' + text}"


@dataclass
class TorobProduct:
    prk: str
    name1: str
    name2: str | None
    price: int | None
    url: str | None


class TorobAdapter(BaseAdapter):
    name = "torob"
    display_name_fa = "ترب"
    kind = "verification"

    def __init__(self, http: HttpClient | None = None):
        super().__init__(http)
        self._blocked_until = 0.0
        self._blocked_logged = False

    # ------------------------------------------------------------------ #
    def _guard(self) -> None:
        """Fail fast while the block cooldown is running (no network call)."""
        remaining = self._blocked_until - time.monotonic()
        if remaining > 0:
            raise SourceError(
                f"ترب موقتاً مسدود است؛ {int(remaining)} ثانیه تا تلاش بعدی",
                SourceError.DISABLED, 490,
            )

    def _note(self, exc: SourceError) -> None:
        if exc.kind != SourceError.BLOCKED:
            return
        self._blocked_until = time.monotonic() + BLOCK_COOLDOWN
        if not self._blocked_logged:
            log.warning("torob blocked (HTTP %s): verification paused for %ds",
                        exc.status, int(BLOCK_COOLDOWN))
            self._blocked_logged = True

    def block_status(self) -> dict[str, Any]:
        """Remaining cooldown, for the health card and tests."""
        remaining = max(0.0, self._blocked_until - time.monotonic())
        return {"blocked": remaining > 0, "seconds_left": int(remaining)}

    def health_check(self) -> SourceStatus:
        import time

        start = time.perf_counter()
        try:
            rows = self.search_products("ماشین لباسشویی", size=5)
            ms = int((time.perf_counter() - start) * 1000)
            if not rows:
                return SourceStatus(False, ms, "پاسخی از ترب دریافت نشد", "empty search", 0)
            return SourceStatus(True, ms, "اتصال برقرار است", f"{len(rows)} نتیجه", len(rows))
        except SourceError as exc:
            return SourceStatus(False, int((time.perf_counter() - start) * 1000),
                                exc.message_fa, str(exc), 0)
        except Exception as exc:  # pragma: no cover
            return SourceStatus(False, int((time.perf_counter() - start) * 1000),
                                "خطای ناشناخته", str(exc), 0)

    # ------------------------------------------------------------------ #
    def search_products(self, query: str, size: int = 24, page: int = 0) -> list[TorobProduct]:
        self._guard()
        try:
            payload = self.http.get_json(
                f"{API}/v4/base-product/search/",
                params={"page": page, "sort": "popularity", "size": size, "q": query,
                        "source": "next_desktop"},
            )
        except SourceError as exc:
            self._note(exc)
            raise
        results = payload.get("results") or []
        out: list[TorobProduct] = []
        for row in results:
            if not isinstance(row, dict):
                continue
            prk = row.get("random_key") or row.get("prk")
            if not prk:
                continue
            url = _absolute_url(row.get("web_client_absolute_url"))
            out.append(TorobProduct(
                prk=str(prk),
                name1=str(row.get("name1") or ""),
                name2=row.get("name2"),
                price=parse_price(row.get("price")),
                url=url,
            ))
        return out

    def find_best_match(self, title: str, size: int = 24) -> tuple[TorobProduct | None, float]:
        """Search Torob and pick the base product that is genuinely the same item."""
        identity = build_identity(title)
        candidates = self.search_products(title, size=size)
        best: TorobProduct | None = None
        best_score = 0.0
        for cand in candidates:
            text = " ".join(x for x in (cand.name1, cand.name2 or "") if x)
            match = compare_identities(identity, build_identity(text))
            if match.kind == "none":
                continue
            score = match.score + (0.5 if match.kind == "exact" else 0.0)
            if score > best_score:
                best, best_score = cand, score
        if best is not None and best_score < 0.5:
            return None, best_score
        return best, best_score

    def get_details(self, prk: str) -> dict[str, Any]:
        return self.http.get_json(
            f"{API}/v4/base-product/details/",
            params={"prk": prk, "source": "next_desktop"},
        )

    def get_offers(self, prk: str) -> list[MarketOffer]:
        """Every online seller offer for one base product."""
        self._guard()
        try:
            payload = self.http.get_json(
                f"{API}/v4/base-product/sellers/",
                params={"prk": prk, "list_type": "products_info"},
            )
        except SourceError as exc:
            self._note(exc)
            raise
        return self.parse_sellers(payload)

    def parse_sellers(self, payload: dict[str, Any]) -> list[MarketOffer]:
        """Parse a sellers payload into market offers (no network)."""
        results = (payload or {}).get("results") or []
        offers: list[MarketOffer] = []
        for row in results:
            if not isinstance(row, dict):
                continue
            seller = str(row.get("shop_name") or "").strip()
            if not seller:
                continue
            price = parse_price(row.get("price"))
            availability = row.get("availability")
            in_stock = True if availability is None else bool(availability)
            # A price Torob itself marks unreliable is never evidence.
            if row.get("is_price_unreliable"):
                in_stock = False
            offers.append(MarketOffer(
                source=self.name,
                seller=seller,
                price=price or 0,
                is_available=in_stock and bool(price),
                warranty=None,
                shipping_cost=0,
                url=_absolute_url(row.get("web_client_absolute_url")),
                product_title=str(row.get("name1") or ""),
                product_url=None,
            ))
        return [o for o in offers if o.price and o.price > 0]

    def price_chart(self, prk: str) -> dict[str, Any]:
        try:
            return self.http.get_json(
                f"{API}/v4/base-product/price-chart/", params={"prk": prk}
            ) or {}
        except SourceError:
            return {}


def extract_prk(value: str | None) -> str | None:
    """Pull a Torob product UUID out of an id, path or URL."""
    if not value:
        return None
    match = _UUID_RE.search(str(value))
    return match.group(0).lower() if match else None
