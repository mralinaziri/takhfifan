"""Scan pipeline: discovery -> exact matching -> market verification -> deal.

One pass over a source:
  1. pull listings
  2. keep only in-scope appliance products
  3. upsert into the product table (first_seen / last_seen maintained)
  4. for new or price-changed products, collect market evidence
  5. evaluate the deal and persist it
  6. notify (only for genuinely new information)

Verification results are cached per ``match_key`` so the app does not re-query
Torob/Emalls/Technolife for a product it already verified minutes ago.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from app.core.deals import CONFIRMED, POTENTIAL, DealEvaluation, DealThresholds, evaluate
from app.core.matching import (
    ProductIdentity,
    build_identity,
    compare_identities,
    search_query,
)
from app.core.pricing import Offer, ReferencePrice, compute_reference
from app.db import Database
from app.sources.base import (
    Listing,
    MarketOffer,
    SourceError,
)
from app.sources.digikala import ALL_CATEGORIES, DigikalaAdapter, is_sport_category
from app.sources.emalls import EmallsAdapter
from app.sources.technolife import TechnolifeAdapter
from app.sources.torob import TorobAdapter

log = logging.getLogger("takhfifan.pipeline")

VERIFY_CACHE_TTL = 1800.0  # seconds
#: A discovery call (the whole source feed) is retried once on a transient
#: network/DNS failure before the scan is reported as failed.
DISCOVERY_ATTEMPTS = 2
DISCOVERY_RETRY_DELAY = 4.0


def utcnow_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ScanResult:
    source: str
    discovered: int = 0
    in_scope: int = 0
    new_products: int = 0
    skipped: int = 0
    evaluated: int = 0
    confirmed: int = 0
    potential: int = 0
    errors: list[str] = field(default_factory=list)
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source, "discovered": self.discovered, "in_scope": self.in_scope,
            "new_products": self.new_products, "skipped": self.skipped,
            "evaluated": self.evaluated,
            "confirmed": self.confirmed, "potential": self.potential,
            "errors": self.errors, "duration_ms": self.duration_ms,
        }


class Pipeline:
    """Runs monitoring for one or all sources."""

    def __init__(
        self,
        db: Database,
        thresholds: DealThresholds | None = None,
        adapters: dict[str, Any] | None = None,
        on_deal: Callable[[dict[str, Any], DealEvaluation], None] | None = None,
    ):
        self.db = db
        self.thresholds = thresholds or DealThresholds()
        self.on_deal = on_deal
        self.settings: Any = None
        self.adapters = adapters or {}
        if not self.adapters:
            self.adapters = {
                "digikala": DigikalaAdapter(),
                "technolife": TechnolifeAdapter(),
                "torob": TorobAdapter(),
                "emalls": EmallsAdapter(),
            }
        self._verify_cache: dict[str, tuple[float, list[MarketOffer], Any]] = {}
        self._cache_lock = threading.Lock()
        self._scan_started_iso: str | None = None

    # ------------------------------------------------------------------ #
    def close(self) -> None:
        for adapter in self.adapters.values():
            try:
                adapter.close()
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    def run(self, sources: list[str] | None = None, max_pages: int = 2) -> list[ScanResult]:
        results: list[ScanResult] = []
        for name in sources or list(self.adapters.keys()):
            adapter = self.adapters.get(name)
            if adapter is None:
                continue
            results.append(self.run_source(name, max_pages=max_pages))
        return results

    def run_source(self, source: str, max_pages: int = 2) -> ScanResult:
        adapter = self.adapters.get(source)
        result = ScanResult(source=source)
        if adapter is None:
            result.errors.append("منبع ناشناخته")
            return result

        started = time.perf_counter()
        self._scan_started_iso = utcnow_iso()
        scan_id = self.db.start_scan(source)
        try:
            listings = sorted(self._discover_with_retry(adapter, max_pages),
                              key=self._priority)
            result.discovered = len(listings)
            budget = self._evaluation_budget()
            for listing in listings:
                try:
                    if budget is not None and result.in_scope >= budget:
                        break
                    if not self._in_scope(listing):
                        continue
                    if not self._focus_allows(listing):
                        # Focus mode: only sports gear and real Amazing offers.
                        result.skipped += 1
                        continue
                    if self._is_ignored(listing):
                        # The user turned monitoring off for this product: no
                        # verification calls, no price snapshot, no deals.
                        result.skipped += 1
                        continue
                    result.in_scope += 1
                    created = self._ingest(listing)
                    if created:
                        result.new_products += 1
                    if listing.price and listing.is_available:
                        evaluation = self.evaluate_listing(listing)
                        if evaluation:
                            result.evaluated += 1
                            if evaluation.level == CONFIRMED:
                                result.confirmed += 1
                            elif evaluation.level == POTENTIAL:
                                result.potential += 1
                except SourceError as exc:
                    result.errors.append(f"{exc.message_fa}")
                    log.warning("source error on %s: %s", listing.external_id, exc)
                except Exception as exc:  # never let one product kill the scan
                    result.errors.append(str(exc))
                    log.exception("processing failed for %s", listing.external_id)
            status = "ok" if not result.errors else "partial"
            self.db.finish_scan(scan_id, status, result.discovered,
                               "; ".join(result.errors[:3]) or None)
        except SourceError as exc:
            result.errors.append(f"{exc.message_fa} ({exc})")
            self.db.finish_scan(scan_id, "failed", 0, str(exc))
            self.db.add_log("error", f"پایش {source} ناموفق: {exc}", source)
        except Exception as exc:
            result.errors.append(str(exc))
            self.db.finish_scan(scan_id, "failed", 0, str(exc))
            self.db.add_log("error", f"خطای داخلی پایش {source}: {exc}", source)
            log.exception("scan %s failed", source)
        finally:
            result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result

    # ------------------------------------------------------------------ #
    def _discover_with_retry(self, adapter: Any, max_pages: int) -> list[Listing]:
        """Retry a failed discovery once when the failure looks transient.

        The recurring «Could not resolve host: api.digikala.com» DNS error is
        usually gone seconds later; failing the whole scan on the first answer
        left long gaps in monitoring.
        """
        last_error: SourceError | None = None
        for attempt in range(DISCOVERY_ATTEMPTS):
            try:
                return self._discover(adapter, max_pages)
            except SourceError as exc:
                last_error = exc
                if not exc.is_retryable or attempt >= DISCOVERY_ATTEMPTS - 1:
                    raise
                log.warning("discovery of %s failed (%s); retrying", adapter.name, exc)
                time.sleep(DISCOVERY_RETRY_DELAY * (attempt + 1))
        assert last_error is not None
        raise last_error

    # ------------------------------------------------------------------ #
    def _discover(self, adapter: Any, max_pages: int) -> list[Listing]:
        if isinstance(adapter, DigikalaAdapter):
            out = adapter.fetch_amazing_deals(max_pages=max_pages)
            for spec in ALL_CATEGORIES:
                try:
                    out.extend(adapter.fetch_category(spec, max_pages=1))
                except SourceError as exc:
                    log.warning("digikala category %s failed: %s", spec.slug, exc)
            return out
        if isinstance(adapter, TechnolifeAdapter):
            out = adapter.fetch_deals(max_pages=max_pages)
            for cat in adapter.discover_appliance_categories():
                try:
                    out.extend(adapter.fetch_category(cat.url, max_pages=1))
                except SourceError as exc:
                    log.warning("technolife category %s failed: %s", cat.url, exc)
            return out

        # Generic / test-double discovery source.
        fetch = getattr(adapter, "fetch_listings", None)
        if callable(fetch):
            return list(fetch(max_pages))
        return []

    # ------------------------------------------------------------------ #
    def _in_scope(self, listing: Listing) -> bool:
        from app.core.matching import is_excluded

        if not listing.title or is_excluded(listing.title):
            return False
        if listing.price is not None and listing.price <= 0:
            return False
        return True

    def _focus_allows(self, listing: Listing) -> bool:
        """Optional focus mode: sports gear + Amazing offers only.

        Off by default: it is an optional preference for users who only care about
        sports gear and Amazing offers.
        """
        if self.settings is None or not self.settings.get("focus_sports", False):
            return True
        return (is_sport_category(listing.category)
                or bool(listing.specs.get("is_incredible")))

    @staticmethod
    def _priority(listing: Listing) -> int:
        """Amazing offers first, then sports, then ordinary category items.

        The Amazing («شگفت‌انگیز») section is usually the most interesting one, so
        with a limited evaluation budget its items are never pushed out by the
        sports backlog.
        """
        if listing.specs.get("is_incredible"):
            return 0
        if is_sport_category(listing.category):
            return 1
        return 2

    def _evaluation_budget(self) -> int | None:
        """How many products one scan may verify (None = no limit)."""
        if self.settings is None:
            return None
        try:
            value = int(self.settings.get("max_evaluations", 60))
        except (TypeError, ValueError):
            return 60
        return value if value > 0 else None

    def _is_ignored(self, listing: Listing) -> bool:
        """Has the user switched monitoring off for this product?"""
        try:
            existing = self.db.find_product_by_external(listing.source, listing.external_id)
        except Exception:  # pragma: no cover - never let a lookup stop a scan
            return False
        if not existing:
            return False
        return not bool(existing.get("watched", 1))

    def _ingest(self, listing: Listing) -> bool:
        """Insert/update the product. Returns True when it is brand new."""
        identity = build_identity(listing.title)
        existing = self.db.find_products_by_match_key(identity.match_key())
        is_new = not existing
        product_id = self.db.upsert_product({
            "source": listing.source,
            "external_id": listing.external_id,
            "match_key": identity.match_key(),
            "title": listing.title,
            "brand": identity.brand,
            "model": " ".join(sorted(identity.model_tokens)) or None,
            "category": listing.category or identity.category,
            "url": listing.url,
            "image_url": listing.image_url,
        })
        if listing.specs:
            self.db.set_specs(product_id, listing.specs)
        if listing.price:
            self.db.snapshot_price(product_id, listing.source, listing.price)
        listing.__dict__["_product_id"] = product_id
        listing.__dict__["_identity"] = identity
        return is_new

    # ------------------------------------------------------------------ #
    def evaluate_listing(self, listing: Listing) -> DealEvaluation | None:
        identity: ProductIdentity = listing.__dict__.get("_identity") or build_identity(listing.title)
        product_id: int = listing.__dict__.setdefault(
            "_product_id", self._lookup_product_id(listing)
        )
        if product_id is None:
            return None

        # Comparison sites index brand + model; a generic title has nothing to
        # match, so three network calls would only waste the scan budget.
        if not identity.brand and not identity.model_tokens:
            return None

        seller = listing.seller or "فروشنده اصلی"
        evidence, evidence_match, reference = self._market_evidence(listing.title, exclude=seller)
        # Keep the evidence so the per-site price breakdown survives the scan.
        self._persist_offers(product_id, evidence)

        historical = self.db.historical_market_median(
            identity.match_key(), before=self._scan_started_iso
        )
        thresholds = self._current_thresholds()
        evaluation = evaluate(
            match=evidence_match,
            current_price=listing.price,
            seller=seller,
            is_available=listing.is_available,
            reference=reference,
            thresholds=thresholds,
            historical_median=historical,
            claimed_original=listing.original_price,
        )
        evaluation.reason_fa = evaluation.reason_fa or ""

        self._persist_deal(product_id, listing, evaluation, identity)
        return evaluation

    def _lookup_product_id(self, listing: Listing) -> int | None:
        identity = build_identity(listing.title)
        rows = self.db.find_products_by_match_key(identity.match_key())
        for row in rows:
            if row["source"] == listing.source and row["external_id"] == listing.external_id:
                return int(row["id"])
        return None

    def _market_evidence(
        self, title: str, exclude: str | None = None
    ) -> tuple[list[MarketOffer], Any, ReferencePrice]:
        """Collect comparable offers from every verifier, then build a reference."""
        identity = build_identity(title)
        key = identity.match_key()
        now = time.monotonic()

        with self._cache_lock:
            cached = self._verify_cache.get(key)
            if cached and now - cached[0] < VERIFY_CACHE_TTL:
                _, offers, _match = cached
                return offers, _match, self._reference(offers, exclude)

        offers, best_match = self._collect_from_verifiers(identity, title)

        with self._cache_lock:
            self._verify_cache[key] = (time.monotonic(), offers, best_match)

        return offers, best_match, self._reference(offers, exclude)

    def _collect_from_verifiers(self, identity: ProductIdentity, title: str):
        offers: list[MarketOffer] = []
        best_match = None
        # Comparison sites index brand + model, not the full marketing title.
        query = search_query(title)

        # Torob (or any verifier exposing find_best_match/get_offers).
        torob = self.adapters.get("torob")
        if hasattr(torob, "find_best_match"):
            try:
                found = torob.find_best_match(query)
                product = found[0] if isinstance(found, tuple) else found
                if product:
                    rows = torob.get_offers(product.prk)
                    offers.extend(rows)
                    match = compare_identities(identity, build_identity(
                        " ".join(x for x in (product.name1, product.name2 or "") if x)))
                    if best_match is None or match.score > best_match.score:
                        best_match = match
            except SourceError as exc:
                if exc.kind == SourceError.DISABLED:
                    # Guard cooldown: every remaining product of the scan would
                    # repeat the same line, so keep it quiet.
                    log.debug("torob paused: %s", exc)
                else:
                    log.warning("torob verification failed: %s", exc)
            except Exception as exc:  # pragma: no cover
                log.warning("torob unexpected: %s", exc)

        emalls = self.adapters.get("emalls")
        if hasattr(emalls, "search_offers"):
            try:
                # Only offers for the *same* product may become price evidence.
                for offer in emalls.search_offers(query):
                    offer_match = compare_identities(identity, build_identity(offer.product_title))
                    if not _is_strong(offer_match):
                        continue
                    offers.append(offer)
                    if best_match is None or offer_match.score > best_match.score:
                        best_match = offer_match
            except SourceError as exc:
                log.info("emalls unavailable: %s", exc)
            except Exception as exc:  # pragma: no cover
                log.warning("emalls unexpected: %s", exc)

        # Technolife as an independent market-evidence source.
        technolife = self.adapters.get("technolife")
        if hasattr(technolife, "fetch_offers"):
            try:
                matches = technolife.search(query, max_pages=1)
                for candidate in matches[:3]:
                    match = compare_identities(identity, build_identity(candidate.title))
                    if not _is_strong(match):
                        continue
                    offers.extend(technolife.fetch_offers(candidate.external_id))
                    if best_match is None or match.score > best_match.score:
                        best_match = match
                    break
            except SourceError as exc:
                log.info("technolife verification unavailable: %s", exc)
            except Exception as exc:  # pragma: no cover
                log.warning("technolife unexpected: %s", exc)

        if best_match is None:
            best_match = compare_identities(identity, identity)
        return offers, best_match

    def _current_thresholds(self) -> DealThresholds:
        """Thresholds in force right now — live settings win over the defaults."""
        if self.settings is not None:
            try:
                return self.settings.thresholds
            except Exception:  # pragma: no cover - settings must never break a scan
                pass
        return self.thresholds

    def _reference(self, offers: list[MarketOffer], exclude: str | None) -> ReferencePrice:
        priced = [
            Offer(
                seller=o.seller, price=o.price, is_available=o.is_available,
                warranty=o.warranty, shipping_cost=o.shipping_cost,
                url=o.url, observed_at=o.observed_at, source=o.source,
            )
            for o in offers
        ]
        blocklist = set(BLOCKED_DEFAULT)
        # Sellers the operator blacklisted in the settings page must be ignored
        # as market evidence, exactly like the built-in placeholder names.
        try:
            blocklist.update(self.db.blocked_sellers())
        except Exception:  # pragma: no cover - never break pricing on a lookup
            log.exception("reading the seller blocklist failed")
        # The user's «حداقل فروشنده برای تأیید» setting must decide sufficiency;
        # a hard-coded 3 here silently ignored that setting.
        thresholds = self._current_thresholds()
        return compute_reference(priced, min_sellers=thresholds.min_sellers,
                                 min_offers=thresholds.min_offers,
                                 exclude_sellers={exclude} if exclude else None,
                                 blocklist=blocklist)

    def _persist_offers(self, product_id: int, offers: list[MarketOffer]) -> None:
        """Store market evidence so prices per site are queryable later."""
        rows: list[dict[str, Any]] = []
        for off in offers:
            seller = (off.seller or "").strip()
            price = int(off.price or 0)
            if not seller or price <= 0:
                continue
            digest = hashlib.sha1(
                f"{product_id}|{off.source}|{seller.casefold()}|{price}"
                f"|{1 if off.is_available else 0}".encode("utf-8")
            ).hexdigest()
            observed = off.observed_at
            rows.append({
                "source": off.source or "",
                "seller": seller,
                "price": price,
                "shipping_cost": int(off.shipping_cost or 0),
                "is_available": bool(off.is_available),
                "warranty": off.warranty,
                "url": off.url,
                "observed_at": (observed.isoformat(timespec="seconds")
                                if hasattr(observed, "isoformat") else observed),
                "offer_hash": digest,
            })
        if rows:
            self.db.add_offers(product_id, rows)

    # ------------------------------------------------------------------ #
    def _persist_deal(self, product_id: int, listing: Listing,
                      evaluation: DealEvaluation, identity: ProductIdentity) -> None:
        if not evaluation.is_deal:
            return
        key = identity.match_key()
        fingerprint = f"{key}|{evaluation.level}|{listing.price}"
        by_source = self.db.source_prices([key]).get(key, {})
        deal = {
            "product_id": product_id,
            "level": evaluation.level,
            "discount_pct": evaluation.discount,
            "current_price": listing.price,
            "reference_price": evaluation.reference.reference_value,
            "lowest_price": evaluation.reference.lowest,
            "seller": evaluation.seller,
            "evidence_count": evaluation.evidence_count,
            "reason_fa": evaluation.reason_fa,
            "reasons": json.dumps(evaluation.reasons, ensure_ascii=False),
            "match_kind": evaluation.match.kind,
            "fingerprint": fingerprint,
        }
        deal_id, is_new = self.db.save_deal(deal)
        if is_new and self.on_deal is not None:
            self.on_deal(
                {
                    "deal_id": deal_id,
                    "product_id": product_id,
                    "title": listing.title,
                    "url": listing.url,
                    "image_url": listing.image_url,
                    "source": listing.source,
                    "category": listing.category,
                    "current_price": listing.price,
                    "original_price": listing.original_price,
                    "source_prices": by_source,
                    **deal,
                },
                evaluation,
            )


def _is_strong(match: Any) -> bool:
    """Is this candidate really the same product?

    An exact model match is accepted. A weaker match is accepted only when it is
    backed by brand *and* capacity (score >= 0.4) — a bare brand match (0.3) or
    "insufficient identity" (0.1) must never become price evidence, because that
    is how an unrelated cheap listing turns into a fake 70% discount.
    """
    if match is None:
        return False
    if getattr(match, "kind", "none") == "exact":
        return True
    return getattr(match, "kind", "none") == "uncertain" and match.score >= 0.4


# Sellers that must never count as market evidence (placeholder / scam shops).
BLOCKED_DEFAULT: set[str] = {
    "تست", "test", "فروشگاه تست", "نامشخص", "unknown",
}
