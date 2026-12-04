"""Per-product monitoring switch («پایش شود / نشود»).

Turning a product off must stop real work — no verification requests, no price
snapshot, no new deals — and its existing deals must disappear from the lists.
"""

import pytest

from app.core.pipeline import Pipeline
from app.sources.base import Listing, MarketOffer


class FakeDiscovery:
    name = "fake"

    def __init__(self, listings):
        self._listings = listings

    def fetch_listings(self, max_pages=1):
        return list(self._listings)

    def close(self):
        pass


class CountingTorob:
    """Verifier that records how many times it was asked to match."""

    name = "torob"

    def __init__(self, offers):
        self._offers = offers
        self.calls = 0

    def find_best_match(self, title):
        self.calls += 1
        return type("P", (), {"prk": "x", "name1": title, "name2": None,
                              "price": 0, "url": None})(), 1.0

    def get_offers(self, prk):
        return list(self._offers)

    def close(self):
        pass


def _product(external_id="100", title="یخچال و فریزر سامسونگ مدل RS62R5004M9"):
    return {
        "source": "digikala", "external_id": external_id,
        "match_key": "samsung-rs62", "title": title, "brand": "samsung",
        "model": "RS62", "category": "refrigerator",
        "url": "https://example.com/p", "image_url": None,
    }


def _listing(external_id="100", price=6_000_000):
    return Listing(
        source="digikala", external_id=external_id,
        title="یخچال و فریزر سامسونگ مدل RS62R5004M9",
        price=price, original_price=10_000_000, is_available=True,
        seller="دیجی‌کالا", url="https://example.com/p",
    )


def _offers(base=10_000_000, count=5):
    half = count // 2
    return [
        MarketOffer(source="torob", seller=f"فروشگاه {i}",
                    price=base + (i - half) * 100_000, is_available=True)
        for i in range(count)
    ]


def _pipeline(db, listings):
    return Pipeline(db, adapters={
        "digikala": FakeDiscovery(listings),
        "torob": CountingTorob(_offers()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })


def test_products_are_watched_by_default(db):
    pid = db.upsert_product(_product())
    assert db.get_product(pid)["watched"] == 1
    assert int(db.stats()["unwatched"]) == 0


def test_switch_survives_a_rescan_of_the_same_product(db):
    pid = db.upsert_product(_product())
    db.set_product_watched(pid, False)

    db.upsert_product(_product())  # the scanner sees it again

    assert db.get_product(pid)["watched"] == 0


def test_switch_persists_across_reopen(tmp_path):
    from app.db import Database

    path = tmp_path / "persist.db"
    first = Database(path)
    pid = first.upsert_product(_product())
    first.set_product_watched(pid, False)
    first.close()

    second = Database(path)
    try:
        assert second.get_product(pid)["watched"] == 0
    finally:
        second.close()


def test_product_list_can_be_filtered_by_switch(db):
    watched_id = db.upsert_product(_product(external_id="1", title="یخچال سامسونگ"))
    paused_id = db.upsert_product(_product(external_id="2", title="ماشین لباسشویی ال‌جی"))
    db.set_product_watched(paused_id, False)

    all_ids = {p["id"] for p in db.list_products()}
    assert all_ids == {watched_id, paused_id}
    assert [p["id"] for p in db.list_products(watched=True)] == [watched_id]
    assert [p["id"] for p in db.list_products(watched=False)] == [paused_id]


def test_switching_a_product_off_stops_the_scan_work(db):
    pipe = _pipeline(db, [_listing()])
    first = pipe.run_source("digikala")
    assert first.confirmed == 1

    product_id = db.list_products()[0]["id"]
    db.set_product_watched(product_id, False)
    assert len(db.list_deals(level="confirmed")) == 0

    torob = pipe.adapters["torob"]
    torob.calls = 0
    second = pipe.run_source("digikala")

    assert second.skipped == 1
    assert second.evaluated == 0
    assert second.confirmed == 0
    assert torob.calls == 0, "a switched-off product must not be verified"
    # Its deal is hidden from the lists but kept in the database.
    assert db.list_deals(level="confirmed") == []
    assert len(db.list_deals(level="confirmed", only_watched=False)) == 1


def test_switching_a_product_back_on_resumes_monitoring(db):
    pipe = _pipeline(db, [_listing()])
    pipe.run_source("digikala")
    product_id = db.list_products()[0]["id"]

    db.set_product_watched(product_id, False)
    pipe.run_source("digikala")
    db.set_product_watched(product_id, True)

    torob = pipe.adapters["torob"]
    torob.calls = 0
    third = pipe.run_source("digikala")

    assert third.skipped == 0
    assert third.evaluated == 1
    # Verification evidence is cached for 30 minutes, so the verifier itself is
    # not asked again — the product is still evaluated and its deal is back.
    assert len(db.list_deals(level="confirmed")) == 1
