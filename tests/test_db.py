"""Database round-trip, constraints and backup/restore."""

from datetime import datetime, timezone

import pytest

from app.db import Database


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def _product(source="digikala", external_id="1", match_key="k1", title="یخچال سامسونگ"):
    return {"source": source, "external_id": external_id, "match_key": match_key,
            "title": title, "brand": "samsung", "model": "RS62", "category": "refrigerator",
            "url": "https://example.com", "image_url": None}


def test_upsert_product_is_idempotent(db):
    first = db.upsert_product(_product())
    second = db.upsert_product(_product())
    assert first == second
    assert db.stats()["products"] == 1


def test_upsert_updates_title_and_last_seen(db):
    db.upsert_product(_product(title="عنوان قدیمی"))
    row = db.get_product(db.list_products()[0]["id"])
    assert row["title"] == "عنوان قدیمی"
    db.upsert_product(_product(title="عنوان جدید"))
    row = db.get_product(row["id"])
    assert row["title"] == "عنوان جدید"


def test_first_seen_preserved_on_update(db):
    pid = db.upsert_product(_product())
    first_seen = db.get_product(pid)["first_seen_at"]
    db.upsert_product(_product())
    assert db.get_product(pid)["first_seen_at"] == first_seen


def test_specs_round_trip(db):
    pid = db.upsert_product(_product())
    db.set_specs(pid, {"ظرفیت": "۲۲ فوت", "رنگ": "مشکی"})
    specs = db.product_specs(pid)
    assert {s["key"]: s["value"] for s in specs} == {"ظرفیت": "۲۲ فوت", "رنگ": "مشکی"}


def test_offers_deduped_by_hash(db):
    pid = db.upsert_product(_product())
    offer = {"source": "torob", "seller": "فروشگاه", "price": 27_000_000,
             "offer_hash": "abc123", "is_available": True}
    assert db.add_offers(pid, [offer]) == 1
    assert db.add_offers(pid, [offer]) == 0  # duplicate ignored
    assert len(db.offers_for_product(pid)) == 1


def test_source_prices_combine_offers_and_snapshots(db):
    digikala_id = db.upsert_product(_product())
    db.snapshot_price(digikala_id, "digikala", 6_000_000, day="2026-01-01")
    db.add_offers(digikala_id, [
        {"source": "torob", "seller": "فروشگاه الف", "price": 7_500_000,
         "offer_hash": "h1", "is_available": True},
        {"source": "torob", "seller": "فروشگاه ب", "price": 7_100_000,
         "offer_hash": "h2", "is_available": True},
        {"source": "technolife", "seller": "تکنولایف", "price": 8_000_000,
         "offer_hash": "h3", "is_available": True},
    ])
    prices = db.source_prices(["k1"])["k1"]
    assert prices == {"digikala": 6_000_000, "torob": 7_100_000,
                      "technolife": 8_000_000}


def test_source_prices_attribute_digikala_sellers_to_digikala(db):
    pid = db.upsert_product(_product())
    db.add_offers(pid, [
        {"source": "torob", "seller": "دیجی‌کالا", "price": 9_000_000,
         "offer_hash": "h1", "is_available": True},
    ])
    assert db.source_prices(["k1"])["k1"]["digikala"] == 9_000_000


def test_source_prices_use_the_latest_offer_not_the_old_cheapest(db):
    pid = db.upsert_product(_product())
    db.add_offers(pid, [
        {"source": "torob", "seller": "فروشگاه الف", "price": 5_000_000,
         "offer_hash": "old", "is_available": True,
         "observed_at": "2026-01-01T00:00:00+00:00"},
        {"source": "torob", "seller": "فروشگاه الف", "price": 7_000_000,
         "offer_hash": "new", "is_available": True,
         "observed_at": "2026-01-02T00:00:00+00:00"},
    ])
    assert db.source_prices(["k1"])["k1"]["torob"] == 7_000_000
    assert len(db.offers_for_product(pid)) == 1


def test_snapshot_unique_per_day(db):
    pid = db.upsert_product(_product())
    db.snapshot_price(pid, "digikala", 27_000_000, day="2026-01-01")
    db.snapshot_price(pid, "digikala", 28_000_000, day="2026-01-01")  # update
    db.snapshot_price(pid, "digikala", 26_000_000, day="2026-01-02")
    history = db.price_history(pid)
    assert len(history) == 2
    assert {h["price"] for h in history} == {28_000_000, 26_000_000}


