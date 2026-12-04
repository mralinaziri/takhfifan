"""Regression tests for the defects found against the live sites (2026-11-25).

Each test pins a specific, verified behaviour so it cannot silently regress:

* Digikala reports Rial while every other source reports Toman.
* Price-comparison sites index brand + model, not the full marketing title.
* Evidence from a weak identity match must never become a market reference.
* Emalls products are read from the real card markup.
"""

from app.core.matching import build_identity, compare_identities, search_query
from app.core.pipeline import _is_strong
from app.sources.digikala import DigikalaAdapter
from app.sources.emalls import EmallsAdapter


class TestDigikalaCurrency:
    def test_rial_is_converted_to_toman(self):
        card = {
            "id": 15113099,
            "title_fa": "یخچال فریزر 9 فوت ایستکول مدل هتلی 2919",
            "url": {"uri": "/product/dkp-15113099/"},
            "images": [],
            "default_variant": {
                "status": "marketable",
                "price": {"selling_price": 438_900_000, "rrp_price": 602_359_000,
                          "discount_percent": 27, "is_incredible": True},
                "seller": {"title": "دیجی‌کالا"},
            },
        }
        listing = DigikalaAdapter()._to_listing(card, "شگفت‌انگیز")
        assert listing.price == 43_890_000
        assert listing.original_price == 60_235_900
        assert listing.specs.get("is_incredible") is True
        assert listing.url == "https://www.digikala.com/product/dkp-15113099/"


class TestSearchQuery:
    def test_brand_and_model_not_full_title(self):
        title = ("یخچال و فریزر ساید بای ساید سامسونگ مدل RS62R5004M9 ظرفیت 22 فوت"
                 " با ارتفاع 178 سانتی متر")
        query = search_query(title)
        assert "سامسونگ" in query
        assert "RS62R5004M9" in query
        assert "ارتفاع" not in query
        assert len(query.split()) <= 4
        assert len(query) < len(title) / 2

    def test_brandless_sports_item_keeps_its_type_words(self):
        # Live Emalls check (2026-12-02): «MISHO1» and «ICE-700 SN-S4134»
        # returned zero offers, «کیسه خواب گلدن بیر» returned the product.
        query = search_query("کیسه خواب گلدن بیر مدل MISHO1")
        assert "کیسه" in query and "خواب" in query
        assert "MISHO1" in query
        assert "مدل" not in query

    def test_model_code_after_the_word_model(self):
        identity = build_identity("یخچال فریزر 9 فوت ایستکول مدل هتلی 2919")
        assert "2919" in identity.model_tokens
        assert identity.brand == "estekol"


class TestEvidenceStrength:
    def test_brand_only_match_is_not_evidence(self):
        a = build_identity("یخچال فریزر ایستکول مدل 2919")
        b = build_identity("یخچال فریزر ایستکول 13 فوت")
        match = compare_identities(a, b)
        assert match.kind == "uncertain"
        assert _is_strong(match) is False

    def test_exact_model_match_is_evidence(self):
        a = build_identity("یخچال سامسونگ مدل RS62R5004M9")
        b = build_identity("یخچال فریزر سامسونگ RS62R5004M9 ساید بای ساید")
        match = compare_identities(a, b)
        assert match.kind == "exact"
        assert _is_strong(match) is True

    def test_shared_model_in_another_product_type_is_not_evidence(self):
        # Live Emalls evidence (2026-12-02): «ساعت دیواری طرح لیورپول کد TT4»
        # matched «چادر مسافرتی 4 نفره مدل TT4» on the bare model code and
        # produced a fake 96% discount.
        a = build_identity("چادر مسافرتی 4 نفره مدل TT4")
        b = build_identity("ساعت دیواری طرح لیورپول کد TT4")
        match = compare_identities(a, b)
        assert match.kind == "none"
        assert _is_strong(match) is False

    def test_same_product_type_with_shared_model_is_exact(self):
        a = build_identity("کیسه خواب 2 نفره گلدن بیر مدل NH19S016")
        b = build_identity("کیسه خواب دونفره گلدن بیر NH19S016")
        match = compare_identities(a, b)
        assert match.kind == "exact"
        assert _is_strong(match) is True


EMALLS_HTML = """
<div class="product-block">
  <div class="prd-info">
    <a href="/Shop/12345/یخچال"><span class="prd-name">یخچال فریزر سامسونگ RS90F</span></a>
    <div class="price-box"><span class="prd-price">۶۶۵,۶۰۰,۰۰۰ ۶۳۳,۹۰۰,۰۰۰</span></div>
    <div class="shop-name-box"><span class="shop-name">خرید از زمرد سنتر</span></div>
  </div>
</div>
"""


class TestEmallsParsing:
    def test_reads_final_price_and_shop(self):
        offers = EmallsAdapter().parse_offers_html(EMALLS_HTML, "یخچال سامسونگ")
        assert len(offers) == 1
        offer = offers[0]
        assert offer.price == 633_900_000  # discounted price, in Toman
        assert offer.seller == "زمرد سنتر"
        assert "سامسونگ" in offer.product_title
