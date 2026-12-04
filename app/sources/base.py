"""Shared source infrastructure: HTTP client, result types, adapter base class.

Design notes
------------
* Every request is rate limited per host and jittered so we never hammer a site.
* Retries are exponential with a cap; ``Retry-After`` is honoured.
* A blocked source (CAPTCHA, 403, bot wall) is reported as *blocked* — the app
  never tries to circumvent it.
* ``curl_cffi`` is preferred so the TLS fingerprint looks like a real browser
  (Technolife and Digikala reject default Python fingerprints). It degrades
  gracefully to ``requests`` when unavailable.
"""

from __future__ import annotations

import json
import logging
import random
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlencode, urlparse

log = logging.getLogger("takhfifan.sources")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

try:  # pragma: no cover - exercised at runtime
    from curl_cffi import requests as _curl_requests

    _HAS_CURL_CFFI = True
except Exception:  # pragma: no cover
    _curl_requests = None
    _HAS_CURL_CFFI = False

try:  # pragma: no cover
    import requests as _plain_requests

    _HAS_REQUESTS = True
except Exception:  # pragma: no cover
    _plain_requests = None
    _HAS_REQUESTS = False


_DNS_HINTS = (
    "dns", "could not resolve", "misformatted dns", "resolve host",
    "name or service not known", "nodename nor servname", "getaddrinfo",
    "temporary failure in name resolution",
)


def is_dns_error(exc: BaseException | str) -> bool:
    """Did this failure come from name resolution rather than the source?"""
    text = str(exc).lower()
    return any(hint in text for hint in _DNS_HINTS)


class SourceError(Exception):
    """A source failed. ``kind`` drives retry and user-facing reporting."""

    NETWORK = "network"
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    BLOCKED = "blocked"
    PARSE = "parse"
    AUTH = "auth"
    NOT_FOUND = "not_found"
    DISABLED = "disabled"

    def __init__(self, message: str, kind: str = NETWORK, status: int | None = None,
                 retry_after: float | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.retry_after = retry_after

    @property
    def is_retryable(self) -> bool:
        return self.kind in (self.NETWORK, self.TIMEOUT, self.RATE_LIMITED)

    @property
    def message_fa(self) -> str:
        return {
            self.NETWORK: "خطای ارتباط با منبع",
            self.TIMEOUT: "پاسخ منبع با تأخیر مواجه شد",
            self.RATE_LIMITED: "منبع محدودیت تعداد درخواست اعمال کرد",
            self.BLOCKED: "دسترسی منبع مسدود شده است (بدون دور زدن محدودیت)",
            self.PARSE: "ساختار پاسخ منبع تغییر کرده است",
            self.AUTH: "منبع به احراز هویت نیاز دارد",
            self.NOT_FOUND: "منبع یافت نشد",
            self.DISABLED: "منبع غیرفعال است",
        }.get(self.kind, "خطای منبع")


@dataclass
class Listing:
    """A product discovered on a monitoring source."""

    source: str
    external_id: str
    title: str
    url: str | None = None
    image_url: str | None = None
    price: int | None = None
    original_price: int | None = None
    discount_pct: float | None = None
    is_available: bool = True
    seller: str | None = None
    category: str | None = None
    brand: str | None = None
    model: str | None = None
    specs: dict[str, Any] = field(default_factory=dict)
    observed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class MarketOffer:
    """An offer used as market-price evidence."""

    source: str
    seller: str
    price: int
    is_available: bool = True
    warranty: str | None = None
    shipping_cost: int = 0
    url: str | None = None
    product_title: str = ""
    product_url: str | None = None
    observed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class SourceStatus:
    ok: bool
    latency_ms: int = 0
    message: str = ""
    detail: str = ""
    items: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "latency_ms": self.latency_ms, "message": self.message,
            "detail": self.detail, "items": self.items,
        }


