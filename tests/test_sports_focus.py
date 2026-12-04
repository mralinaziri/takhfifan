"""Sports focus: categories, priority/budget, and the Torob block breaker."""

import time
from types import SimpleNamespace

import pytest

from app.config import DEFAULTS
from app.core.pipeline import Pipeline
from app.sources.base import Listing, MarketOffer, SourceError
from app.sources.digikala import (
    ALL_CATEGORIES,
    DIGIKALA_CATEGORIES,
    DIGIKALA_SPORT_CATEGORIES,
    is_sport_category,
)
from app.sources.torob import BLOCK_COOLDOWN, TorobAdapter


class FakeDiscovery:
    name = "fake"

    def __init__(self, listings):
        self._listings = listings

    def fetch_listings(self, max_pages=1):
        return list(self._listings)

    def close(self):
        pass


class FakeTorob:
    name = "torob"

    def __init__(self, offers):
        self._offers = offers

    def find_best_match(self, title):
        return type("P", (), {"prk": "x", "name1": title, "name2": None,
                              "price": 0, "url": None})(), 1.0

    def get_offers(self, prk):
        return list(self._offers)

    def close(self):
        pass


def settings(**overrides):
    values = {"focus_sports": True, "max_evaluations": 60, **overrides}
    return SimpleNamespace(get=lambda key, default=None: values.get(key, default))


def listing(title, category, price=5_000_000, incredible=False, external_id="1"):
    return Listing(source="digikala", external_id=external_id, title=title,
                   price=price, is_available=True, seller="دیجی‌کالا",
                   category=category,
                   specs={"is_incredible": True} if incredible else {})


def market():
    return [MarketOffer(source="torob", seller=f"فروشگاه {i}",
                        price=9_000_000 + i * 100_000, is_available=True)
            for i in range(5)]


# --------------------------------------------------------------------------- #
# Categories
# --------------------------------------------------------------------------- #
def test_sports_cover_mountaineering_and_bodybuilding():
    queries = " ".join(spec.query for spec in DIGIKALA_SPORT_CATEGORIES)
    for word in ("کوله پشتی کوهنوردی", "چادر", "کیسه خواب", "کفش کوهنوردی",
                 "دمبل", "هالتر", "بارفیکس", "کش بدنسازی", "تردمیل"):
        assert word in queries
    assert is_sport_category(DIGIKALA_SPORT_CATEGORIES[0].label_fa)
    assert not is_sport_category("یخچال و فریزر")
    assert not is_sport_category(None)


def test_all_categories_keep_appliances_and_add_sports():
    assert ALL_CATEGORIES[:len(DIGIKALA_CATEGORIES)] == DIGIKALA_CATEGORIES
    assert len(ALL_CATEGORIES) == len(DIGIKALA_CATEGORIES) + len(DIGIKALA_SPORT_CATEGORIES)
    assert len({spec.slug for spec in ALL_CATEGORIES}) == len(ALL_CATEGORIES)


def test_defaults_watch_everything_and_keep_a_budget():
    # Focus mode is off by default: the whole Amazing section is watched, not
    # only home appliances and camping gear.
    assert DEFAULTS["focus_sports"] is False
    assert 10 <= DEFAULTS["max_evaluations"] <= 500


# --------------------------------------------------------------------------- #
# Pipeline focus + budget
# --------------------------------------------------------------------------- #
def test_focus_skips_plain_appliances_and_keeps_sports(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([
            listing("یخچال فریزر سامسونگ مدل RS62R5004M9", "یخچال و فریزر"),
            listing("دمبل ۱۰ کیلویی", "دمبل و هالتر", external_id="2"),
        ]),
        "torob": FakeTorob(market()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    pipe.settings = settings()
    result = pipe.run_source("digikala")

    titles = [p["title"] for p in db.list_products()]
    assert titles == ["دمبل ۱۰ کیلویی"]
    assert result.skipped == 1
    assert result.in_scope == 1


def test_focus_can_be_switched_off(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([
            listing("یخچال فریزر سامسونگ مدل RS62R5004M9", "یخچال و فریزر"),
        ]),
        "torob": FakeTorob(market()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    pipe.settings = settings(focus_sports=False)
    result = pipe.run_source("digikala")
    assert result.in_scope == 1
    assert len(db.list_products()) == 1


def test_amazing_appliance_still_counts_in_focus_mode(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([
            listing("جاروبرقی بوش مدل BGL8", "شگفت‌انگیزهای دیجی‌کالا",
                    incredible=True, external_id="7"),
        ]),
        "torob": FakeTorob(market()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    pipe.settings = settings()
    result = pipe.run_source("digikala")
    assert result.in_scope == 1
    assert len(db.list_products()) == 1


class _ExplodingVerifier:
    name = "torob"

    def find_best_match(self, title):
        raise AssertionError("a generic title must not reach the verifier")

    def get_offers(self, prk):
        raise AssertionError("a generic title must not reach the verifier")

    def close(self):
        pass


def test_generic_title_skips_verification(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([
            listing("کوله پشتی کوهنوردی", "کوله پشتی و کوهنوردی"),
        ]),
        "torob": _ExplodingVerifier(),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    pipe.settings = settings()
    result = pipe.run_source("digikala")
    assert result.evaluated == 0
    assert len(db.list_products()) == 1


def test_sports_are_evaluated_before_appliances(db):
    pipe = Pipeline(db, adapters={
        "digikala": FakeDiscovery([
            listing("یخچال فریزر سامسونگ مدل RS62R5004M9", "یخچال و فریزر",
                    external_id="fridge"),
            listing("دمبل ۱۰ کیلویی", "دمبل و هالتر", external_id="dumbbell"),
        ]),
        "torob": FakeTorob(market()),
        "emalls": FakeDiscovery([]),
        "technolife": FakeDiscovery([]),
    })
    pipe.settings = settings(focus_sports=False, max_evaluations=1)
    pipe.run_source("digikala")
    titles = [p["title"] for p in db.list_products()]
    assert titles == ["دمبل ۱۰ کیلویی"]


# --------------------------------------------------------------------------- #
# Torob block breaker
# --------------------------------------------------------------------------- #
class _NoHttp:
    def get_json(self, *args, **kwargs):
        raise AssertionError("network must not be touched during cooldown")


def test_torob_pauses_after_a_490():
    adapter = TorobAdapter(http=_NoHttp())
    adapter._note(SourceError("HTTP 490", SourceError.BLOCKED, 490))

    assert adapter.block_status()["blocked"] is True
    with pytest.raises(SourceError) as err:
        adapter.search_products("دمبل")
    assert err.value.kind == SourceError.DISABLED
    assert adapter._blocked_until > time.monotonic()


def test_torob_cooldown_expires():
    adapter = TorobAdapter(http=_NoHttp())
    adapter._blocked_until = time.monotonic() - 1
    assert adapter.block_status()["blocked"] is False
    with pytest.raises(AssertionError):  # guard passed, only then hits network
        adapter.get_offers("prk")


def test_torob_ignores_non_block_errors():
    adapter = TorobAdapter(http=_NoHttp())
    adapter._note(SourceError("timeout", SourceError.TIMEOUT))
    assert adapter._blocked_until == 0.0
    assert BLOCK_COOLDOWN >= 300
