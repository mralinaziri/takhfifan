# تخفیفیان — Takhfifan

**Open-source price tracker, price comparison and real-discount finder.**

یک ردیاب قیمت متن‌باز برای فروشگاه‌های آنلاین: قیمت محصولات را دنبال می‌کند،
قیمت چند منبع را با هم مقایسه می‌کند و **تخفیف واقعی را از تخفیف صوری جدا** می‌کند.

> ⚠️ این پروژه به هیچ فروشگاه، برند یا شرکت خاصی وابسته نیست. منابع قیمت،
> **ماژول‌های مستقل** (Adapter) هستند و افزودن منبع جدید نیازی به تغییر هسته ندارد.

---

## فهرست / Table of contents

- [معرفی فارسی](#معرفی-فارسی)
- [English](#english)
- [نصب و اجرا](#نصب-و-اجرا)
- [تنظیمات و APIها](#تنظیمات-و-apiها)
- [افزودن فروشگاه جدید](#افزودن-فروشگاه-جدید)
- [مشارکت](#مشارکت)
- [امنیت و حریم خصوصی](#امنیت-و-حریم-خصوصی)
- [مجوز](#مجوز)

---

## معرفی فارسی

### هدف پروژه

فروشگاه‌ها اغلب قیمت «قبل از تخفیف» را چنان بزرگ نشان می‌دهند که هر عددی تخفیف
به نظر برسد. تخفیفیان مرجع تخفیف را از **قیمت واقعی بازار** می‌سازد، نه از عددی که
فروشنده اعلام می‌کند: قیمت‌های جمع‌آوری‌شده از منابع مختلف، فیلتر می‌شوند و
«کمترین قیمت معتبر بازار» مبنای محاسبه قرار می‌گیرد.

### قابلیت‌ها

- **ردیابی قیمت محصولات** با اسکن دوره‌ای منابع و ثبت تاریخچه در SQLite.
- **مقایسه قیمت بین منابع**: قیمت هر منبع در کنار قیمت مرجع نمایش داده می‌شود.
- **تشخیص تخفیف واقعی و صوری**: آستانه تأییدشده/نیازمند بررسی، بر پایه کمترین
  قیمت معتبر بازار و میانه تاریخی قیمت‌ها.
- **تاریخچه قیمت** با نمودار و محاسبه میانه تاریخی.
- **شناسایی تغییرات قیمت** و اعلان فقط برای تغییر معنادار (نه تکرار).
- **بررسی موجودی** بر اساس وضعیت اعلام‌شده هر منبع.
- **رتبه‌بندی فرصت‌های خرید** (تأییدشده / نیازمند بررسی) با دلایل فارسی.
- **سیستم هشدار**: اعلان ویندوز (Toast) و تلگرام، با ضدفقیقه‌سازی (dedupe).
- **داشبورد مدیریت محصولات**: آمار، فهرست محصولات، جزئیات، خاموش/روشن کردن
  پایش هر محصول، فهرست سیاه فروشندگان.
- **مدیریت منابع اطلاعاتی**: فعال/غیرفعال کردن هر منبع و تست اتصال زنده.
- **دستیار هوشمند عیب‌یابی** (اختیاری): چت با یک سرویس سازگار با OpenAI برای
  خواندن وضعیت، لاگ‌ها، بستن اسکن‌های گیرکرده و تست منابع.

### تصاویر برنامه

> تصاویر از اجرای واقعی برنامه گرفته شده‌اند. برای نمایش قابلیت‌ها، داده‌های
> داخل تصاویر **نمونه** و ساختگی‌اند.

![داشبورد تخفیفیان](docs/screenshots/dashboard.png)

![فهرست تخفیف‌های تأییدشده](docs/screenshots/deals.png)

![تنظیمات منابع و آستانه‌ها](docs/screenshots/settings.png)

### معماری

```
منابع قیمت (Adapter)  →  Pipeline  →  تشخیص تخفیف  →  اعلان
   digikala / technolife / torob / emalls            ویندوز / تلگرام
            ↓                 ↓
         raw offers      SQLite (products, offers,
                         price_snapshots, deals, ...)
                              ↓
                         رابط کاربری Qt
```

جزئیات کامل: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

### تکنولوژی‌ها

| لایه | فناوری |
|---|---|
| رابط کاربری | PySide6 (Qt 6)، RTL فارسی، فونت Vazirmatn |
| ذخیره‌سازی | SQLite (WAL)، بدون سرور |
| دریافت داده | `curl_cffi`، `beautifulsoup4`، `lxml`، `playwright` (برای منابع JS-محور) |
| اعلان | `winotify` / Qt tray / Telegram Bot API |
| بسته‌بندی | PyInstaller + NSIS |
| تست | pytest |

---

## English

**Takhfifan** is a desktop price tracker that watches products across several
online stores, keeps a local price history, and decides whether a "discount" is
real. The reference price is the cheapest verified market price (and the
historical market median), **never** the crossed-out number printed by the shop.

### Features

- Periodic price scraping with per-product price history (SQLite).
- Cross-store price comparison with a per-source price breakdown.
- Real vs. fake discount detection (`confirmed` / `potential` / `none`).
- Price-change and availability tracking with duplicate-suppressed alerts.
- Ranked buying opportunities with human-readable (Persian) reasons.
- Notifications: Windows toasts and Telegram.
- Dashboard: products, detail view with price chart, per-product monitoring
  switch, seller blocklist, source self-test, logs, backups.
- Pluggable store adapters: adding a store does not touch the core.
- Optional AI diagnostics assistant (any OpenAI-compatible endpoint).

### What this project is **not**

- Not a web service: it is a local desktop application with no accounts.
- Not affiliated with, endorsed by, or specific to any store.
- No scraping bypass: a captcha/block is reported, never circumvented.

### Requirements

- Python **3.11+** (3.12 recommended)
- Windows 10/11 for the complete experience (tray, toasts, DPAPI secret storage).
  Linux/macOS run the same app with degraded tray/notification support.
- Internet access to the configured sources. Iranian price sources may require
  a connection that can reach them.

---

## نصب و اجرا

```bash
git clone https://github.com/<your-user>/takhfifan.git
cd takhfifan

python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
python -m playwright install chromium   # only needed by the Emalls adapter

python -m app.main
```

گزینه‌های خط فرمان:

| گزینه | کار |
|---|---|
| `--minimized` | شروع در سینی سیستم |
| `--autostart` | حالت اجرای خودکار ویندوز |
| `--debug` | لاگ کامل |

داده‌ها (پایگاه داده، لاگ‌ها، پشتیبان‌ها، رازها) به‌صورت پیش‌فرض در
`%LOCALAPPDATA%\Takhfifan` (ویندوز)، `~/Library/Application Support/Takhfifan`
(مک) و `~/.local/share/Takhfifan` (لینوکس) ذخیره می‌شوند. با
`TAKHFIFAN_DATA_DIR` می‌توان مسیر را عوض کرد.

اجرای تست‌ها:

```bash
python -m pytest -q
```

راهنمای کامل نصب: [docs/INSTALL.md](docs/INSTALL.md) ·
راهنمای کاربر: [docs/USER_GUIDE_FA.md](docs/USER_GUIDE_FA.md)

---

## تنظیمات و APIها

هیچ کلید یا رمزی در سورس‌کد نوشته نشده است. دو راه برای پیکربندی وجود دارد:

1. **از داخل برنامه** → صفحه «تنظیمات». توکن‌ها با DPAPI ویندوز رمزنگاری
   می‌شوند و در پایگاه داده ذخیره نمی‌شوند.
2. **با متغیرهای محیطی** برای اجرای خودکار/سرور: فایل `.env.example` را به
   `.env` کپی کنید. `.env` در `.gitignore` است.

| متغیر | توضیح |
|---|---|
| `TELEGRAM_BOT_TOKEN` | توکن ربات تلگرام (از `@BotFather`) |
| `TELEGRAM_CHAT_ID` | شناسه گفتگو/کانال مقصد |
| `AI_BASE_URL` / `AI_MODEL` / `AI_API_KEY` | دستیار هوشمند (سازگار با OpenAI) |
| `SCAN_INTERVAL_MINUTES` | فاصله اسکن کامل |
| `CONFIRMED_DISCOUNT_PERCENT` / `POTENTIAL_DISCOUNT_PERCENT` | آستانه‌های تخفیف |
| `ENABLED_SOURCES` | فهرست منابع فعال با کاما |
| `TAKHFIFAN_DATA_DIR` | مسیر داده‌ها |
| `LOG_LEVEL` | سطح لاگ |

اگر تنظیم ضروری‌ای وجود نداشته باشد، `app.env.require()` پیام خطای صریح
می‌دهد؛ برنامه بدون هیچ متغیر محیطی هم کامل اجرا می‌شود.

راهنمای گام‌به‌گام دریافت کلیدها: [docs/API_SETUP.md](docs/API_SETUP.md)

---

## افزودن فروشگاه جدید

هر منبع یک کلاس مستقل در `app/sources/` است که از `BaseAdapter` ارث می‌برد و
فقط باید `name`، `health_check()` و متدهای کشف/تأیید خودش را پیاده کند.
سپس در `app/core/pipeline.py` به دیکشنری `adapters` اضافه می‌شود و در
`app/config.py` یک سوئیچ `source_<name>` می‌گیرد.

راهنمای کامل با نمونه کد: [docs/ADAPTERS.md](docs/ADAPTERS.md)

---

## مشارکت

- [CONTRIBUTING.md](CONTRIBUTING.md) — قواعد کد، تست و Pull Request
- [SECURITY.md](SECURITY.md) — گزارش آسیب‌پذیری
- [CHANGELOG.md](CHANGELOG.md) — تغییرات نسخه‌ها

باگ و پیشنهاد: Issues. لطفاً در Issue هیچ توکن یا داده شخصی قرار ندهید.

---

## امنیت و حریم خصوصی

- همه داده‌ها محلی است؛ هیچ سروری در کار نیست.
- توکن‌ها با DPAPI (ویندوز) رمز می‌شوند؛ روی سایر سیستم‌ها با فایل `0o600`.
- لاگ‌ها پیش از نوشتن پاک‌سازی می‌شوند (توکن/رمز حذف می‌شود).
- برنامه هیچ محدودیتی را دور نمی‌زند: کپچا یا بلاک به‌عنوان خطا گزارش می‌شود.

جزئیات: [SECURITY.md](SECURITY.md)

---

## مجوز

این پروژه تحت مجوز **MIT** منتشر شده است. متن کامل: [LICENSE](LICENSE)

استفاده، تغییر و توزیع آزاد است؛ فقط متن مجوز و اعلام حق نشر باید حفظ شود.
توضیح انتخاب مجوز: [docs/LICENSE_CHOICE.md](docs/LICENSE_CHOICE.md)
