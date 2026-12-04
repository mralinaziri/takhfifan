"""Emalls adapter — market-price evidence from a JavaScript-rendered site.

Verified behaviour (2026-11-25)
-------------------------------
Emalls serves its price list as a JavaScript page: a plain HTTP request returns
no product rows at all. The search route is a Persian path::

    https://emalls.ir/لیست-قیمت~skey~{query}

Rendered cards use these selectors (confirmed in the live DOM)::

    .product-block
        .prd-name     product title
        .prd-price    price, e.g. "۶۶۵,۶۰۰,۰۰۰" or "۶۶۵,۶۰۰,۰۰۰ ۶۳۳,۹۰۰,۰۰۰"
        .shop-name    "خرید از <shop>"

So this adapter drives a real browser through Playwright, reusing the Edge or
Chrome already installed on Windows (no browser download is needed) and only
falling back to Playwright's bundled Chromium. It is a *secondary* verifier: it
is never the sole evidence for a confirmed deal, and a failure is reported as
such instead of returning invented numbers.
"""

from __future__ import annotations

import atexit
import re
import threading
from typing import Any
from urllib.parse import quote

from app.sources.base import (
    BaseAdapter,
    HttpClient,
    MarketOffer,
    SourceError,
    SourceStatus,
    parse_price,
)

SITE = "https://emalls.ir"
# The search route is a Persian path; keep it percent-encoded so the URL stays
# pure ASCII (a frozen build can mangle raw non-ASCII URLs).
_SEARCH_PREFIX = quote("لیست-قیمت~skey~")
_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_NUMBER_RE = re.compile(r"[\d۰-۹٠-٩][\d۰-۹٠-٩,٬]{2,}")

# Playwright's sync API is not thread safe; one renderer, one lock.
_LOCK = threading.RLock()

# One browser for the whole process. Launching a browser *per query* cost
# 20-40 seconds per product, which made a scan take longer than the scan
# interval and effectively stopped new discounts from being found.
_PW = None
_BROWSER = None
_CONTEXT = None


def _playwright():
    global _PW
    if _PW is not None:
        return _PW
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # pragma: no cover - optional dependency
        raise SourceError(
            "موتور رندر ایمالز (Playwright) نصب نیست", SourceError.DISABLED
        ) from exc
    try:
        _PW = sync_playwright().start()
    except Exception as exc:  # pragma: no cover
        raise SourceError(
            f"راه‌اندازی موتور رندر ایمالز ناموفق بود ({type(exc).__name__}: {exc})",
            SourceError.DISABLED,
        ) from exc
    return _PW


def _context():
    """A live browser context, launched once and reused by every query."""
    global _BROWSER, _CONTEXT
    if _CONTEXT is not None and _BROWSER is not None and _BROWSER.is_connected():
        return _CONTEXT
    _CONTEXT = None
    _BROWSER = None
    pw = _playwright()
    launch_errors: list[str] = []
    for kwargs in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
        try:
            _BROWSER = pw.chromium.launch(headless=True, **kwargs)
            break
        except Exception as exc:  # noqa: BLE001
            launch_errors.append(f"{kwargs or 'chromium'}: {type(exc).__name__}: {exc}"[:160])
    if _BROWSER is None:
        raise SourceError(
            "مرورگر برای رندر ایمالز در دسترس نیست (" + "; ".join(launch_errors) + ")",
            SourceError.DISABLED,
        )
    try:
        _CONTEXT = _BROWSER.new_context(locale="fa-IR")
    except Exception as exc:  # noqa: BLE001
        raise SourceError(
            f"ساخت صفحه ایمالز ناموفق بود ({type(exc).__name__}: {exc})",
            SourceError.DISABLED,
        ) from exc
    return _CONTEXT


def shutdown_browser() -> None:
    """Close the shared renderer (called on application shutdown)."""
    global _PW, _BROWSER, _CONTEXT
    with _LOCK:
        for obj in (_CONTEXT, _BROWSER, _PW):
            try:
                if obj is not None:
                    obj.close() if obj is _CONTEXT else obj.stop() if obj is _PW else obj.close()
            except Exception:  # pragma: no cover
                pass
        _CONTEXT = None
        _BROWSER = None
        _PW = None


atexit.register(shutdown_browser)

_EXTRACT_JS = """
() => {
  const out = [];
  document.querySelectorAll('.product-block').forEach(card => {
    const nameEl = card.querySelector('.prd-name');
    const priceEl = card.querySelector('.prd-price');
    // Two card layouts exist: one carries .shop-name, the other only the
    // "خرید از <shop>" button. Without this fallback the price of every card on
    // that variant was thrown away (0 offers -> «قیمت مرجع در دسترس نیست»).
    const shopEl = card.querySelector('.shop-name')
                || card.querySelector('.btn-buyshop')
                || card.querySelector('.btn-see');
    if (!priceEl) return;
    const link = card.querySelector('a[href]');
    out.push({
      title: nameEl ? nameEl.innerText.trim() : '',
      price: priceEl.innerText.trim(),
      shop: shopEl ? shopEl.innerText.trim() : '',
      href: link ? link.getAttribute('href') : null
    });
  });
  return out;
}
"""


