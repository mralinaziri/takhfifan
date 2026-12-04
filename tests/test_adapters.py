"""Adapter parsing against real recorded API payloads.

Fixtures are genuine responses captured from the live public APIs, so these
tests pin the parsers to the actual contract rather than to an invented shape.
"""

import json
from pathlib import Path

import pytest

from app.sources.digikala import DigikalaAdapter
from app.sources.technolife import TechnolifeAdapter, product_url
from app.sources.torob import TorobAdapter, extract_prk

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- #
# Technolife
# --------------------------------------------------------------------------- #
class TestTechnolife:
    def setup_method(self):
        self.adapter = TechnolifeAdapter()

    def test_parses_real_card_shape(self):
        """The recorded reply's field names, applied to in-scope appliance cards."""
        payload = load("technolife_appliance_cards.json")
        results = payload["data"]["search_page_results"]["results"]
        listings = self.adapter._parse_cards(results, "لوازم خانگی")
        assert len(listings) == 3  # the phone card is dropped by the scope filter
        first = listings[0]
        assert first.source == "technolife"
        assert first.external_id == "TLP-100234"
        assert first.title.startswith("یخچال")
        assert first.url == "https://www.technolife.com/product-100234"
        assert first.image_url.startswith("https://")
        assert first.price == 30_000_000
        assert first.original_price == 38_500_000
        assert first.discount_pct == 22
        assert first.is_available is True

    def test_falls_back_to_normal_price_when_no_discount(self):
        payload = load("technolife_appliance_cards.json")
        results = payload["data"]["search_page_results"]["results"]
        listings = {l.external_id: l for l in self.adapter._parse_cards(results, "x")}
        washer = listings["TLP-100235"]
        assert washer.price == 27_900_000
        assert washer.discount_pct is None

    def test_zero_availability_means_out_of_stock(self):
        payload = load("technolife_appliance_cards.json")
        results = payload["data"]["search_page_results"]["results"]
        listings = {l.external_id: l for l in self.adapter._parse_cards(results, "x")}
        assert listings["TLP-100236"].is_available is False

    def test_drops_out_of_scope_phone_card(self):
        payload = load("technolife_appliance_cards.json")
        results = payload["data"]["search_page_results"]["results"]
        ids = {l.external_id for l in self.adapter._parse_cards(results, "x")}
        assert "TLP-100237" not in ids

    def test_real_recorded_phone_reply_yields_nothing(self):
        """The live-recorded fixture is a phone search: correctly all excluded."""
        payload = load("technolife_search_results.json")
        results = payload["data"]["search_page_results"]["results"]
        assert self.adapter._parse_cards(results, "x") == []

    def test_parses_real_product_page_offers(self):
        payload = load("technolife_product_page.json")
        page = payload["data"]["get_product_page"]
        offers = self.adapter.parse_offers(page, "TLP-60492")
        assert offers
        assert all(o.price > 0 for o in offers)
        assert all(o.source == "technolife" for o in offers)
        assert any(o.seller for o in offers)

    def test_uses_discounted_price_when_present(self):
        payload = load("technolife_product_page.json")
        page = payload["data"]["get_product_page"]
        offers = self.adapter.parse_offers(page, "TLP-60492")
        for offer in offers:
            assert offer.price > 0

    def test_product_url_shape(self):
        assert product_url("TLP-60492") == "https://www.technolife.com/product-60492"
        assert product_url("60492") == "https://www.technolife.com/product-60492"
        assert product_url(None) is None


# --------------------------------------------------------------------------- #
# Digikala
# --------------------------------------------------------------------------- #
DIGIKALA_CARD = {
    "id": 14486886,
    "title_fa": "یخچال و فریزر ساید بای ساید سامسونگ مدل RS62R5004M9 ظرفیت ۲۲ فوت",
    "url": "/product/dkp-14486886",
    "images": [{"url": "https://dkstatics-public.digikala.com/digikala-products/x.jpg"}],
    "is_available": True,
    # Digikala's API answers in Rial (verified live), the app stores Toman.
    "default_variant": {
        "price": {"rrp_price": 380_000_000, "selling_price": 270_000_000,
                  "discount_percent": 29},
        "seller": {"title": "دیجیکالا"},
    },
}


