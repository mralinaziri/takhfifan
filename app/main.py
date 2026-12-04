"""Application entry point.

    python -m app.main              # normal launch
    python -m app.main --minimized  # start in the tray
    python -m app.main --autostart  # launched by Windows at sign-in
"""

from __future__ import annotations

import sys


def _force_utf8_streams() -> None:
    """A frozen Windows build can inherit a legacy codepage for stdio.

    Persian text in logs and subprocesses must never fail on encoding.
    """
    import io

    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None and name == "stdout":
            sys.stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main() -> int:
    _force_utf8_streams()
    try:
        from app.ui.app import run

        return run()
    except Exception as exc:  # last-resort guard: show something useful
        import traceback

        traceback.print_exc()
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            app = QApplication.instance() or QApplication(sys.argv)
            box = QMessageBox()
            box.setWindowTitle("تخفیفیان — خطا")
            box.setText(f"برنامه با خطا مواجه شد:\n{exc}")
            box.setInformativeText("جزئیات در پوشه لاگ‌ها ثبت شده است.")
            box.setIcon(QMessageBox.Critical)
            box.exec()
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
