"""Persian text utilities: normalization, digit conversion, Toman formatting.

Everything user-facing goes through these helpers so Persian typography stays
consistent (correct `ی`/`ک`, no stray ZWNJ, Persian digits, Toman grouping).
"""

from __future__ import annotations

import html
import re
import unicodedata

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"

_TO_ASCII = str.maketrans(PERSIAN_DIGITS + ARABIC_DIGITS, "0123456789" * 2)
_TO_PERSIAN = str.maketrans("0123456789", PERSIAN_DIGITS)

# Characters that behave like the same letter for matching purposes.
_CHAR_FOLD = {
    "ي": "ی",  # Arabic yeh -> Persian yeh
    "ك": "ک",  # Arabic kaf -> Persian kaf
    "ۀ": "ه",
    "ة": "ه",
    "أ": "ا",
    "إ": "ا",
    "آ": "ا",  # folding for matching only (display keeps آ)
    "ؤ": "و",
    "ئ": "ی",
    "ـ": "",  # tatweel
}

# Arabic diacritics (tashkeel) are never meaningful for product matching.
_DIACRITICS = re.compile(r"[\u064B-\u0652\u0670\u0640]")

_ZWNJ = "\u200c"


def normalize_persian(text: str) -> str:
    """Fold Persian/Arabic variants, drop diacritics, unify ZWNJ to a space."""
    if not text:
        return ""
    out = html.unescape(str(text))
    out = _DIACRITICS.sub("", out)
    out = "".join(_CHAR_FOLD.get(ch, ch) for ch in out)
    out = out.replace(_ZWNJ, " ")
    out = re.sub(r"\s+", " ", out)
    return out.strip()


def to_ascii_digits(text: str) -> str:
    """Convert Persian/Arabic-Indic digits to ASCII (used for parsing numbers)."""
    return str(text).translate(_TO_ASCII)


def to_persian_digits(text: str) -> str:
    """Convert ASCII digits to Persian digits (used for display)."""
    return str(text).translate(_TO_PERSIAN)


def norm(text: str) -> str:
    """Aggressive normalization used for product matching."""
    out = normalize_persian(text)
    out = to_ascii_digits(out)
    out = unicodedata.normalize("NFKC", out)
    return re.sub(r"\s+", " ", out).strip().casefold()


def tokens(text: str) -> list[str]:
    """Whitespace/separator tokens of a normalized string."""
    return [t for t in re.split(r"[\s,/|]+", norm(text)) if t]


def parse_number(text: str) -> float | None:
    """Parse a number that may use Persian digits and Persian separators (٬ ،)."""
    if text is None:
        return None
    s = to_ascii_digits(str(text)).strip()
    s = s.replace("٬", "").replace("،", "").replace(",", "").replace(" ", "")
    s = s.replace("\u200c", "")
    s = re.sub(r"[^\d.\-]", "", s)
    if not s or s in {"-", ".", "-."}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def format_toman(value: float | int | None, with_unit: bool = True) -> str:
    """Format a Toman amount with Persian digits and thousands grouping."""
    if value is None:
        return "—"
    try:
        amount = int(round(float(value)))
    except (TypeError, ValueError):
        return "—"
    sign = "-" if amount < 0 else ""
    grouped = f"{abs(amount):,}".replace(",", "٬")
    text = f"{sign}{to_persian_digits(grouped)}"
    return f"{text} تومان" if with_unit else text


def format_percent(value: float | None, digits: int = 0) -> str:
    if value is None:
        return "—"
    try:
        rounded = round(float(value), digits)
    except (TypeError, ValueError):
        return "—"
    if digits == 0:
        body = f"{rounded:.0f}"
    else:
        body = f"{rounded:.{digits}f}".replace(".", "٫")
    return f"{to_persian_digits(body)}٪"


def format_int(value: int | None) -> str:
    if value is None:
        return "—"
    return to_persian_digits(f"{int(value):,}".replace(",", "٬"))


def strip_html(text: str | None) -> str:
    """Remove tags and collapse whitespace; used for product descriptions."""
    if not text:
        return ""
    out = re.sub(r"<br\s*/?>", " ", str(text), flags=re.I)
    out = re.sub(r"<[^>]+>", " ", out)
    out = html.unescape(out)
    return re.sub(r"\s+", " ", out).strip()


def truncate(text: str | None, limit: int = 90) -> str:
    if not text:
        return ""
    s = str(text)
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def safe_filename(text: str, fallback: str = "file") -> str:
    s = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(text or "")).strip("_")
    return (s or fallback)[:80]
