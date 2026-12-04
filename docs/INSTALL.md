# نصب و راه‌اندازی — Installation

## پیش‌نیازها

| مورد | حداقل |
|---|---|
| پایتون | 3.11 (پیشنهاد: 3.12) |
| سیستم‌عامل | Windows 10/11 برای تجربه کامل؛ Linux/macOS اجرا می‌شود |
| اینترنت | دسترسی به منابع قیمت |
| فضای دیسک | ~300MB (با وابستگی‌ها و مرورگر Playwright) |

## نصب از سورس

```bash
git clone https://github.com/<your-user>/takhfifan.git
cd takhfifan
python -m venv .venv
```

فعال‌سازی محیط:

```bash
# Windows (Git Bash / PowerShell)
.venv/Scripts/activate

# Linux / macOS
source .venv/bin/activate
```

نصب وابستگی‌ها:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

مرورگر Playwright فقط برای منبع «ایمالز» لازم است (صفحهٔ قیمت آن با
JavaScript ساخته می‌شود):

```bash
python -m playwright install chromium
```

اگر نمی‌خواهید Playwright نصب کنید، منبع `emalls` را در تنظیمات خاموش بگذارید؛
بقیهٔ برنامه کار می‌کند.

## پیکربندی (اختیاری)

```bash
cp .env.example .env
```

هیچ مقدار ضروری‌ای در `.env` نیست. برنامه کامل اجرا می‌شود و همهٔ تنظیمات از
صفحهٔ «تنظیمات» قابل تغییر است. `.env` در `.gitignore` است و نباید commit شود.

## اجرا

```bash
python -m app.main
```

| گزینه | کار |
|---|---|
| (بدون گزینه) | اجرای معمولی با پنجره |
| `--minimized` | شروع در سینی سیستم |
| `--autostart` | حالت اجرای خودکار ویندوز |
| `--debug` | لاگ سطح DEBUG |

## محل داده‌ها

| سیستم‌عامل | مسیر |
|---|---|
| Windows | `%LOCALAPPDATA%\Takhfifan` |
| macOS | `~/Library/Application Support/Takhfifan` |
| Linux | `~/.local/share/Takhfifan` |

محتویات: `data.db`، `logs/`، `backups/`، `secrets.bin`.

برای تغییر مسیر (مثلاً اجرای چند نسخه کنار هم):

```bash
TAKHFIFAN_DATA_DIR=/path/to/data python -m app.main
```

## بررسی سالم بودن نصب

```bash
python -m pytest -q          # تست‌ها (بدون نیاز به شبکه)
```

سپس در برنامه: «تست اتصال» → «تست همه منابع». این صفحه فقط گزارش می‌دهد؛ اگر
منبعی در دسترس نباشد چیزی دور زده نمی‌شود.

## ساخت نسخهٔ قابل نصب (ویندوز)

```bash
pip install pyinstaller
pyinstaller --windowed --icon=assets/app.ico --name Takhfifan app/main.py
makensis installer/takhfifan.nsi
```

خروجی نصب‌کننده در ریشهٔ پروژه ساخته می‌شود. NSIS باید از قبل نصب باشد
(`makensis`).

## حذف

- نسخهٔ portable: پوشه را حذف کنید و اگر می‌خواهید داده‌ها هم برود، پوشهٔ
  داده‌های بالا را پاک کنید.
- نسخهٔ نصب‌شده: Settings → Apps → Takhfifan → Uninstall (داده‌ها باقی
  می‌مانند).

## رفع اشکال

| نشانه | بررسی |
|---|---|
| پنجره باز نمی‌شود | از ترمینال `python -m app.main --debug` اجرا کنید و پیام خطا را ببینید |
| «منبع در دسترس نیست» | اتصال شبکه/DNS؛ در «تست اتصال» جزئیات را ببینید |
| اعلان ویندوز نمی‌آید | در تنظیمات، اعلان ویندوز روشن باشد؛ Focus Assist را بررسی کنید |
| تلگرام ارسال نمی‌کند | توکن و chat_id را با «تست اتصال تلگرام» بررسی کنید |
| ایمالز خطا می‌دهد | `python -m playwright install chromium` |