def test_historical_median(db):
    pid = db.upsert_product(_product())
    db.snapshot_price(pid, "digikala", 10_000_000, day="2026-01-01")
    db.snapshot_price(pid, "digikala", 10_200_000, day="2026-01-02")
    db.snapshot_price(pid, "digikala", 10_400_000, day="2026-01-03")
    assert db.historical_median(pid) == 10_200_000


def test_deal_fingerprint_prevents_duplicates(db):
    pid = db.upsert_product(_product())
    deal = {"product_id": pid, "level": "confirmed", "discount_pct": 40.0,
            "current_price": 6_000_000, "reference_price": 10_000_000,
            "lowest_price": 9_000_000, "seller": "فروشگاه", "evidence_count": 5,
            "reason_fa": "ok", "reasons": "[]", "match_kind": "exact",
            "fingerprint": "k1|confirmed|6000000"}
    first_id, is_new = db.save_deal(deal)
    assert is_new is True
    second_id, is_new2 = db.save_deal(deal)
    assert is_new2 is False
    assert first_id == second_id


def test_list_deals_filters_by_level(db):
    pid = db.upsert_product(_product())
    for level, price in (("confirmed", 6_000_000), ("potential", 8_000_000)):
        db.save_deal({"product_id": pid, "level": level, "discount_pct": 30.0,
                      "current_price": price, "reference_price": 10_000_000,
                      "lowest_price": 9_000_000, "seller": "s", "evidence_count": 3,
                      "reason_fa": "r", "reasons": "[]", "match_kind": "exact",
                      "fingerprint": f"{level}-{price}"})
    assert len(db.list_deals(level="confirmed")) == 1
    assert len(db.list_deals()) == 2


def test_settings_round_trip(db):
    db.set_setting("interval_minutes", 45)
    assert db.get_setting("interval_minutes") == "45"
    assert db.all_settings()["interval_minutes"] == "45"


def test_app_state_round_trip(db):
    db.set_state("cursor", "abc")
    assert db.get_state("cursor") == "abc"
    assert db.get_state("missing", "default") == "default"


def test_blocked_sellers(db):
    db.add_blocked_seller("فروشگاه بد", "تقلب")
    assert "فروشگاه بد" in db.blocked_sellers()
    db.remove_blocked_seller("فروشگاه بد")
    assert "فروشگاه بد" not in db.blocked_sellers()


def test_scan_run_lifecycle(db):
    scan_id = db.start_scan("digikala")
    db.finish_scan(scan_id, "ok", items=120)
    last = db.last_scan("digikala")
    assert last["status"] == "ok"
    assert last["items_found"] == 120


def test_logs_and_prune(db):
    db.add_log("info", "hello")
    db.add_log("error", "boom")
    assert len(db.list_logs()) == 2
    assert len(db.list_logs(level="error")) == 1
    db.prune_logs(keep_days=0)
    assert db.list_logs() == []


def test_notifications_recorded(db):
    db.add_notification(None, "telegram", "test", True)
    rows = db.list_notifications()
    assert rows[0]["channel"] == "telegram"
    assert rows[0]["success"] == 1


def test_backup_and_restore_round_trip(db, tmp_path):
    pid = db.upsert_product(_product(title="قبل از پشتیبان"))
    db.snapshot_price(pid, "digikala", 10_000_000)
    backup = db.backup_to(tmp_path / "backup.db")

    other = Database(tmp_path / "other.db")
    other.upsert_product(_product(source="technolife", external_id="9",
                                  match_key="k2", title="محصول دیگر"))
    other.restore_from(backup)
    titles = [p["title"] for p in other.list_products()]
    assert "قبل از پشتیبان" in titles
    assert "محصول دیگر" not in titles
    other.close()


def test_stats_counts(db):
    pid = db.upsert_product(_product())
    db.snapshot_price(pid, "digikala", 10_000_000)
    db.add_offers(pid, [{"source": "torob", "seller": "s", "price": 10_000_000,
                         "offer_hash": "h1"}])
    stats = db.stats()
    assert stats["products"] == 1
    assert stats["snapshots"] == 1
    assert stats["offers"] == 1
    assert stats["by_source"]["digikala"] == 1
