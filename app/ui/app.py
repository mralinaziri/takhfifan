"""Application bootstrap: wiring, startup, and the Qt event loop."""

from __future__ import annotations

import logging
import sys
import traceback

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from app import env
from app.config import Settings
from app.core.pipeline import Pipeline
from app.core.scheduler import Scheduler
from app.db import Database
from app.logging_setup import setup_logging
from app.notify.manager import NotificationManager
from app.notify.telegram import TelegramNotifier
from app.notify.windows_toast import WindowsNotifier
from app.platform import (
    SingleInstance,
    db_path,
    is_autostart_enabled,
    log_dir,
    set_autostart,
)
from app.ui import icons
from app.ui.context import AppContext
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme
from app.ui.tray import TrayController

log = logging.getLogger("takhfifan.app")


def run(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    autostart = "--autostart" in argv
    start_hidden = autostart or "--minimized" in argv
    debug = "--debug" in argv

    # ---- configuration first ------------------------------------------
    # Optional .env values (see .env.example); the app runs without any of them.
    env.load()
    level = "DEBUG" if debug else env.value("LOG_LEVEL", "INFO").upper()

    # ---- persistent storage -------------------------------------------
    db = Database(db_path())
    settings = Settings(db)
    setup_logging(db, log_dir(), level)
    log.info("starting Takhfifan (autostart=%s, hidden=%s)", autostart, start_hidden)
    env.describe(log)

    # A scan left in 'running' by an earlier crash/kill can never finish, so it
    # is closed here once, before the scheduler starts a new one.
    try:
        closed = db.close_stale_scans("اسکن نیمه‌تمام؛ برنامه بسته شده بود")
        if closed:
            log.warning("closed %d stale running scan(s) at startup", closed)
            db.add_log("warning", f"{closed} اسکن نیمه‌تمامِ بازمانده از اجرای قبلی بسته شد", "scan")
    except Exception:
        log.exception("closing stale scans failed (continuing)")

    # ---- Qt ------------------------------------------------------------
    app = QApplication(argv)
    app.setQuitOnLastWindowClosed(False)  # keep running in the tray
    apply_theme(app)
    app.setWindowIcon(icons.app_icon(64))

    single = SingleInstance()
    if not single.acquire():
        log.info("another instance is already running; exiting")
        return 0

    # ---- core services --------------------------------------------------
    windows_notifier = WindowsNotifier()
    telegram = TelegramNotifier(settings.telegram_token, settings.telegram_chat_id)
    notifier = NotificationManager(
        db,
        channels={"telegram": telegram, "windows": windows_notifier},
        enabled={
            "telegram": bool(settings.get("telegram_enabled", False)) and telegram.is_configured,
            "windows": bool(settings.get("windows_notifications", True)),
        },
    )

    # A new deal is delivered through the same notification manager, so the
    # duplicate-suppression rules apply to every channel.
    pipeline = Pipeline(db, settings.thresholds, on_deal=notifier.notify_deal)
    pipeline.settings = settings
    scheduler = Scheduler(pipeline, settings)

    # ---- UI -------------------------------------------------------------
    window = MainWindow(AppContext(
        db=db, settings=settings, pipeline=pipeline, scheduler=scheduler,
        notifier=notifier, windows_notifier=windows_notifier, log=log,
    ))
    tray = TrayController()
    windows_notifier._tray_show = tray.notify
    tray.show_requested.connect(window.showNormal)
    tray.show_requested.connect(window.activateWindow)
    tray.quit_requested.connect(_quit(app, scheduler, window, tray, single))
    tray.scan_requested.connect(lambda: _scan(pipeline, db, window, scheduler))

    def toggle_pause(paused: bool) -> None:
        if paused:
            scheduler.pause()
        else:
            scheduler.resume()
        window.set_monitoring_state(scheduler.status())

    tray.pause_toggled.connect(toggle_pause)

    ctx = window.ctx
    ctx.request_scan = lambda source: _scan(pipeline, db, window, scheduler, source)
    ctx.toast = _toast(tray, window)
    ctx.confirm = _confirm(window)

    scheduler.on_state = lambda state: (
        window.set_monitoring_state(state),
        tray.set_state(state.get("running", False), state.get("paused", False)),
    )

    # ---- go -------------------------------------------------------------
    scheduler.start()
    tray.show()
    window.set_monitoring_state(scheduler.status())

    if start_hidden:
        # Autostart: sit quietly in the tray, do not steal focus.
        window.hide()
        tray.notify("تخفیفیان", "پایش در پس‌زمینه آغاز شد.")
    else:
        window.show()
        if not settings.get("first_run_done", False):
            settings.set("first_run_done", True)
            tray.notify("تخفیفیان", "پایش تخفیف لوازم خانگی آغاز شد.")

    # Keep autostart in sync with what the user asked for.
    if settings.get("start_with_windows", False) and not is_autostart_enabled():
        set_autostart(True)

    try:
        code = app.exec()
    except Exception:
        log.exception("fatal error in event loop")
        traceback.print_exc()
        code = 1
    finally:
        _shutdown(scheduler, tray, single, db)
    return int(code)


def _scan(pipeline: Pipeline, db: Database, window: MainWindow,
          scheduler: Scheduler, source: str | None = None) -> None:
    """Manual scan — supplementary to automatic monitoring."""
    window.set_monitoring_state(scheduler.status())
    window.ctx.toast("اسکن دستی", "بررسی منابع آغاز شد…")

    import threading

    def worker() -> None:
        try:
            sources = [source] if source else list(pipeline.adapters.keys())
            results = pipeline.run(sources=sources, max_pages=2)
            total_confirmed = sum(r.confirmed for r in results)
            total_potential = sum(r.potential for r in results)
            for res in results:
                db.add_log(
                    "info",
                    f"اسکن دستی {res.source}: {res.discovered} کالا، "
                    f"{res.confirmed} تأییدشده، {res.potential} نیازمند بررسی",
                    res.source,
                )
            window.ctx.toast(
                "اسکن دستی تمام شد",
                f"{sum(r.discovered for r in results)} کالا بررسی شد · "
                f"{total_confirmed} تأییدشده · {total_potential} نیازمند بررسی",
            )
            window.refresh_all()
        except Exception as exc:  # pragma: no cover
            log.exception("manual scan failed")
            window.ctx.toast("خطا", f"اسکن دستی ناموفق: {exc}")

    threading.Thread(target=worker, name="takhfifan-manual-scan", daemon=True).start()


def _toast(tray: TrayController, window: MainWindow):
    def show(title: str, message: str) -> None:
        try:
            tray.notify(title, message)
        except Exception:
            pass
    return show


def _confirm(window: MainWindow):
    def ask(title: str, message: str) -> bool:
        box = QMessageBox(window)
        box.setWindowTitle(title)
        box.setText(message)
        box.setIcon(QMessageBox.Question)
        yes = box.addButton("بله", QMessageBox.YesRole)
        box.addButton("خیر", QMessageBox.NoRole)
        box.exec()
        return box.clickedButton() is yes
    return ask


def _quit(app, scheduler, window, tray, single):
    def handler() -> None:
        window.prepare_quit()
        try:
            scheduler.stop()
        except Exception:
            pass
        tray.hide()
        single.release()
        app.quit()
    return handler


def _shutdown(scheduler, tray, single, db) -> None:
    try:
        scheduler.stop()
    except Exception:
        pass
    try:
        tray.hide()
    except Exception:
        pass
    try:
        single.release()
    except Exception:
        pass
    try:
        db.close()
    except Exception:
        pass
    log.info("shutdown complete")
