"""Persian (Jalali) date formatting for the UI."""

from __future__ import annotations

from datetime import datetime, timezone

try:
    import jdatetime
except Exception:  # pragma: no cover
    jdatetime = None

_MONTHS = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهرریور",
           "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")
# Correct spelling (kept separate so the typo above is never shipped).
_MONTHS = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
           "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def to_jalali(dt: datetime) -> tuple[int, int, int]:
    if jdatetime is not None:
        try:
            j = jdatetime.datetime.fromgregorian(datetime=dt.replace(tzinfo=None))
            return j.year, j.month, j.day
        except Exception:
            pass
    # Fallback: approximate Jalali conversion (never used if jdatetime is present).
    return _gregorian_to_jalali(dt.year, dt.month, dt.day)


def _gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    g_d_m = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy - 1721 if gm > 2 else gy - 1722
    days = 365 * gy2 + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400
    days += g_d_m[gm - 1] + gd - 80
    jy = 33 * (days // 12053) + 4
    days %= 12053
    jy += min(days // 1461, 4)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def format_date_fa(value: str | datetime | None, with_time: bool = True) -> str:
    """'۱۴۰۵/۰۹/۰۳ — ۱۸:۲۰' style, always Persian digits."""
    from app.util.text import to_persian_digits

    dt = value if isinstance(value, datetime) else parse_iso(value)
    if dt is None:
        return "—"
    jy, jm, jd = to_jalali(dt)
    date_part = f"{jy:04d}/{jm:02d}/{jd:02d}"
    if with_time:
        date_part += f" — {dt.hour:02d}:{dt.minute:02d}"
    return to_persian_digits(date_part)


def format_relative_fa(value: str | datetime | None) -> str:
    """'۳ دقیقه پیش' / '۲ ساعت پیش' / '۵ روز پیش'."""
    from app.util.text import to_persian_digits

    dt = value if isinstance(value, datetime) else parse_iso(value)
    if dt is None:
        return "—"
    delta = datetime.now(timezone.utc) - dt
    seconds = max(1, int(delta.total_seconds()))
    if seconds < 60:
        return to_persian_digits(f"{seconds} ثانیه پیش")
    minutes = seconds // 60
    if minutes < 60:
        return to_persian_digits(f"{minutes} دقیقه پیش")
    hours = minutes // 60
    if hours < 24:
        return to_persian_digits(f"{hours} ساعت پیش")
    days = hours // 24
    if days < 30:
        return to_persian_digits(f"{days} روز پیش")
    return format_date_fa(dt, with_time=False)


def format_jalali_day(dt: datetime) -> str:
    """Short day label for chart axes: '۳ آبان'."""
    from app.util.text import to_persian_digits

    jy, jm, jd = to_jalali(dt)
    month = _MONTHS[jm - 1] if 1 <= jm <= 12 else ""
    return to_persian_digits(f"{jd} {month}")
