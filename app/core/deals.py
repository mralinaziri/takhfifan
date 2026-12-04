"""Two-level deal classification.

Level 1 (confirmed) is only ever granted with an exact product match, enough
independent market evidence, a credible available seller, and a discount at or
above the threshold. Everything promising but not fully proven becomes Level 2
(potential) — an unverified opportunity is never presented as confirmed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.matching import MatchResult
from app.core.pricing import (
    ReferencePrice,
    claimed_price_is_inflated,
    discount_pct,
    is_unrealistic,
)

CONFIRMED = "confirmed"
POTENTIAL = "potential"
NONE = "none"

LEVEL_LABEL_FA = {CONFIRMED: "تخفیف تأییدشده", POTENTIAL: "نیازمند بررسی", NONE: "بدون تخفیف"}


@dataclass(frozen=True)
class DealThresholds:
    confirmed_discount: float = 30.0
    potential_discount: float = 15.0
    min_sellers: int = 3
    min_offers: int = 2
    historical_drop_ratio: float = 0.60


@dataclass
class DealEvaluation:
    level: str
    discount: float | None
    reference: ReferencePrice
    match: MatchResult
    reasons: list[str] = field(default_factory=list)
    reason_fa: str = ""
    evidence_count: int = 0
    seller: str = ""
    current_price: int | None = None

    @property
    def is_confirmed(self) -> bool:
        return self.level == CONFIRMED

    @property
    def is_deal(self) -> bool:
        return self.level in (CONFIRMED, POTENTIAL)


_REASON_FA = {
    "exact_match": "تطبیق دقیق مدل تأیید شد",
    "uncertain_match": "تطبیق مدل کامل نیست",
    "insufficient_evidence": "تعداد فروشنده‌های قابل استناد کافی نیست",
    "low_discount": "درصد تخفیف به آستانه نرسیده است",
    "inflated_claim": "قیمت اصلی ادعایی بالاتر از میانگین تاریخی است",
    "historical_drop": "قیمت از میانگین تاریخی پایین‌تر است",
    "unrealistic": "قیمت غیرقابل باور یا نامعتبر است",
    "seller_blocked": "فروشنده در فهرست غیرقابل اعتماد است",
    "unavailable": "کالا موجود نیست",
    "no_reference": "قیمت مرجع بازار در دسترس نیست",
    "confirmed": "همه شروط تخفیف واقعی برقرار است",
}


def explain(reasons: list[str]) -> str:
    seen: list[str] = []
    for r in reasons:
        text = _REASON_FA.get(r, r)
        if text not in seen:
            seen.append(text)
    return "؛ ".join(seen) if seen else "—"


def evaluate(
    match: MatchResult,
    current_price: int | None,
    seller: str,
    is_available: bool,
    reference: ReferencePrice,
    thresholds: DealThresholds | None = None,
    historical_median: float | None = None,
    claimed_original: float | None = None,
    seller_blocked: bool = False,
) -> DealEvaluation:
    """Decide confirmed / potential / none for one product."""
    th = thresholds or DealThresholds()
    reasons: list[str] = []

    if match.kind == "exact":
        reasons.append("exact_match")
    elif match.kind == "uncertain":
        reasons.append("uncertain_match")
    else:
        return _none(reference, match, seller, current_price, ["uncertain_match"])

    if seller_blocked:
        return _none(reference, match, seller, current_price, ["seller_blocked"])
    if not is_available:
        return _none(reference, match, seller, current_price, ["unavailable"])
    if current_price is None or current_price <= 0:
        return _none(reference, match, seller, current_price, ["unrealistic"])

    if reference.is_empty or not reference.reference_value:
        reasons.append("no_reference")
        # No market evidence at all: only worth surfacing if history says it is cheap.
        if historical_median and current_price < historical_median * th.historical_drop_ratio:
            reasons.append("historical_drop")
            return _result(POTENTIAL, None, reference, match, reasons, seller, current_price, 0)
        return _result(NONE, None, reference, match, reasons, seller, current_price, 0)

    # The benchmark is the cheapest verified market offer, never the median and
    # never the retailer's claimed "original" price.
    ref_value = float(reference.reference_value)

    # The claimed original is only used as evidence of a fake campaign; it can
    # never raise or lower the independent market reference.
    if claimed_original and claimed_price_is_inflated(claimed_original, historical_median):
        reasons.append("inflated_claim")

    if is_unrealistic(current_price, ref_value):
        reasons.append("unrealistic")
        return _none(reference, match, seller, current_price, reasons)

    disc = discount_pct(current_price, ref_value)
    evidence_ok = reference.is_sufficient
    if not evidence_ok:
        reasons.append("insufficient_evidence")

    qualifies = disc is not None and disc >= th.confirmed_discount
    borderline = disc is not None and th.potential_discount <= disc < th.confirmed_discount

    if historical_median and current_price < historical_median * th.historical_drop_ratio:
        reasons.append("historical_drop")

    if qualifies and match.kind == "exact" and evidence_ok:
        reasons.append("confirmed")
        return _result(CONFIRMED, disc, reference, match, reasons, seller,
                       current_price, reference.count)

    if qualifies:
        # Discount is big but something is unproven -> potential, never confirmed.
        return _result(POTENTIAL, disc, reference, match, reasons, seller,
                       current_price, reference.count)

    if borderline and evidence_ok and match.kind == "exact":
        reasons.append("low_discount")
        return _result(POTENTIAL, disc, reference, match, reasons, seller,
                       current_price, reference.count)

    if "historical_drop" in reasons:
        return _result(POTENTIAL, disc, reference, match, reasons, seller,
                       current_price, reference.count)

    reasons.append("low_discount")
    return _result(NONE, disc, reference, match, reasons, seller, current_price,
                   reference.count)


def _result(level, disc, reference, match, reasons, seller, price, evidence) -> DealEvaluation:
    return DealEvaluation(
        level=level,
        discount=disc,
        reference=reference,
        match=match,
        reasons=reasons,
        reason_fa=explain(reasons),
        evidence_count=evidence,
        seller=seller,
        current_price=price,
    )


def _none(reference, match, seller, price, reasons) -> DealEvaluation:
    return DealEvaluation(
        level=NONE,
        discount=None,
        reference=reference,
        match=match,
        reasons=reasons,
        reason_fa=explain(reasons),
        evidence_count=0,
        seller=seller,
        current_price=price,
    )
