"""End-to-end pipeline test: discovery -> matching -> verification -> deal."""

from datetime import datetime, timezone

import pytest

from app.core.pipeline import Pipeline
from app.sources.base import Listing, MarketOffer


class FakeDiscovery:
    """Duck-typed discovery source returning two appliance listings."""

    name = "fake"

    def __init__(self, listings):
        self._listings = listings

    def fetch_listings(self, max_pages=1):
        return list(self._listings)

    def close(self):
        pass


class FakeTorob:
    """Duck-typed verifier returning market offers from five sellers."""

    name = "torob"

    def __init__(self, offers):
        self._offers = offers

    def find_best_match(self, title):
        return type("P", (), {"prk": "x", "name1": title, "name2": None, "price": 0,
                              "url": None})(), 1.0

    def get_offers(self, prk):
        return list(self._offers)

    def close(self):
        pass


def market_prices(count=5, base=10_000_000):
    """Symmetric around `base` so the median is exactly `base`."""
    half = count // 2
    return [
        MarketOffer(source="torob", seller=f"فروشگاه {i}",
                    price=base + (i - half) * 100_000, is_available=True)
        for i in range(count)
    ]


@pytest.fixture()
def pipeline(db):
    return Pipeline(db, adapters={
        "digikala": FakeDiscovery([]),
        "torob": FakeTorob(market_prices()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })


def listing(price=6_000_000, title="یخچال و فریزر سامسونگ مدل RS62R5004M9",
            external_id="100", original=10_000_000):
    return Listing(source="digikala", external_id=external_id, title=title,
                   price=price, original_price=original, is_available=True,
                   seller="دیجیکالا", url="https://example.com/p",
                   image_url="https://example.com/i.jpg")


def test_confirms_a_genuine_40_percent_deal(db):
    notifications = []
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([listing()]),
        "torob": FakeTorob(market_prices()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    }, on_deal=lambda deal, ev: notifications.append((deal, ev)))

    result = pipe.run_source("digikala")

    assert result.discovered == 1
    assert result.confirmed == 1
    assert result.new_products == 1
    deals = db.list_deals(level="confirmed")
    assert len(deals) == 1
    assert deals[0]["discount_pct"] == pytest.approx(38.78)
    assert deals[0]["current_price"] == 6_000_000
    # The reference is now the cheapest credible market offer, not the median.
    assert deals[0]["reference_price"] == pytest.approx(9_800_000)
    assert deals[0]["lowest_price"] == pytest.approx(9_800_000)
    assert len(notifications) == 1
    assert notifications[0][1].level == "confirmed"
    # Prices per site are available for the card and notifications.
    prices = db.source_prices([deals[0]["match_key"]])[deals[0]["match_key"]]
    assert prices["digikala"] == 6_000_000
    assert prices["torob"] == 9_800_000


def test_small_discount_produces_no_deal(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([listing(price=9_800_000)]),
        "torob": FakeTorob(market_prices()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    result = pipe.run_source("digikala")
    assert result.confirmed == 0
    assert result.potential == 0
    assert db.list_deals() == []


def test_insufficient_evidence_downgrades_to_potential(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([listing()]),
        "torob": FakeTorob(market_prices(count=1)),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    result = pipe.run_source("digikala")
    assert result.confirmed == 0
    assert result.potential == 1
    assert db.list_deals(level="confirmed") == []
    assert len(db.list_deals(level="potential")) == 1


def test_rerun_does_not_duplicate_deals(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([listing()]),
        "torob": FakeTorob(market_prices()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    first = pipe.run_source("digikala")
    second = pipe.run_source("digikala")
    assert first.new_products == 1
    assert second.new_products == 0  # already known
    assert len(db.list_deals()) == 1


def test_out_of_scope_listing_is_ignored(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([listing(title="گوشی موبایل اپل iPhone 15")]),
        "torob": FakeTorob(market_prices()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    result = pipe.run_source("digikala")
    assert result.in_scope == 0
    assert db.stats()["products"] == 0


def test_product_is_recorded_with_history(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([listing()]),
        "torob": FakeTorob(market_prices()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    pipe.run_source("digikala")
    products = db.list_products()
    assert len(products) == 1
    assert products[0]["source"] == "digikala"
    assert products[0]["last_price"] == 6_000_000


def test_verifier_failure_does_not_break_the_scan(db):
    class BrokenTorob:
        name = "torob"

        def find_best_match(self, title):
            raise RuntimeError("boom")

        def get_offers(self, prk):
            raise RuntimeError("boom")

    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([listing()]),
        "torob": BrokenTorob(),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    result = pipe.run_source("digikala")
    # No market evidence -> no confirmed deal, but the product is still stored.
    assert result.discovered == 1
    assert db.list_deals(level="confirmed") == []


def test_scan_run_is_recorded(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([listing()]),
        "torob": FakeTorob(market_prices()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    pipe.run_source("digikala")
    last = db.last_scan("digikala")
    assert last is not None
    assert last["status"] == "ok"
    assert last["items_found"] == 1
