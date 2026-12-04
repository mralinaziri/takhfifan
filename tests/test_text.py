"""Text utilities: Persian normalization, digits, Toman formatting."""

from app.util.text import (
    format_int,
    format_percent,
    format_toman,
    norm,
    normalize_persian,
    parse_number,
    to_ascii_digits,
    to_persian_digits,
    truncate,
)


def test_normalizes_arabic_yeh_and_kaf():
    assert normalize_persian("كتاب") == "کتاب"
    assert normalize_persian("فيلم") == "فیلم"


def test_normalizes_zwnj_to_space():
    assert normalize_persian("نیم‌فاصله") == "نیم فاصله"


def test_folds_diacritics():
    assert normalize_persian("مُحَمَّد") == "محمد"


def test_ascii_digit_conversion():
    assert to_ascii_digits("۱۲۳۴۵") == "12345"
    assert to_ascii_digits("١٢٣") == "123"


def test_persian_digit_conversion():
    assert to_persian_digits("12345") == "۱۲۳۴۵"


def test_parse_number_with_persian_separators():
    assert parse_number("۱٬۲۳۴٬۵۶۷") == 1234567.0
    assert parse_number("12,500,000") == 12500000.0
    assert parse_number("") is None
    assert parse_number("abc") is None


def test_format_toman_groups_with_persian_separator():
    assert format_toman(10000000) == "۱۰٬۰۰۰٬۰۰۰ تومان"
    assert format_toman(6000000, with_unit=False) == "۶٬۰۰۰٬۰۰۰"


def test_format_toman_handles_none_and_bad_input():
    assert format_toman(None) == "—"
    assert format_toman("abc") == "—"


def test_format_percent_uses_persian_sign():
    assert format_percent(40) == "۴۰٪"
    assert format_percent(None) == "—"


def test_format_int():
    assert format_int(1284) == "۱٬۲۸۴"
    assert format_int(None) == "—"


def test_norm_casefolds_and_folds_digits():
    assert norm("Samsung ۱۲") == "samsung 12"


def test_truncate():
    assert truncate("abc", 10) == "abc"
    assert len(truncate("a" * 100, 20)) <= 20
    assert truncate("") == ""
