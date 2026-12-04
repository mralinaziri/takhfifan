"""Render docs/screenshots/assistant.png from the real UI with SAMPLE data.

Everything shown is fictional sample content: the products, the log lines, the
scan counters and the chat exchange. The widgets, layout and styling are the
real ones from ``app.ui.page_assistant``. No network call is made and no real
API key is used.
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["TAKHFIFAN_DATA_DIR"] = tempfile.mkdtemp()

# run from anywhere: the app package lives one level above this script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

app = QApplication([])

from app.ai.settings import AISettings  # noqa: E402
from app.config import Settings  # noqa: E402
from app.core.pipeline import Pipeline  # noqa: E402
from app.db import Database  # noqa: E402
from app.notify.manager import NotificationManager  # noqa: E402
from app.notify.windows_toast import WindowsNotifier  # noqa: E402
from app.platform import db_path  # noqa: E402
from app.ui.context import AppContext  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402

apply_theme(app)
db = Database(db_path())

# ---- sample deal so the rest of the window has something to show ----------
SAMPLE = [
    ("یخچال فریزر ساید بای ساید ۳۲ فوت", "refrigerator", 52_900_000, 38_400_000, "digikala", 32),
    ("ماشین لباسشویی ۹ کیلویی اتوماتیک", "washing-machine", 24_800_000, 20_300_000, "technolife", 18),
    ("تلویزیون هوشمند ۵۵ اینچ ۴K", "tv", 31_500_000, 27_900_000, "digikala", 11),
]

now = datetime.now(timezone.utc)
for i, (title, cat, before, current, source, discount) in enumerate(SAMPLE, start=1):
    pid = db.upsert_product({
        "source": source, "external_id": f"sample-{i}", "match_key": f"sample:{i}",
        "title": title, "brand": None, "model": None, "category": cat, "url": None,
        "image_url": None,
    })
    for day in range(14, -1, -1):
        price = before if day > 7 else current
        db.snapshot_price(pid, source, price, day=(now - timedelta(days=day)).date().isoformat())
    if discount >= 15:
        level = "confirmed" if discount >= 30 else "potential"
        db.save_deal({
            "product_id": pid, "level": level, "discount_pct": float(discount),
            "current_price": current, "reference_price": before,
            "lowest_price": current, "seller": "فروشنده اصلی", "evidence_count": 4,
            "reason_fa": (
                "کمترین قیمت معتبر بازار ۳۸٫۴۰۰٫۰۰۰ تومان است و اختلاف با قیمت فعلی "
                "بیش از آستانه تأیید است." if level == "confirmed" else
                "قیمت پایین‌تر از میانه بازار است، اما شواهد کافی برای تأیید قطعی نیست."),
            "reasons": "[]", "match_kind": "exact", "fingerprint": f"sample-deal-{i}",
        })

# ---- sample scan history: 9 stuck runs plus one finished run --------------
for i in range(9):
    scan_id = db.start_scan("torob" if i % 2 else "digikala")
    db._conn.execute(  # noqa: SLF001 - sample fixture, only in the temp DB
        "UPDATE scan_runs SET started_at=? WHERE id=?", (
            (now - timedelta(minutes=35 + i * 4)).isoformat(timespec="seconds"), scan_id))
done = db.start_scan("technolife")
db.finish_scan(done, "ok", items=27)

# ---- sample logs so the «آخرین خطاها» panel is not empty ------------------
for minutes, message in (
    (3, "منبع ترب پاسخ 429 داد؛ درخواست‌ها برای ۱۵ دقیقه عقب افتاد."),
    (26, "اسکن محصول sample:1 بیش از ۳۰ دقیقه در وضعیت running ماند."),
    (58, "اتصال به تکنولایف timeout شد (۲۰ ثانیه) — تلاش دوم موفق بود."),
):
    db.add_log("error", message, source="sample")
    db._conn.execute(  # noqa: SLF001 - sample fixture, only in the temp DB
        "UPDATE logs SET ts=? WHERE message=?", (
            (now - timedelta(minutes=minutes)).isoformat(timespec="seconds"), message))
    db._conn.commit()

# ---- the assistant is shown as configured, with a fake display-only key ----
st = Settings(db)
ai = AISettings(db, getattr(st, "secrets", None))
ai.model = "gpt-4o-mini"
ai.api_key = "sk-sample-not-a-real-key-0000abcd"


class _SampleScheduler:
    """Stands in for the live scheduler so the status card is representative."""

    def __init__(self, db):
        self.db = db

    def status(self) -> dict:
        return {"running": True, "paused": False}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass


wn = WindowsNotifier()
nm = NotificationManager(db, channels={"windows": wn}, enabled={"windows": False})
p = Pipeline(db, st.thresholds, on_deal=nm.notify_deal)
p.settings = st
ctx = AppContext(db=db, settings=st, pipeline=p, scheduler=_SampleScheduler(db),
                 notifier=nm, windows_notifier=wn, log=None)
w = MainWindow(ctx)
w.resize(1360, 840)
w.show()
QTest.qWait(600)

w.navigate("assistant")
QTest.qWait(400)

page = w.pages["assistant"]
page._append("user", "اسکن‌ها گیر کرده‌اند و وضعیت به‌روز نمی‌شود؛ بررسی و رفع کن.")
page._append("tool", "• بررسی وضعیت زنده: ۹ اسکن بیش از ۳۰ دقیقه در وضعیت running مانده‌اند.")
page._append(
    "assistant",
    "وضعیت را دیدم: ۹ اسکن معلق مانده و منبع ترب به‌خاطر محدودیت نرخ درخواست "
    "۱۵ دقیقه قفل شده است. اسکن‌های گیرکرده را بستم و منابع را دوباره تست کردم: "
    "دیجی‌کالا و تکنولایف پاسخ سالم دادند. پایش از سر گرفته شد.")
page._append("tool", "• بستن اسکن‌های گیرکرده: ۹ اسکن بسته شد.")
page._append("tool", "• تست اتصال منابع: ۳ از ۳ منبع پاسخ دادند.")
QTest.qWait(300)
page._refresh_status()
QTest.qWait(300)

os.makedirs("docs/screenshots", exist_ok=True)
w.grab().save("docs/screenshots/assistant.png", "PNG")
print("saved docs/screenshots/assistant.png")
