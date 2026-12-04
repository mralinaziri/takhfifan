# توسعهٔ Adapter فروشگاه‌ها

هر فروشگاه یک ماژول مستقل در `app/sources/` است. هسته (pipeline، قیمت‌گذاری،
تشخیص تخفیف، رابط کاربری) هیچ دانشی از فروشگاه خاص ندارد.

---

## 1. قرارداد Adapter

همهٔ adapterها از `app.sources.base.BaseAdapter` ارث می‌برند:

```python
class BaseAdapter:
    name: str            # شناسهٔ یکتا و کوچک، مثل "myshop"
    display_name_fa: str # نام نمایشی در رابط کاربری
    kind: str            # "discovery" (محصول پیدا می‌کند) یا "verification" (قیمت تأیید می‌کند)

    def health_check(self) -> SourceStatus: ...
    def close(self) -> None: ...
```

### adapter کشف (Discovery)

اگر می‌خواهید محصولات یک فروشگاه وارد برنامه شوند:

```python
class MyShopAdapter(BaseAdapter):
    name = "myshop"
    display_name_fa = "فروشگاه من"
    kind = "discovery"

    def health_check(self) -> SourceStatus:
        ...

    def fetch_listings(self, max_pages: int = 2) -> list[Listing]:
        """لیستینگ‌های تازه را برگردان. کلید کشف عمومی است."""
        ...
```

`fetch_listings` تنها متدی است که pipeline برای adapterهای کشف عمومی صدا
می‌زند (`Pipeline._discover`). اگر متد نباشد، آن منبع هیچ محصولی تولید نمی‌کند.

ساختار `Listing` (در `app/sources/base.py`):

| فیلد | لازم | توضیح |
|---|---|---|
| `source` | ✅ | همان `name` |
| `external_id` | ✅ | شناسهٔ یکتای محصول در آن فروشگاه |
| `title` | ✅ | عنوان کامل محصول |
| `price` | ✅ | قیمت به **تومان** (عدد صحیح) |
| `url` | ⬜ | لینک محصول |
| `image_url` | ⬜ | تصویر |
| `original_price` | ⬜ | قیمت اعلامی فروشنده (فقط نمایش؛ مرجع تخفیف نیست) |
| `is_available` | ⬜ | موجودی (پیش‌فرض `True`) |
| `seller` | ⬜ | نام فروشنده |
| `category` / `brand` / `model` | ⬜ | برای دسته‌بندی و تطبیق |
| `specs` | ⬜ | دیکشنری مشخصات (`is_incredible` برای تخفیف ویژه) |

### adapter تأیید (Verification)

اگر فروشگاه فقط برای **تأیید قیمت بازار** استفاده می‌شود، می‌تواند هر یک از
این قراردادها را پیاده کند؛ pipeline هر کدام را که ببیند صدا می‌زند:

| متد | استفاده |
|---|---|
| `find_best_match(query) -> (product, score)` + `get_offers(product_id)` | مسیر شبیه ترب |
| `search_offers(query) -> list[MarketOffer]` | مسیر شبیه ایمالز |
| `search(query, max_pages)` + `fetch_offers(external_id)` | مسیر شبیه تکنولایف |

`MarketOffer` شامل `source`, `seller`, `price`, `is_available`, `warranty`,
`shipping_cost`, `url` و `observed_at` است.

> اگر متدهای تأیید را پیاده نکنید، برنامه باز هم کار می‌کند؛ فقط آن منبع در
> ساخت «قیمت مرجع بازار» شریک نمی‌شود.

---

## 2. قواعد اجباری

1. **HTTP از `HttpClient` استفاده کند** (نرخ محدود، تلاش مجدد، احترام به
   `Retry-After`).
2. **کپچا/بلاک دور زده نشود.** خطای `SourceError(..., SourceError.BLOCKED)`
   یا `RATE_LIMITED` را پرتاب کنید؛ برنامه آن را گزارش می‌کند.
3. **قیمت به تومان** برگردانده شود. اگر منبع ریال می‌دهد، تقسیم بر ۱۰ کنید
   (نمونه: `_rial_to_toman` در `digikala.py`).
