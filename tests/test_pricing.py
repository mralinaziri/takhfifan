"""Reference price calculation and offer filtering."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.pricing import (
    Offer,
    claimed_price_is_inflated,
    compute_reference,
    discount_pct,
    is_unrealistic,
    reference_from_sources,
    reject_outliers,
)


def offer(price, seller="فروشگاه", **kw):
    return Offer(seller=seller, price=price, observed_at=datetime.now(timezone.utc), **kw)


# --------------------------------------------------------------------------- #
def test_discount_formula_matches_spec():
    # market 10,000,000 -> deal 6,000,000 == 40%
    assert discount_pct(6_000_000, 10_000_000) == pytest.approx(40.0)
    assert discount_pct(10_000_000, 10_000_000) == pytest.approx(0.0)
    assert discount_pct(None, 10) is None
    assert discount_pct(10, 0) is None


def test_median_reference_and_lowest():
    offers = [offer(10_000_000, "a"), offer(10_500_000, "b"), offer(9_800_000, "c")]
    ref = compute_reference(offers, min_sellers=3, min_offers=2)
    assert ref.median == 10_000_000
    assert ref.lowest == 9_800_000
    assert ref.is_sufficient is True
    assert ref.count == 3


def test_insufficient_sellers_is_flagged():
    offers = [offer(10_000_000, "a"), offer(10_200_000, "a")]
    ref = compute_reference(offers, min_sellers=3, min_offers=2)
    assert ref.is_sufficient is False
    assert ref.median is not None


def test_reference_benchmark_is_the_lowest_offer():
    offers = [offer(10_000_000, "a"), offer(10_500_000, "b"), offer(9_800_000, "c")]
    ref = compute_reference(offers)
    assert ref.median == 10_000_000
    assert ref.reference_value == 9_800_000


def test_reference_groups_prices_by_site():
    offers = [
        offer(10_000_000, "a", source="torob"),
        offer(10_500_000, "b", source="technolife"),
        offer(9_800_000, "c", source="torob"),
    ]
    ref = compute_reference(offers)
    assert ref.by_source == {"torob": 9_800_000, "technolife": 10_500_000}


def test_live_reference_ignores_the_products_own_site():
    prices = {"digikala": 6_000_000, "torob": 9_800_000, "technolife": 10_500_000}
    assert reference_from_sources(prices, "digikala") == 9_800_000
    # A product is never the only proof of its own discount.
    assert reference_from_sources({"digikala": 6_000_000}, "digikala") == 6_000_000
    assert reference_from_sources({}, "digikala") is None


def test_unavailable_offers_are_dropped():
    offers = [offer(10_000_000, "a", is_available=False),
              offer(10_500_000, "b"), offer(9_800_000, "c")]
    ref = compute_reference(offers)
    assert ref.count == 2
    assert ref.dropped.get("unavailable") == 1


def test_blocked_seller_is_dropped():
    offers = [offer(1_000_000, "فروشگاه کلاهبردار"),
              offer(10_500_000, "b"), offer(9_800_000, "c")]
    ref = compute_reference(offers, blocklist={"فروشگاه کلاهبردار"})
    assert ref.count == 2
    assert ref.dropped.get("blocked_seller") == 1


def test_duplicate_seller_price_is_dropped():
    offers = [offer(10_000_000, "a"), offer(10_000_000, "a"),
              offer(9_900_000, "b")]
    ref = compute_reference(offers)
    assert ref.count == 2
    assert ref.dropped.get("duplicate") == 1


def test_stale_offers_are_dropped():
    old = Offer(seller="a", price=10_000_000,
                observed_at=datetime.now(timezone.utc) - timedelta(hours=100))
    offers = [old, offer(10_500_000, "b"), offer(9_800_000, "c")]
    ref = compute_reference(offers)
    assert ref.count == 2
    assert ref.dropped.get("stale") == 1


def test_outlier_prices_are_rejected():
    offers = [offer(10_000_000, "a"), offer(10_200_000, "b"),
              offer(9_900_000, "c"), offer(500_000, "d")]
    ref = compute_reference(offers)
    assert ref.count == 3
    assert 500_000 not in ref.used_prices


def test_current_deal_seller_can_be_excluded():
    offers = [offer(6_000_000, "دیجیکالا"), offer(10_500_000, "b"),
              offer(9_800_000, "c")]
    ref = compute_reference(offers, exclude_sellers={"دیجیکالا"})
    assert ref.median == 10_150_000


# --------------------------------------------------------------------------- #
def test_inflated_claimed_price_is_detected():
    # claimed original 12,000,000 while our history says 10,000,000 -> inflated
    assert claimed_price_is_inflated(12_000_000, 10_000_000) is True
    assert claimed_price_is_inflated(10_500_000, 10_000_000) is False
    assert claimed_price_is_inflated(None, 10_000_000) is False


def test_unrealistic_price_detection():
    assert is_unrealistic(500_000, 10_000_000) is True
    assert is_unrealistic(6_000_000, 10_000_000) is False


def test_empty_reference():
    ref = compute_reference([])
    assert ref.is_empty
    assert ref.is_sufficient is False
    assert ref.median is None
