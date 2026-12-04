"""Notification duplicate suppression."""

import pytest

from app.notify.manager import NotificationManager


class Recorder:
    def __init__(self):
        self.sent = []

    def send_deal(self, deal):
        self.sent.append(deal)
        return True, "ok"

    def test_connection(self):
        return True, "ok"


@pytest.fixture()
def manager(db):
    channels = {"telegram": Recorder(), "windows": None}
    m = NotificationManager(db, channels=channels,
                            enabled={"telegram": True, "windows": False})
    return m


def deal(price=6_000_000, level="confirmed", title="یخچال سامسونگ", key="k1"):
    return {"match_key": key, "level": level, "current_price": price,
            "title": title, "deal_id": 1}


def test_first_deal_is_notified(manager):
    results = manager.notify_deal(deal())
    assert len(results) == 1
    assert results[0]["ok"] is True
    assert manager.channels["telegram"].sent


def test_identical_deal_is_suppressed(manager):
    manager.notify_deal(deal())
    second = manager.notify_deal(deal())
    assert second == []


def test_meaningful_price_drop_is_notified(manager):
    manager.notify_deal(deal(price=6_000_000))
    # 500,000 toman drop = 8.3% -> meaningful
    second = manager.notify_deal(deal(price=5_500_000))
    assert len(second) == 1


def test_tiny_price_drop_is_suppressed(manager):
    manager.notify_deal(deal(price=6_000_000))
    # 10,000 toman is below both the 3% and 50,000 toman floor
    second = manager.notify_deal(deal(price=5_990_000))
    assert second == []


def test_level_upgrade_is_notified(manager):
    manager.notify_deal(deal(level="potential"))
    second = manager.notify_deal(deal(level="confirmed"))
    assert len(second) == 1


def test_same_level_other_product_is_notified(manager):
    manager.notify_deal(deal(key="k1"))
    second = manager.notify_deal(deal(key="k2", title="ماشین لباسشویی بوش"))
    assert len(second) == 1


def test_notification_is_recorded_in_db(manager):
    manager.notify_deal(deal())
    rows = manager.db.list_notifications()
    assert len(rows) == 1
    assert rows[0]["channel"] == "telegram"
    assert rows[0]["success"] == 1


def test_disabled_channel_is_not_used(db):
    channels = {"telegram": Recorder(), "windows": None}
    m = NotificationManager(db, channels=channels,
                            enabled={"telegram": False, "windows": False})
    assert m.notify_deal(deal()) == []
    assert channels["telegram"].sent == []