class EmallsAdapter(BaseAdapter):
    name = "emalls"
    display_name_fa = "ایمالز"
    kind = "verification"

    def __init__(self, http: HttpClient | None = None, timeout_ms: int = 30_000):
        super().__init__(http)
        self.timeout_ms = timeout_ms

    def close(self) -> None:
        """Keep the shared renderer open; it is reused by later scans."""

    # ------------------------------------------------------------------ #
    def health_check(self) -> SourceStatus:
        import time

        start = time.perf_counter()
        try:
            text = self.http.get_text(SITE)
            ms = int((time.perf_counter() - start) * 1000)
            ok = bool(text) and len(text) > 2000
            return SourceStatus(ok, ms, "اتصال برقرار است" if ok else "پاسخ نامعتبر",
                                f"{len(text)} بایت", 1 if ok else 0)
        except SourceError as exc:
            return SourceStatus(False, int((time.perf_counter() - start) * 1000),
                                exc.message_fa, str(exc), 0)
        except Exception as exc:  # pragma: no cover
            return SourceStatus(False, int((time.perf_counter() - start) * 1000),
                                "خطای ناشناخته", str(exc), 0)

    # ------------------------------------------------------------------ #
    def search_offers(self, query: str) -> list[MarketOffer]:
        """Render the Emalls price list for ``query`` and read its offers.

        Emalls answers 404 for queries it has no product page for (typically a
        bare model code), so the query is retried in progressively simpler forms.
        An empty list means "no evidence", which is not an error.
        """
        for candidate in _query_variants(query):
            cards = self._render_search(candidate)
            offers = [offer for card in cards if (offer := self._to_offer(card, query))]
            if offers:
                return offers
        return []

    def _render_search(self, query: str) -> list[dict[str, Any]]:
        url = f"{SITE}/{_SEARCH_PREFIX}{quote(query)}"
        with _LOCK:
            context = _context()
            page = None
            try:
                page = context.new_page()
                response = page.goto(url, timeout=self.timeout_ms,
                                     wait_until="domcontentloaded")
                if response is not None and response.status == 404:
                    return []  # nothing on Emalls for this query
                # The list renders client-side; wait for the real card markup
                # instead of guessing a fixed delay.
                try:
                    page.wait_for_selector(".product-block", timeout=8_000)
                except Exception:  # noqa: BLE001
                    page.wait_for_timeout(1500)
                # Cards (and their prices) are injected progressively; the page
                # returns an empty shell until it is scrolled into view.
                page.mouse.wheel(0, 2000)
                page.wait_for_timeout(900)
                cards = page.evaluate(_EXTRACT_JS) or []
                if not cards:
                    # One quick retry: Emalls occasionally answers with a
                    # near-empty shell under load.
                    page.reload(timeout=self.timeout_ms, wait_until="domcontentloaded")
                    try:
                        page.wait_for_selector(".product-block", timeout=5_000)
                    except Exception:  # noqa: BLE001
                        pass
                    cards = page.evaluate(_EXTRACT_JS) or []
                return cards
            except SourceError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise SourceError(
                    f"بارگذاری صفحه ایمالز ناموفق بود ({type(exc).__name__})",
                    SourceError.NETWORK,
                ) from exc
            finally:
                if page is not None:
                    try:
                        page.close()
                    except Exception:  # pragma: no cover
                        pass

    # ------------------------------------------------------------------ #
    def _to_offer(self, card: dict[str, Any], query: str) -> MarketOffer | None:
        price = _last_price(card.get("price") or "")
        shop = _clean_shop(card.get("shop") or "")
        if not price or not shop:
            return None
        title = str(card.get("title") or "").strip()
        href = card.get("href")
        if href and str(href).startswith("/"):
            href = SITE + str(href)
        return MarketOffer(
            source=self.name,
            seller=shop,
            price=price,
            is_available=True,
            product_title=title or query,
            product_url=href if href and str(href).startswith("http") else None,
        )

    def parse_offers_html(self, html: str, query: str = "") -> list[MarketOffer]:
        """Offline parser used by tests: same selectors, from saved HTML."""
        try:
            from bs4 import BeautifulSoup
        except Exception:  # pragma: no cover
            return []

        soup = BeautifulSoup(html, "html.parser")
        offers: list[MarketOffer] = []
        for card in soup.select(".product-block"):
            payload = {
                "title": _text(card.select_one(".prd-name")),
                "price": _text(card.select_one(".prd-price")),
                "shop": _text(card.select_one(".shop-name")),
                "href": (card.select_one("a[href]") or {}).get("href")
                if card.select_one("a[href]") else None,
            }
            offer = self._to_offer(payload, query)
            if offer:
                offers.append(offer)
        return offers


def _query_variants(query: str) -> list[str]:
    """The query, then simpler forms Emalls can still answer.

    "ایکس ویژن HB470-WI/SI یخچال فریزر" 404s, while "ایکس ویژن یخچال فریزر"
    returns a usable page.
    """
    words = [w for w in str(query).replace("/", " ").split() if w]
    variants = [query]
    without_codes = [w for w in words if not any(c.isdigit() for c in w)]
    if without_codes and without_codes != words:
        variants.append(" ".join(without_codes))
    if len(without_codes) > 2:
        variants.append(" ".join(without_codes[-2:]))
    seen: set[str] = set()
    out: list[str] = []
    for variant in variants:
        variant = variant.strip()
        if variant and variant not in seen:
            seen.add(variant)
            out.append(variant)
    return out


def _text(node: Any) -> str:
    if node is None:
        return ""
    return " ".join(node.get_text(" ", strip=True).split())


def _last_price(text: str) -> int | None:
    """The final (discounted) price is the last number in the price box."""
    numbers = _NUMBER_RE.findall(str(text))
    if not numbers:
        return None
    raw = numbers[-1].translate(_PERSIAN_DIGITS).replace(",", "").replace("٬", "")
    return parse_price(raw)


def _clean_shop(text: str) -> str:
    """'خرید ‌از یخچال شاپ' -> 'یخچال شاپ' (also handles the ZWNJ spelling)."""
    cleaned = " ".join(str(text).replace("\u200c", " ").split())
    cleaned = re.sub(r"^خرید\s*از\s*", "", cleaned)
    return cleaned.strip()[:80]
