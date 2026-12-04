"""Exact product matching.

The whole value of the application depends on never comparing two different
products. Matching is therefore conservative and multi-signal:

  brand must agree (hard veto)
  category must agree (hard veto)
  capacity per unit must agree (hard veto)
  model-code overlap decides exact vs uncertain

A product is only ever eligible for a *confirmed* deal when the match is exact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.util.text import norm, to_ascii_digits

# --------------------------------------------------------------------------- #
# Brand dictionary (bilingual). Key: canonical brand, value: accepted aliases.
# Normalized (casefolded, digit-folded) before lookup.
# --------------------------------------------------------------------------- #
_BRAND_ALIASES: dict[str, list[str]] = {
    "samsung": ["سامسونگ", "samsung"],
    "lg": ["ال جی", "الجی", "lg", "l g"],
    "bosch": ["بوش", "bosch"],
    "siemens": ["زیمنس", "siemens"],
    "whirlpool": ["ویرپول", "whirlpool"],
    "electrolux": ["الکترواستیل", "الکترو لوکس", "electrolux"],
    "aeg": ["ای ای جی", "aeg"],
    "brandt": ["برانت", "brandt"],
    "ariston": ["اریستون", "ariston"],
    "indesit": ["ایندزیت", "indesit"],
    "beko": ["بکو", "beko"],
    "arcelik": ["آرچلیک", "arcelik"],
    "grundig": ["گروندیگ", "grundig"],
    "toshiba": ["توشیبا", "toshiba"],
    "panasonic": ["پاناسونیک", "panasonic"],
    "sharp": ["شارپ", "sharp"],
    "sony": ["سونی", "sony"],
    "xiaomi": ["شیائومی", "xiaomi"],
    "tcl": ["تی سی ال", "تیسیال", "tcl"],
    "hisense": ["هیسنس", "hisense"],
    "hitachi": ["هیتاچی", "hitachi"],
    "mitsubishi": ["میتسوبیشی", "mitsubishi"],
    "frigidaire": ["فریجیدر", "frigidaire"],
    "haier": ["هایر", "haier"],
    "midea": ["میدیا", "midea"],
    "gree": ["گری", "gree"],
    "daikin": ["دایکین", "daikin"],
    "carrier": ["کریر", "carrier"],
    "general": ["جنرال", "general"],
    "snova": ["اسنوا", "snova", "snowa"],
    "pars": ["پارس", "پارس الکتریک", "پارس خزر", "pars electric", "parskhazar"],
    # Iranian / regional appliance brands seen on the monitored sites.
    "estekol": ["ایستکول", "استکول", "estekol", "estekol"],
    "pakshoma": ["پاکشوما", "پاکشوما", "pakshoma"],
    "emersun": ["امرسان", "emersun"],
    "barfab": ["برفاب", "barfab"],
    "daewoo": ["دوو", "daewoo"],
    "fridulin": ["فریدولین", "fridulin", "frigidaire turkey"],
    "nova": ["نوا", "nova"],
    "veesta": ["ویستا", "veesta"],
    "behran": ["بهران", "behran"],
    "zarrin": ["زرین", "zarrin"],
    "kenwood": ["کنوود", "kenwood"],
    "moulinex": ["مولینکس", "moulinex"],
    "philips": ["فیلیپس", "philips"],
    "delonghi": ["دلونگی", "دلونگی", "delonghi"],
    "tefal": ["تفال", "tefal"],
    "braun": ["براون", "braun"],
    "russell hobbs": ["راسل هابز", "russell hobbs"],
    "westinghouse": ["وستینگهاوس", "westinghouse"],
    "candy": ["کندی", "candy"],
    "hoover": ["هوور", "hoover"],
    "dewpoint": ["دیپوینت", "dewpoint"],
    "bimar": ["بیمار", "bimar"],
    "zojirushi": ["زوجیروشی", "zojirushi"],
    "armaf": ["آرماف", "armaf"],
    "solac": ["سولاک", "solac"],
}

# Persian display names for the search query builder.
_BRAND_FA_EXTRA: dict[str, str] = {
    "estekol": "ایستکول", "pakshoma": "پاکشوما", "emersun": "امرسان",
    "barfab": "برفاب", "daewoo": "دوو", "fridulin": "فریدولین",
    "nova": "نوا", "veesta": "ویستا", "behran": "بهران", "snova": "اسنوا",
    "zarrin": "زرین", "kenwood": "کنوود", "moulinex": "مولینکس",
    "philips": "فیلیپس", "delonghi": "دلونگی", "tefal": "تفال",
    "braun": "براون", "russell hobbs": "راسل هابز",
    "westinghouse": "وستینگهاوس", "candy": "کندی", "hoover": "هوور",
    "dewpoint": "دیپوینت", "bimar": "بیمار", "zojirushi": "زوجیروشی",
    "armaf": "آرماف", "solac": "سولاک",
}

# --------------------------------------------------------------------------- #
# Category vocabulary: in-scope appliance categories and hard exclusions.
# --------------------------------------------------------------------------- #
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "refrigerator": ["یخچال", "فریزر", "ساید بای ساید", "ساید", "یخچال و فریزر",
                     "refrigerator", "fridge", "side by side"],
    "freezer": ["فریزر", "فریزر صندوقی", "freezer"],
    "washing_machine": ["لباسشویی", "ماشین لباسشویی", "لباس شویی", "واشینگ",
                        "washing machine", "washer", "washing"],
    "dishwasher": ["ظرفشویی", "ظرف شویی", "ماشین ظرفشویی", "dishwasher"],
    "gas_stove": ["اجاق", "گاز رومیزی", "گاز توکار", "هود", "سرخ کردنی",
                  "gas stove", "cooktop", "range hood"],
    "oven": ["فر توکار", "فر", "اجاق توکار", "فر برقی", "oven"],
    "microwave": ["مایکروویو", "مایکرو ویو", "میکروویو", "microwave"],
    "air_conditioner": ["کولر", "اسپلیت", "تهویه", "چیلر", "کولینگ",
                        "air conditioner", "split ac"],
    "heating": ["بخاری", "شوفاژ", "رادیاتور", "آبگرمکن", "آب گرم کن", "پکیج",
                "بخاری برقی", "heater", "water heater"],
    "tv": ["تلویزیون", "تلويزيون", "تی وی", "smart tv", "تلویزیون هوشمند",
           "television", "tv"],
    "soundbar": ["ساندبار", "ساوندبار", "ساند بار", "هوم تئاتر", "home theater",
                 "اسپیکر", "soundbar", "home cinema"],
    "vacuum_cleaner": ["جاروبرقی", "جارو برقی", "جارو", "vacuum cleaner", "vacuum"],
    "air_fryer": ["ایر فرایر", "ایرفرایر", "سرخ کن", "سرخکن", "ایر فری",
                  "air fryer", "airfryer"],
    "coffee_maker": ["قهوه ساز", "قهوهساز", "اسپرسو", "کافی میکر", "کافه میکر",
                     "coffee maker", "coffeemaker"],
    "espresso_machine": ["اسپرسو ساز", "دستگاه اسپرسو", "اسپرسوساز",
                         "espresso machine", "espresso"],
    "tea_maker": ["چای ساز", "چایساز", "کتری", "سماور", "اب جوش",
                  "tea maker", "kettle"],
    "food_processor": ["غذاساز", "غذا ساز", "آسیاب", "خرد کن", "خردکن",
                       "food processor", "chopper"],
    "blender": ["مخلوط کن", "مخلوطکن", "میکسر", "میكسر", "blender", "mixer"],
    "iron": ["اتو", "اتو بخار", "اتو لباس", "iron", "steam iron"],
}

# Products we must never surface (spec section 5).
EXCLUDED_KEYWORDS: list[str] = [
    "گوشی", "موبایل", "mobile", "لپ تاپ", "لپتاپ", " notebook", "نوت بوک", "تبلت", "tablet",
    "کنسول", "گیمینگ", "gaming", "کارت گرافیک", "پردازنده", "مادربرد", "هارد", "رم ",
    "مانیتور", "monitor", "هدفون", "headphone", "هندزفری", "دوربین", "camera",
    "پرینتر", "اسکنر", "ساعت هوشمند", "پاوربانک", "powerbank", "روتر", "مودم",
    "پلی استیشن", "xbox", "پلی‌استیشن",
]

_UNIT_PATTERN = {
    "liter": ["لیتر", "لیتری"],
    "kg": ["کیلوگرم", "کیلو گرم", "kg"],
    "inch": ["اینچ", "اینچی"],
    "pound": ["پوند", "lbs", "lb"],
    "watt": ["وات"],
    "btu": ["بی تی یو", "btu"],
}

_UNIT_RE = {k: re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:" + "|".join(re.escape(u) for u in v) + r")", re.I)
            for k, v in _UNIT_PATTERN.items()}

# A model code must mix letters and digits, e.g. WS12, 55UQ7500, GR-Y301, X20.
_MODEL_TOKEN_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-_.]*[A-Z0-9]$")

# "8KG", "55INCH", "32L" are capacities, not model codes.
_UNIT_TOKEN_RE = re.compile(
    r"^\d+(?:KG|G|LBS?|INCH|IN|CM|MM|W|L|BTU)$", re.I
)

# Tokens that never identify a model.
_STOP_TOKENS = {
    "مدل", "کد", "ظرفیت", "گارانتی", "سال", "رنگ", "سفید", "مشکی", "نقره", "استیل",
    "جدید", "اصلی", "وارداتی", "تحت", "لیبل", "دارای", "با", "و", "برای", "تا",
    "اینچ", "اینچی", "لیتر", "کیلوگرم", "وات", "پوند",
    "series", "model", "new", "plus", "max", "pro", "mini", "smart", "digital",
}


@dataclass(frozen=True)
class ProductIdentity:
    """Everything needed to decide whether two listings are the same product."""

    brand: str | None
    model_tokens: frozenset[str]
    capacities: tuple[tuple[str, float], ...]
    category: str | None
    normalized_title: str = ""

    @property
    def capacity_map(self) -> dict[str, float]:
        return dict(self.capacities)

    def match_key(self) -> str:
        """Stable grouping key across sources for the same physical product."""
        caps = ",".join(f"{u}:{v:g}" for u, v in sorted(self.capacities))
        models = ",".join(sorted(self.model_tokens))
        parts = [p for p in (self.brand, models, caps, self.category) if p]
        return "|".join(parts).replace(" ", "_") or f"unknown:{self.normalized_title[:64]}"


@dataclass
class MatchResult:
    kind: str  # exact | uncertain | none
    score: float
    reason: str
    shared_models: frozenset[str] = field(default_factory=frozenset)


def _detect_brand(text: str) -> str | None:
    for canonical, aliases in _BRAND_ALIASES.items():
        for alias in aliases:
            a = norm(alias)
            if not a:
                continue
            # word-boundary-ish match so "lg" does not match inside "lgxyz"
            if re.search(rf"(?<![a-z\u0600-\u06FF]){re.escape(a)}(?![a-z\u0600-\u06FF])", text):
                return canonical
    return None


def _detect_category(text: str) -> str | None:
    # Most specific / multi-word keywords first.
    #
    # Short keywords (<= 3 chars) must stand as whole words: a plain substring
    # test let «فر» (built-in oven) match inside «دونفره» and «سفری», so a
    # sleeping bag or a travel bag was classified as an oven and blocked from
    # advertising as a category conflict. Longer Persian stems keep substring
    # matching so suffixes still work («اتو بخار» inside «اتو بخاری»).
    best: tuple[int, str] | None = None
    for slug, kws in CATEGORY_KEYWORDS.items():
        for kw in kws:
            k = norm(kw)
            if not k:
                continue
            if len(k) <= 3:
                if not re.search(rf"(?<![\w\u0600-\u06FF]){re.escape(k)}(?![\w\u0600-\u06FF])", text):
                    continue
            elif k not in text:
                continue
            if best is None or len(k) > best[0]:
                best = (len(k), slug)
    return best[1] if best else None


def is_excluded(title: str) -> bool:
    """Word-boundary match so 'رم' (RAM) does not match inside 'کیلوگرم'."""
    t = norm(title)
    for kw in EXCLUDED_KEYWORDS:
        k = norm(kw)
        if not k:
            continue
        if re.search(rf"(?<![\w\u0600-\u06FF]){re.escape(k)}(?![\w\u0600-\u06FF])", t):
            return True
    return False


def _extract_model_tokens(text: str, brand: str | None) -> frozenset[str]:
    out: set[str] = set()

    # A code written right after "مدل" is a model even when it is all digits
    # ("مدل 2919") or mixed ("مدل RS62R5004M9").
    for match in re.finditer(r"(?:مدل|model)\s+([^\s,،]{1,20}(?:\s+[^\s,،]{1,20}){0,2})", text):
        for raw_token in match.group(1).split():
            token = raw_token.strip("._-").upper()
            if not token or _UNIT_TOKEN_RE.match(token) or token in _STOP_TOKENS:
                continue
            looks_like_code = (
                (token.isdigit() and len(token) >= 3)
                or (any(c.isdigit() for c in token) and any(c.isalpha() for c in token))
            )
            if looks_like_code:
                out.add(token)

    for raw in re.split(r"[\s,،;()/|\[\]]+", text):
        tok = raw.strip("._-")
        if not (3 <= len(tok) <= 20):
            continue
        if not _MODEL_TOKEN_RE.match(tok.upper()):
            continue
        has_digit = any(c.isdigit() for c in tok)
        has_alpha = any(c.isalpha() for c in tok)
        if not (has_digit and has_alpha):
            continue
        if _UNIT_TOKEN_RE.match(tok):
            continue
        if tok in _STOP_TOKENS:
            continue
        if brand and tok == brand:
            continue
        out.add(tok.upper())
    return frozenset(out)


def _extract_capacities(text: str) -> tuple[tuple[str, float], ...]:
    found: list[tuple[str, float]] = []
    for unit, rx in _UNIT_RE.items():
        for m in rx.finditer(text):
            try:
                val = float(m.group(1).replace(",", "."))
            except ValueError:
                continue
            if 0 < val < 100000:
                found.append((unit, val))
    # de-duplicate identical unit/value pairs
    seen: set[tuple[str, float]] = set()
    uniq = []
    for pair in found:
        if pair not in seen:
            seen.add(pair)
            uniq.append(pair)
    return tuple(uniq)


def build_identity(title: str) -> ProductIdentity:
    """Derive a comparable identity from a product title."""
    base = norm(title)
    brand = _detect_brand(base)
    models = _extract_model_tokens(base, brand)
    caps = _extract_capacities(base)
    cat = _detect_category(base)
    return ProductIdentity(brand=brand, model_tokens=models, capacities=caps,
                           category=cat, normalized_title=base)


# Words that describe packaging/marketing wording, never the product type.
_GENERIC_WORDS = {
    "مدل", "کد", "طرح", "اورجینال", "اصل", "اصلی", "جدید", "وارداتی", "نو",
    "فروش", "خرید", "ارسال", "گارانتی", "بسته", "بندی", "سایز", "رنگ", "سری",
    "لاین", "نسل", "نسخه", "تعداد", "عدد", "عددی", "دارای", "همراه", "مناسب",
    "مخصوص", "حرفه", "حرفه‌ای", "حرفه‌ای", "صنعتی", "خانگی", "دیجیتال",
    "هوشمند", "پرتابل", "قابل", "حمل", "لوازم", "قطعات", "یدکی", "تحویل",
    "پرداخت", "رایگان", "تخفیف", "ویژه", "شگفت", "انگیز", "درجه", "یک", "دو",
    "سه", "چهار", "پنج", "for", "with", "and", "the", "original", "genuine",
    "new", "pack", "set", "series", "model", "code", "size", "color", "warranty",
}


def _type_words(identity: ProductIdentity) -> frozenset[str]:
    """The product-type words of a title: «کیسه خواب», «چادر مسافرتی», «دمبل».

    A shared model code alone is not proof of identity: «ساعت دیواری کد TT4» and
    «چادر مسافرتی مدل TT4» once matched exactly and produced a fake 96%
    discount. Brand and category are vetoes, but they are often missing on both
    sides, so for brand-less products the type words must also agree.
    """
    words: set[str] = set()
    for raw in identity.normalized_title.split():
        tok = raw.strip("._-/|,،;()[]")
        if len(tok) < 3 or tok in _STOP_TOKENS or tok in _GENERIC_WORDS:
            continue
        if tok.upper() in identity.model_tokens:
            continue
        if not any(c.isalpha() for c in tok) or any(c.isdigit() for c in tok):
            continue
        words.add(tok)
    return frozenset(words)


def _type_conflict(a: ProductIdentity, b: ProductIdentity) -> bool:
    """Brand-less products with entirely different type words are not the same item."""
    if a.brand or b.brand:
        return False
    ta, tb = _type_words(a), _type_words(b)
    if not ta or not tb:
        return False
    return not (ta & tb)


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def compare_identities(a: ProductIdentity, b: ProductIdentity) -> MatchResult:
    """Compare two identities. Conservative: a hard veto always wins."""
    if a.brand and b.brand and a.brand != b.brand:
        return MatchResult("none", 0.0, "brand_mismatch")
    if a.category and b.category and a.category != b.category:
        return MatchResult("none", 0.0, "category_mismatch")

    # Capacity veto: same unit must agree (8 kg and 7 kg are different products).
    ca, cb = a.capacity_map, b.capacity_map
    for unit, va in ca.items():
        if unit in cb:
            vb = cb[unit]
            tol = max(0.02 * max(va, vb), 0.05)
            if abs(va - vb) > tol:
                return MatchResult("none", 0.0, f"capacity_mismatch:{unit}")

    shared = a.model_tokens & b.model_tokens
    jac = _jaccard(a.model_tokens, b.model_tokens)

    if a.model_tokens and b.model_tokens:
        if jac >= 0.5:
            if _type_conflict(a, b):
                return MatchResult("none", jac, "type_mismatch", shared)
            return MatchResult("exact", jac, "model_match", shared)
        if jac >= 0.2:
            return MatchResult("uncertain", jac, "partial_model_match", shared)
        return MatchResult("none", jac, "model_mismatch", shared)

    # No model codes on one side: brand + category + capacity can only be uncertain.
    if a.brand and b.brand and a.brand == b.brand:
        if ca and cb and any(u in cb for u in ca):
            return MatchResult("uncertain", 0.4, "brand_and_capacity_match", shared)
        return MatchResult("uncertain", 0.3, "brand_match_only", shared)

    return MatchResult("uncertain", 0.1, "insufficient_identity", shared)


def match_key(title: str) -> str:
    return build_identity(title).match_key()


# Persian labels used when turning an identity back into a search query.
_BRAND_FA: dict[str, str] = {
    "samsung": "سامسونگ", "lg": "ال جی", "bosch": "بوش", "siemens": "زیمنس",
    "whirlpool": "ویرپول", "electrolux": "الکترولوکس", "aeg": "ای ای جی",
    "brandt": "برانت", "ariston": "اریستون", "indesit": "ایندزیت",
    "beko": "بکو", "arcelik": "آرچلیک", "grundig": "گروندیگ",
    "toshiba": "توشیبا", "panasonic": "پاناسونیک", "sharp": "شارپ",
    "sony": "سونی", "xiaomi": "شیائومی", "tcl": "تی سی ال",
    "hisense": "هیسنس", "hitachi": "هیتاچی", "mitsubishi": "میتسوبیشی",
    "frigidaire": "فریجیدر", "haier": "هایر", "midea": "میدیا",
    "gree": "گری", "daikin": "دایکین", "carrier": "کریر", "general": "جنرال",
    "snova": "اسنوا", "pars": "پارس الکتریک",
}

_CATEGORY_FA: dict[str, str] = {
    "refrigerator": "یخچال فریزر", "freezer": "فریزر",
    "washing_machine": "ماشین لباسشویی", "dishwasher": "ماشین ظرفشویی",
    "gas_stove": "اجاق گاز", "oven": "فر", "microwave": "مایکروویو",
    "air_conditioner": "کولر گازی", "heating": "بخاری", "tv": "تلویزیون",
    "soundbar": "ساندبار", "vacuum_cleaner": "جاروبرقی",
    "air_fryer": "ایر فرایر", "coffee_maker": "قهوه ساز",
    "espresso_machine": "اسپرسو ساز", "tea_maker": "چای ساز",
    "food_processor": "غذاساز", "blender": "مخلوط کن", "iron": "اتو",
}


def search_query(title: str, max_model_tokens: int = 2) -> str:
    """A short, precise query for price-comparison sites.

    Sending the full product title (which carries height, depth, colour and
    warranty wording) makes Torob, Emalls and Technolife search badly. Brand +
    model code + category is what those sites index.
    """
    identity = build_identity(title)
    parts: list[str] = []
    if identity.brand:
        parts.append(_BRAND_FA.get(identity.brand)
                     or _BRAND_FA_EXTRA.get(identity.brand)
                     or identity.brand)
    models = [t for t in sorted(identity.model_tokens) if any(c.isalpha() for c in t)]
    category = _CATEGORY_FA.get(identity.category or "")
    if not identity.brand and not category:
        # Without a known brand or appliance category a bare model code is all
        # that survived: «MISHO1» and «SN-S4134» find nothing on the comparison
        # sites, while «کیسه خواب گلدن بیر» finds the product. The type words of
        # the title are the only usable query in that case.
        type_words = [
            w for w in identity.normalized_title.split()
            if len(w) >= 3 and w not in _STOP_TOKENS and w not in _GENERIC_WORDS
            and any(c.isalpha() for c in w) and not any(c.isdigit() for c in w)
            and w.upper() not in identity.model_tokens
        ][:3]
        parts.extend(type_words)
    parts.extend(models[:max_model_tokens])
    if category and not any(category.split()[0] in p for p in parts):
        parts.append(category)
    if len(parts) <= 1 and not models:
        # Nothing identifying survived: fall back to the leading title words.
        head = " ".join(identity.normalized_title.split()[:5])
        return head or identity.normalized_title[:60]
    return " ".join(p for p in parts if p).strip()