4. **هیچ کلید یا رمزی** در adapter نباشد. اگر منبعی کلید لازم دارد، آن را با
   `app.env.value("MYSERVICE_API_KEY")` بخوانید و در `.env.example` مستند کنید.
5. **بدون وابستگی سنگین جدید** تا حد امکان؛ اگر لازم شد، در `requirements.txt`
   با توضیح اضافه کنید.

---

## 3. ثبت adapter در برنامه

سه جای کوچک:

1. **کشف خودکار در pipeline** — در `app/core/pipeline.py`، سازندهٔ `Pipeline`:

```python
self.adapters = {
    "digikala": DigikalaAdapter(),
    "technolife": TechnolifeAdapter(),
    "torob": TorobAdapter(),
    "emalls": EmallsAdapter(),
    "myshop": MyShopAdapter(),      # ← اضافه کنید
}
```

2. **سوئیچ تنظیمات** — در `app/config.py`:

```python
DEFAULTS["source_myshop"] = True
BOOL_KEYS.add("source_myshop")
```

و در `Settings.enabled_sources` جفت `("source_myshop", "myshop")` را اضافه
کنید.

3. **نام نمایشی در UI** (اختیاری) — `SOURCE_NAMES_FA` در `app/util`/UI و
   `app/ai/tools.py`، و کارت‌های صفحهٔ «تست اتصال» در
   `app/ui/pages_settings.py`.

هیچ تغییری در منطق قیمت، تشخیص تخفیف، پایگاه داده یا اعلان لازم نیست: محصول
جدید با `match_key` یکسان خودکار با همان محصول در منابع دیگر مقایسه می‌شود.

---

## 4. تست adapter

یک fixture از پاسخ واقعی (HTML/JSON) ذخیره کنید و parser را بدون شبکه تست کنید:

```python
# tests/test_adapters.py
def test_myshop_parses_card(fixture_text):
    adapter = MyShopAdapter()
    listings = adapter._parse(fixture_text)   # یا تابع خالص پارس
    assert listings[0].price == 12_500_000
    assert listings[0].external_id == "12345"
```

قواعد:

- تست شبکه‌ای ننویسید؛ CI ممکن است دسترسی نداشته باشد.
- برای هر منبع، تست «قیمت ریالی به تومان تبدیل شد» و «کارت ناقص نادیده
  گرفته شد» ارزش دارد.

---

## 5. نمونهٔ کامل (کوتاه)

```python
"""Example store adapter — public product list."""
from __future__ import annotations

import logging

from app.sources.base import BaseAdapter, HttpClient, Listing, SourceError, SourceStatus

log = logging.getLogger("takhfifan.sources.example")
API = "https://api.example-shop.test/v1/products"


class ExampleShopAdapter(BaseAdapter):
    name = "example"
    display_name_fa = "فروشگاه نمونه"
    kind = "discovery"

    def __init__(self, http: HttpClient | None = None):
        super().__init__(http)

    def health_check(self) -> SourceStatus:
        try:
            payload = self.http.get_json(API, params={"page": 1})
        except SourceError as exc:
            return SourceStatus(False, 0, exc.message_fa, str(exc), 0)
        items = payload.get("items") or []
        return SourceStatus(True, 0, "اتصال برقرار است", f"{len(items)} کالا", len(items))

    def fetch_listings(self, max_pages: int = 2) -> list[Listing]:
        out: list[Listing] = []
        for page in range(1, max_pages + 1):
            payload = self.http.get_json(API, params={"page": page})
            items = payload.get("items") or []
            if not items:
                break
            for item in items:
                if not item.get("title") or not item.get("price"):
                    continue
                out.append(Listing(
                    source=self.name,
                    external_id=str(item["id"]),
                    title=item["title"],
                    url=item.get("url"),
                    price=int(item["price"]),
                    is_available=bool(item.get("in_stock", True)),
                    seller=item.get("seller"),
                ))
        return out
```

این adapter را در `Pipeline` ثبت کنید و در `config.py` سوئیچش را اضافه کنید؛
از این نقطه به بعد محصولات آن در داشبورد، تاریخچه قیمت و مقایسه ظاهر می‌شوند.
