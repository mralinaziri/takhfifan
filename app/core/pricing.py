"""Market reference price calculation.

The retailer's claimed "original price" is never trusted as proof of a discount.
Instead we build a reference from independently observed offers, filter garbage,
and take the median of what survives.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import median


@dataclass
class Offer:
    """One seller's offer for a product."""

    seller: str
    price: int
    is_available: bool = True
    warranty: str | None = None
    shipping_cost: int = 0
    url: str | None = None
    observed_at: datetime | None = None
    source: str = ""
    is_unreliable: bool = False

    @property
    def landed_price(self) -> int:
        """Price the buyer actually pays, including shipping when known."""
        return int(self.price + (self.shipping_cost or 0))


@dataclass
class ReferencePrice:
    median: int | None = None
    lowest: int | None = None
    highest: int | None = None
    count: int = 0
    is_sufficient: bool = False
    used_prices: list[int] = field(default_factory=list)
    dropped: dict[str, int] = field(default_factory=dict)
    sellers: list[str] = field(default_factory=list)
    #: Cheapest credible price per source (digikala / technolife / torob …).
    by_source: dict[str, int] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return self.count == 0

    @property
    def reference_value(self) -> int | None:
        """The benchmark a product must beat: the cheapest market offer.

        The median stays available for reporting, but a discount is only real
        when the product is cheaper than the cheapest verified competitor.
        """
        return self.lowest if self.lowest is not None else self.median


def _drop(dropped: dict[str, int], reason: str) -> None:
    dropped[reason] = dropped.get(reason, 0) + 1


def filter_offers(
    offers: list[Offer],
    blocklist: set[str] | None = None,
    now: datetime | None = None,
    max_age_hours: int = 72,
    exclude_sellers: set[str] | None = None,
) -> tuple[list[Offer], dict[str, int]]:
    """Keep only credible, available, fresh, de-duplicated offers."""
    blocklist = {s.casefold() for s in (blocklist or set())}
    exclude = {s.casefold() for s in (exclude_sellers or set())}
    now = now or datetime.now(timezone.utc)
    dropped: dict[str, int] = {}
    kept: list[Offer] = []
    seen: set[tuple[str, int]] = set()

    for off in offers:
        seller = (off.seller or "").strip()
        key = seller.casefold()

        if not seller:
            _drop(dropped, "no_seller")
            continue
        if key in blocklist:
            _drop(dropped, "blocked_seller")
            continue
        if exclude and key in exclude:
            _drop(dropped, "excluded_seller")
            continue
        if not off.is_available:
            _drop(dropped, "unavailable")
            continue
        if off.is_unreliable:
            _drop(dropped, "unreliable")
            continue
        if off.price is None or off.price <= 0:
            _drop(dropped, "invalid_price")
            continue
        if off.observed_at is not None:
            if now - off.observed_at > timedelta(hours=max_age_hours):
                _drop(dropped, "stale")
                continue
        sig = (key, int(off.landed_price))
        if sig in seen:
            _drop(dropped, "duplicate")
            continue
        seen.add(sig)
        kept.append(off)

    return kept, dropped


def reject_outliers(offers: list[Offer], dropped: dict[str, int] | None = None) -> list[Offer]:
    """Drop prices far from the median: fake listings, different capacities, typos."""
    if len(offers) < 3:
        return offers
    prices = [o.landed_price for o in offers]
    med = median(prices)
    if med <= 0:
        return offers
    out: list[Offer] = []
    for off in offers:
        p = off.landed_price
        if p < 0.35 * med:
            if dropped is not None:
                _drop(dropped, "unrealistically_low")
            continue
        if p > 3.0 * med:
            if dropped is not None:
                _drop(dropped, "unrealistically_high")
            continue
        out.append(off)
    return out


def compute_reference(
    offers: list[Offer],
    min_sellers: int = 3,
    min_offers: int = 2,
    blocklist: set[str] | None = None,
    now: datetime | None = None,
    exclude_sellers: set[str] | None = None,
) -> ReferencePrice:
    """Median of valid comparable offers + lowest verified market price."""
    kept, dropped = filter_offers(offers, blocklist=blocklist, now=now,
                                  exclude_sellers=exclude_sellers)
    kept = reject_outliers(kept, dropped)

    if not kept:
        return ReferencePrice(count=0, is_sufficient=False, dropped=dropped)

    prices = [o.landed_price for o in kept]
    sellers = sorted({o.seller for o in kept})
    by_source: dict[str, int] = {}
    for off in kept:
        key = (off.source or "").strip().lower()
        if not key:
            continue
        by_source[key] = min(by_source.get(key, off.landed_price), off.landed_price)
    ref = ReferencePrice(
        median=int(median(prices)),
        lowest=int(min(prices)),
        highest=int(max(prices)),
        count=len(kept),
        used_prices=sorted(prices),
        dropped=dropped,
        sellers=sellers,
        by_source=by_source,
    )
    ref.is_sufficient = len(kept) >= min_offers and len(sellers) >= min_sellers
    return ref


def reference_from_sources(
    prices: dict[str, int] | None,
    own_source: str | None = None,
) -> int | None:
    """Cheapest price among the *other* sources, for a live market reference.

    A product can never prove its own discount; when only its own source has a
    price, that price is the last resort so the screen is not left empty.
    """
    clean = {k: int(v) for k, v in (prices or {}).items() if v}
    others = [p for source, p in clean.items() if source != own_source]
    if others:
        return min(others)
    return min(clean.values()) if clean else None


def discount_pct(current_price: float | None, reference_price: float | None) -> float | None:
    """(1 - current / reference) * 100. None when undefined."""
    if current_price is None or reference_price is None or reference_price <= 0:
        return None
    return round((1.0 - (float(current_price) / float(reference_price))) * 100.0, 2)


def claimed_price_is_inflated(
    claimed_original: float | None,
    historical_median: float | None,
    tolerance: float = 0.15,
) -> bool:
    """True when the retailer's 'original' price sits above our own history.

    This is the pre-campaign price-hike pattern: raise the list price, then
    advertise a big discount from the inflated number.
    """
    if not claimed_original or not historical_median or historical_median <= 0:
        return False
    return float(claimed_original) > float(historical_median) * (1.0 + tolerance)


def is_unrealistic(price: float | None, reference: float | None) -> bool:
    """A price far below the market is evidence of an error, not a bargain."""
    if price is None or reference in (None, 0):
        return True
    ratio = float(price) / float(reference)
    return ratio < 0.15 or ratio > 5.0