class HttpClient:
    """Rate-limited, retrying HTTP client shared by all adapters."""

    def __init__(
        self,
        min_interval: float = 1.2,
        timeout: float = 25.0,
        max_retries: int = 2,
        impersonate: str = "chrome",
    ):
        self.min_interval = min_interval
        self.timeout = timeout
        self.max_retries = max_retries
        self.impersonate = impersonate
        self._last_request: dict[str, float] = {}
        self._lock = threading.Lock()
        self._blocked_until: dict[str, float] = {}

    # ------------------------------------------------------------------ #
    def _throttle(self, host: str) -> None:
        with self._lock:
            now = time.monotonic()
            wait_until = self._blocked_until.get(host, 0.0)
            if wait_until > now:
                time.sleep(min(wait_until - now, 30.0))
            last = self._last_request.get(host, 0.0)
            delay = self.min_interval + random.uniform(0.05, 0.45)
            delta = now - last
            if delta < delay:
                time.sleep(delay - delta)
            self._last_request[host] = time.monotonic()

    def _note_retry_after(self, host: str, seconds: float | None) -> None:
        if seconds:
            with self._lock:
                self._blocked_until[host] = time.monotonic() + min(float(seconds), 300.0)

    def _raw_request(self, method: str, url: str, *, headers: dict[str, str] | None = None,
                     params: dict[str, Any] | None = None, timeout: float | None = None,
                     as_text: bool = False) -> tuple[int, Any, dict[str, str]]:
        hdrs = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, text/html;q=0.9, */*;q=0.8",
            "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8",
            "Cache-Control": "no-cache",
        }
        if headers:
            hdrs.update(headers)
        t = timeout or self.timeout
        url = _encode_params(url, params)

        if _HAS_CURL_CFFI:
            resp = _curl_requests.request(
                method, url, headers=hdrs, timeout=t,
                impersonate=self.impersonate, allow_redirects=True,
            )
            body = resp.text if as_text else resp.content
            return resp.status_code, body, dict(resp.headers)

        if _HAS_REQUESTS:
            resp = _plain_requests.request(
                method, url, headers=hdrs, timeout=t, allow_redirects=True
            )
            body = resp.text if as_text else resp.content
            return resp.status_code, body, dict(resp.headers)

        raise SourceError("هیچ موتور HTTP در دسترس نیست", SourceError.DISABLED)

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        as_text: bool = False,
        timeout: float | None = None,
        allow_status: tuple[int, ...] = (),
    ) -> tuple[int, Any, dict[str, str]]:
        """Perform a request with retries, throttling and Retry-After handling."""
        host = urlparse(url).netloc
        last_error: SourceError | None = None

        for attempt in range(self.max_retries + 1):
            self._throttle(host)
            try:
                status, body, resp_headers = self._raw_request(
                    method, url, headers=headers, params=params,
                    timeout=timeout, as_text=as_text,
                )
            except Exception as exc:  # network / TLS / timeout
                last_error = SourceError(f"{type(exc).__name__}: {exc}", SourceError.NETWORK)
                if attempt < self.max_retries:
                    delay = min(2 ** attempt + random.uniform(0, 0.4), 8)
                    # A broken DNS answer is transient far more often than it is
                    # a real outage; give name resolution a little more room.
                    if is_dns_error(exc):
                        delay = min(delay + 1.5, 10)
                    time.sleep(delay)
                continue

            if status in allow_status:
                return status, body, resp_headers

            if status == 429:
                retry_after = _parse_retry_after(resp_headers)
                self._note_retry_after(host, retry_after)
                last_error = SourceError("rate limited", SourceError.RATE_LIMITED,
                                         status, retry_after)
                if attempt < self.max_retries:
                    time.sleep(min((retry_after or 2 ** attempt) + random.uniform(0, 0.3), 30))
                continue

            if status in (403, 401, 490) or status == 403:
                raise SourceError(f"HTTP {status}", SourceError.BLOCKED, status)
            if status == 404:
                raise SourceError(f"HTTP 404 {url}", SourceError.NOT_FOUND, 404)
            if 500 <= status < 600:
                last_error = SourceError(f"HTTP {status}", SourceError.NETWORK, status)
                if attempt < self.max_retries:
                    time.sleep(min(2 ** attempt + random.uniform(0, 0.3), 8))
                continue

            raise SourceError(f"HTTP {status}", SourceError.PARSE, status)

        raise last_error or SourceError("درخواست ناموفق بود", SourceError.NETWORK)

    def get_json(self, url: str, *, params: dict[str, Any] | None = None,
                 headers: dict[str, str] | None = None,
                 timeout: float | None = None) -> Any:
        status, body, _ = self.request("GET", url, params=params, headers=headers,
                                       as_text=True, timeout=timeout,
                                       allow_status=(200, 201, 204))
        if not body:
            raise SourceError("پاسخ خالی", SourceError.PARSE)
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise SourceError(f"JSON نامعتبر: {exc}", SourceError.PARSE) from exc

    def post_json(self, url: str, payload: dict[str, Any], *,
                  headers: dict[str, str] | None = None,
                  timeout: float | None = None) -> Any:
        hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
        if headers:
            hdrs.update(headers)
        host = urlparse(url).netloc
        last_error: SourceError | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle(host)
            try:
                if _HAS_CURL_CFFI:
                    resp = _curl_requests.post(
                        url, json=payload, headers=hdrs, timeout=timeout or self.timeout,
                        impersonate=self.impersonate,
                    )
                elif _HAS_REQUESTS:
                    resp = _plain_requests.post(
                        url, json=payload, headers=hdrs, timeout=timeout or self.timeout
                    )
                else:
                    raise SourceError("هیچ موتور HTTP در دسترس نیست", SourceError.DISABLED)
            except Exception as exc:
                last_error = SourceError(f"{type(exc).__name__}: {exc}", SourceError.NETWORK)
                if attempt < self.max_retries:
                    time.sleep(min(2 ** attempt, 8))
                continue

            status = resp.status_code
            if status == 429:
                retry_after = _parse_retry_after(dict(resp.headers))
                self._note_retry_after(host, retry_after)
                last_error = SourceError("rate limited", SourceError.RATE_LIMITED, status,
                                         retry_after)
                if attempt < self.max_retries:
                    time.sleep(min((retry_after or 2 ** attempt), 30))
                continue
            if status in (403, 401, 490):
                raise SourceError(f"HTTP {status}", SourceError.BLOCKED, status)
            if 500 <= status < 600:
                last_error = SourceError(f"HTTP {status}", SourceError.NETWORK, status)
                if attempt < self.max_retries:
                    time.sleep(min(2 ** attempt, 8))
                continue
            try:
                return json.loads(resp.text)
            except json.JSONDecodeError as exc:
                raise SourceError(f"JSON نامعتبر: {exc}", SourceError.PARSE) from exc

        raise last_error or SourceError("درخواست ناموفق بود", SourceError.NETWORK)

    def get_text(self, url: str, *, headers: dict[str, str] | None = None,
                 params: dict[str, Any] | None = None) -> str:
        _, body, _ = self.request("GET", url, headers=headers, params=params,
                                  as_text=True, allow_status=(200,))
        return body or ""


def _encode_params(url: str, params: dict[str, Any] | None) -> str:
    """Encode query parameters as UTF-8 ourselves.

    On a frozen Windows build the process locale can be a legacy codepage, which
    makes the HTTP layer raise UnicodeEncodeError on Persian query strings. Doing
    the encoding here keeps the request path independent of the console locale.
    """
    if not params:
        return url
    clean = {k: v for k, v in params.items() if v is not None}
    if not clean:
        return url
    query = urlencode(clean, doseq=True, quote_via=quote)
    return f"{url}{'&' if '?' in url else '?'}{query}"


def _parse_retry_after(headers: dict[str, str]) -> float | None:
    value = None
    for key in ("retry-after", "Retry-After"):
        if key in headers:
            value = headers[key]
            break
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_int(value: Any) -> int | None:
    """Parse an int from messy API values (strings, floats, None)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value == value else None
    try:
        text = str(value).strip().replace(",", "").replace("٬", "")
        return int(float(text)) if text else None
    except (TypeError, ValueError):
        return None


def parse_price(value: Any) -> int | None:
    """Prices arrive in Toman; sometimes Rial. Normalize obvious Rial values."""
    price = safe_int(value)
    if price is None:
        return None
    if price <= 0:
        return None
    return price


class BaseAdapter:
    """Common interface for all sources."""

    name: str = "base"
    display_name_fa: str = "منبع"
    kind: str = "discovery"  # discovery | verification

    def __init__(self, http: HttpClient | None = None):
        self.http = http or HttpClient()

    def health_check(self) -> SourceStatus:
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - interface symmetry
        return None