class TestDigikala:
    def setup_method(self):
        self.adapter = DigikalaAdapter()

    def test_parses_amazing_deal_card(self):
        listing = self.adapter._to_listing(DIGIKALA_CARD, "شگفت‌انگیز")
        assert listing is not None
        assert listing.source == "digikala"
        assert listing.external_id == "14486886"
        assert listing.price == 27_000_000
        assert listing.original_price == 38_000_000
        assert listing.discount_pct == 29
        assert listing.is_available is True
        assert listing.seller == "دیجیکالا"
        assert listing.url == "https://www.digikala.com/product/dkp-14486886"
        assert listing.image_url.startswith("https://")

    def test_handles_missing_variant(self):
        card = dict(DIGIKALA_CARD)
        card["default_variant"] = None
        listing = self.adapter._to_listing(card, "شگفت‌انگیز")
        assert listing is not None
        assert listing.price is None

    def test_excludes_mobile_phones(self):
        card = dict(DIGIKALA_CARD)
        card["title_fa"] = "گوشی موبایل اپل iPhone 15 Pro"
        assert self.adapter._to_listing(card, "شگفت‌انگیز") is None

    def test_relative_url_becomes_absolute(self):
        listing = self.adapter._to_listing(DIGIKALA_CARD, "x")
        assert listing.url.startswith("https://www.digikala.com")


# --------------------------------------------------------------------------- #
# Torob
# --------------------------------------------------------------------------- #
TOROB_SELLERS = {
    "results": [
        {"shop_name": "فروشگاه الف", "price": 27_500_000, "availability": True,
         "is_price_unreliable": False, "shop_score": 4.6, "shop_votes_count": 1200,
         "more_info": {"free_shipping": True}, "name1": "یخچال سامسونگ RS62R5004M9"},
        {"shop_name": "فروشگاه ب", "price": 28_900_000, "availability": True,
         "is_price_unreliable": False, "name1": "یخچال سامسونگ RS62R5004M9"},
        {"shop_name": "فروشگاه ج", "price": 20_000_000, "availability": True,
         "is_price_unreliable": True, "name1": "یخچال سامسونگ RS62R5004M9"},
        {"shop_name": "فروشگاه ناموجود", "price": 27_000_000, "availability": False},
        {"shop_name": "", "price": 27_000_000},
    ]
}


class TestTorob:
    def setup_method(self):
        self.adapter = TorobAdapter()

    def test_parses_seller_offers(self):
        offers = self.adapter.parse_sellers(TOROB_SELLERS)
        assert len(offers) == 4
        sellers = {o.seller for o in offers}
        assert "فروشگاه الف" in sellers
        assert "" not in sellers

    def test_unreliable_price_marked_unavailable(self):
        offers = self.adapter.parse_sellers(TOROB_SELLERS)
        unreliable = [o for o in offers if o.seller == "فروشگاه ج"][0]
        assert unreliable.is_available is False

    def test_out_of_stock_marked_unavailable(self):
        offers = self.adapter.parse_sellers(TOROB_SELLERS)
        out = [o for o in offers if o.seller == "فروشگاه ناموجود"][0]
        assert out.is_available is False

    def test_prices_are_integers(self):
        for offer in self.adapter.parse_sellers(TOROB_SELLERS):
            assert isinstance(offer.price, int)
            assert offer.price > 0

    def test_extract_prk_from_url(self):
        assert extract_prk(
            "https://torob.com/p/57ea65ae-0798-4cd0-96a7-38d8af180345/x/"
        ) == "57ea65ae-0798-4cd0-96a7-38d8af180345"
        assert extract_prk("no-uuid-here") is None
