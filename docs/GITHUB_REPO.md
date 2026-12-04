# آماده‌سازی مخزن GitHub

این فایل متن‌های پیشنهادی برای صفحهٔ مخزن است. هیچ‌کدام به‌صورت خودکار روی
GitHub ثبت نشده‌اند.

## نام پیشنهادی مخزن

```
takhfifan
```

(اگر نام دیگری انتخاب می‌کنید، در README و `requirements`/مسیرها جایی وابسته
نیست؛ فقط نام پوشه و مخزن عوض می‌شود.)

## توضیح کوتاه (About / Description)

> Open-source desktop price tracker & real-discount finder for online stores.
> قیمت‌ها را دنبال می‌کند، منابع را مقایسه می‌کند و تخفیف واقعی را از تخفیف
> صوری جدا می‌کند.

## Topics پیشنهادی

```
price-tracker
price-comparison
discount
web-scraping
python
pyside6
qt
sqlite
desktop-app
persian
farsi
deals
```

## متن Release (نمونه)

**Takhfifan v0.1.0 — first public release**

- Track prices across multiple stores with a local price history.
- Compare per-store prices against a verified market reference.
- Separate real discounts from fake ones (no seller-claimed reference price).
- Windows and Telegram alerts with duplicate suppression.
- Modular store adapters; add a store without touching the core.
- Persian RTL desktop UI (PySide6) with SQLite storage.

## چک‌لیست پیش از انتشار

- [ ] `python -m pytest -q` سبز است.
- [ ] `python -m app.main` روی یک سیستم تمیز اجرا می‌شود.
- [ ] `.env` در مخزن نیست (`git ls-files | grep -i env` فقط `.env.example`).
- [ ] هیچ توکن/کلید/آدرس شخصی در کد، تست، docs یا تاریخچهٔ Git نیست.
- [ ] `git log` فقط کامیت‌های نسخهٔ عمومی را دارد (تاریخچه در مخزن تازه ساخته
      شده است).
- [x] `LICENSE` (MIT) اضافه شده است.
- [x] Screenshot در `docs/screenshots/` موجود است.
- [ ] Publish/انتشار بدون تأیید مالک انجام نشده است.

## پیشنهاد دستورات انتشار (پس از تأیید)

```bash
# در پوشهٔ نسخهٔ عمومی
git init
git add .
git commit -m "Initial public release of Takhfifan"
git branch -M main
git remote add origin git@github.com:<user>/takhfifan.git
git push -u origin main
```

هیچ‌کدام از این دستورات در این آماده‌سازی اجرا نشده است.
