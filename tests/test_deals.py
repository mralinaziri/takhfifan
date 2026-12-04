"""Two-level deal classification."""

from datetime import datetime, timezone

import pytest

from app.core.deals import CONFIRMED, NONE, POTENTIAL, DealThresholds, evaluate
from app.core.matching import MatchResult
from app.core.pricing import Offer, ReferencePrice, compute_reference


def ref(count=4, median=10_000_000, lowest=None):
    return ReferencePrice(median=median,
                          lowest=median if lowest is None else lowest,
                          highest=median + 1_000_000, count=count,
                          is_sufficient=count >= 2, used_prices=[median] * count,
                          sellers=[f"s{i}" for i in range(count)])


EXACT = MatchResult("exact", 1.0, "model_match")
UNCERTAIN = MatchResult("uncertain", 0.4, "partial_model_match")


def test_confirmed_when_exact_and_sufficient_and_30_percent():
    ev = evaluate(EXACT, 6_000_000, "فروشگاه معتبر", True, ref(5))
    assert ev.level == CONFIRMED
    assert ev.discount == pytest.approx(40.0)


def test_exact_at_exactly_30_percent_is_confirmed():
    ev = evaluate(EXACT, 7_000_000, "فروشگاه", True, ref(5))
    assert ev.discount == pytest.approx(30.0)
    assert ev.level == CONFIRMED


def test_big_discount_but_insufficient_evidence_is_potential():
    ev = evaluate(EXACT, 6_000_000, "فروشگاه", True, ref(count=1))
    assert ev.level == POTENTIAL
    assert "insufficient_evidence" in ev.reasons


def test_uncertain_match_never_confirmed():
    ev = evaluate(UNCERTAIN, 6_000_000, "فروشگاه", True, ref(5))
    assert ev.level == POTENTIAL


def test_low_discount_is_none():
    ev = evaluate(EXACT, 9_500_000, "فروشگاه", True, ref(5))
    assert ev.level == NONE
    assert ev.discount == pytest.approx(5.0)


def test_borderline_discount_is_potential():
    ev = evaluate(EXACT, 8_000_000, "فروشگاه", True, ref(5))
    assert ev.level == POTENTIAL


def test_unavailable_product_is_none():
    ev = evaluate(EXACT, 6_000_000, "فروشگاه", False, ref(5))
    assert ev.level == NONE


def test_blocked_seller_is_none():
    ev = evaluate(EXACT, 6_000_000, "فروشگاه", True, ref(5), seller_blocked=True)
    assert ev.level == NONE
    assert "seller_blocked" in ev.reasons


def test_inflated_claimed_price_never_raises_the_reference():
    # Market lowest is 9M; an inflated claim of 25M must not become the benchmark.
    ev = evaluate(EXACT, 6_000_000, "فروشگاه", True, ref(5, lowest=9_000_000),
                  historical_median=20_000_000, claimed_original=25_000_000)
    assert "inflated_claim" in ev.reasons
    assert ev.discount == pytest.approx(33.33)


def test_benchmark_is_the_lowest_market_price():
    # 6M against the cheapest credible offer (9M) -> 33.33%, not against median 10M.
    ev = evaluate(EXACT, 6_000_000, "فروشگاه", True, ref(5, lowest=9_000_000))
    assert ev.discount == pytest.approx(33.33)


def test_no_reference_with_history_drop_is_potential():
    empty = ReferencePrice()
    ev = evaluate(EXACT, 5_000_000, "فروشگاه", True, empty, historical_median=10_000_000)
    assert ev.level == POTENTIAL


def test_no_reference_no_history_is_none():
    empty = ReferencePrice()
    ev = evaluate(EXACT, 5_000_000, "فروشگاه", True, empty)
    assert ev.level == NONE


def test_none_match_kind_is_none():
    none_match = MatchResult("none", 0.0, "brand_mismatch")
    ev = evaluate(none_match, 6_000_000, "فروشگاه", True, ref(5))
    assert ev.level == NONE


def test_thresholds_are_configurable():
    th = DealThresholds(confirmed_discount=50.0, min_sellers=3, min_offers=2)
    ev = evaluate(EXACT, 6_000_000, "فروشگاه", True, ref(5), thresholds=th)
    assert ev.level == POTENTIAL  # 40% is below a 50% threshold


def test_reason_fa_is_persian():
    ev = evaluate(EXACT, 6_000_000, "فروشگاه", True, ref(5))
    assert ev.reason_fa
    assert any("\u0600" <= ch <= "\u06FF" for ch in ev.reason_fa)
