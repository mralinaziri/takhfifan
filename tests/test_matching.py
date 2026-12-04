"""Exact product matching — the accuracy-critical part of the system."""

import pytest

from app.core.matching import (
    build_identity,
    compare_identities,
    is_excluded,
    match_key,
)


# --------------------------------------------------------------------------- #
# Brand detection
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("title,brand", [
    ("یخچال و فریزر ساید بای ساید سامسونگ ۲۲ فوت", "samsung"),
    ("Samsung Side by Side Refrigerator 22ft", "samsung"),
    ("ماشین لباسشویی ال جی ۸ کیلوگرم", "lg"),
    ("ماشین لباسشویی LG 8kg", "lg"),
    ("جاروبرقی بوش مدل BGL8PRO5", "bosch"),
    ("تلویزیون سونی ۵۵ اینچ", "sony"),
])
def test_brand_detection(title, brand):
    assert build_identity(title).brand == brand


def test_unknown_brand_is_none():
    assert build_identity("قاشق و چنگال استیل").brand is None


# --------------------------------------------------------------------------- #
# Model + capacity extraction
# --------------------------------------------------------------------------- #
def test_model_tokens_extracted():
    identity = build_identity("ماشین لباسشویی بوش مدل WGA142XVGC ۸ کیلوگرمی")
    assert "WGA142XVGC" in identity.model_tokens


def test_capacity_extracted_in_kilograms():
    identity = build_identity("ماشین لباسشویی بوش ۸ کیلوگرمی")
    assert dict(identity.capacities).get("kg") == 8


def test_capacity_extracted_in_inches():
    identity = build_identity("تلویزیون ۵۵ اینچی ال جی")
    assert dict(identity.capacities).get("inch") == 55


def test_capacity_extracted_in_liters():
    identity = build_identity("یخچال فریزر ۳۲ لیتری")
    assert dict(identity.capacities).get("liter") == 32


# --------------------------------------------------------------------------- #
# Matching
# --------------------------------------------------------------------------- #
def test_exact_match_same_product_two_titles():
    a = build_identity("ماشین لباسشویی بوش سری ۶ WGA142XVGC ۸ کیلوگرمی")
    b = build_identity("Washing Machine Bosch WGA142XVGC 8 kg Serie 6")
    result = compare_identities(a, b)
    assert result.kind == "exact"


def test_capacity_mismatch_is_a_hard_veto():
    a = build_identity("ماشین لباسشویی بوش WGA142XVGC ۸ کیلوگرم")
    b = build_identity("ماشین لباسشویی بوش WGA142XVGC ۹ کیلوگرم")
    result = compare_identities(a, b)
    assert result.kind == "none"
    assert result.reason.startswith("capacity_mismatch")


def test_brand_mismatch_is_a_hard_veto():
    a = build_identity("ماشین لباسشویی بوش WGA142XVGC ۸ کیلوگرم")
    b = build_identity("ماشین لباسشویی سامسونگ WW90T554DAX ۸ کیلوگرم")
    assert compare_identities(a, b).kind == "none"


def test_category_mismatch_is_a_hard_veto():
    a = build_identity("تلویزیون سامسونگ 55UQ7500 55 اینچ")
    b = build_identity("ماشین لباسشویی سامسونگ WW90T554DAX 8 کیلوگرم")
    assert compare_identities(a, b).kind == "none"


def test_no_model_codes_gives_uncertain_not_exact():
    a = build_identity("اتو بخاری فیلیپس")
    b = build_identity("اتو فیلیپس مدل جدید")
    result = compare_identities(a, b)
    assert result.kind == "uncertain"


def test_completely_different_products_do_not_match():
    a = build_identity("یخچال سامسونگ RS62R5004M9")
    b = build_identity("تلویزیون ال جی 55UR78003LK")
    assert compare_identities(a, b).kind == "none"


# --------------------------------------------------------------------------- #
# Exclusions (spec section 5)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("title", [
    "گوشی موبایل اپل iPhone 15",
    "لپ تاپ لنوو ThinkPad",
    "کارت گرافیک انویدیا RTX 4060",
    "کنسول بازی پلی استیشن 5",
    "هدفون بی سیم سونی",
])
def test_out_of_scope_products_are_excluded(title):
    assert is_excluded(title) is True


@pytest.mark.parametrize("title", [
    "یخچال و فریزر سامسونگ",
    "ماشین لباسشویی بوش",
    "تلویزیون ال جی ۵۵ اینچ",
    "جاروبرقی شیائومی",
])
def test_in_scope_products_are_not_excluded(title):
    assert is_excluded(title) is False


# --------------------------------------------------------------------------- #
# Grouping key
# --------------------------------------------------------------------------- #
def test_match_key_is_stable_across_titles():
    a = match_key("ماشین لباسشویی بوش WGA142XVGC ۸ کیلوگرمی")
    b = match_key("Bosch WGA142XVGC washing machine 8kg")
    assert a == b


def test_match_key_differs_for_different_capacities():
    a = match_key("ماشین لباسشویی بوش WGA142XVGC ۸ کیلوگرم")
    b = match_key("ماشین لباسشویی بوش WGA142XVGC ۹ کیلوگرم")
    assert a != b
