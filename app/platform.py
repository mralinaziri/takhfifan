"""Windows platform integration: paths, DPAPI secrets, autostart, single instance.

* Secrets (Telegram token) are protected with Windows DPAPI so nothing readable
  sits on disk. On non-Windows the store degrades to an obfuscated file and the
  UI warns the user.
* Autostart uses the per-user ``Run`` key — no admin rights required.
* Single instance uses a named pipe so launching twice focuses the first window.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import logging
import os
import platform
import sys
from pathlib import Path

from app import env

log = logging.getLogger("takhfifan.platform")

APP_NAME = "Takhfifan"
IS_WINDOWS = platform.system() == "Windows"
MUTEX_NAME = "Global\\Takhfifan_SingleInstance"

#: Read once at import so an explicit data directory always wins over the
#: platform default, even for tooling that changes the environment later.
_DATA_DIR_OVERRIDE = (os.environ.get("TAKHFIFAN_DATA_DIR") or "").strip()


def app_data_dir() -> Path:
    """Per-user, writable, persistent application data directory.

    ``TAKHFIFAN_DATA_DIR`` overrides the platform default, which keeps the
    original data untouched when the app runs from a fresh checkout.
    """
    override = _DATA_DIR_OVERRIDE.strip()
    if override:
        path = Path(override).expanduser()
    elif IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        path = Path(base) / APP_NAME
    elif platform.system() == "Darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return app_data_dir() / "data.db"


def log_dir() -> Path:
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def backup_dir() -> Path:
    path = app_data_dir() / "backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def secrets_path() -> Path:
    return app_data_dir() / "secrets.bin"


def config_path() -> Path:
    return app_data_dir() / "settings.json"


# --------------------------------------------------------------------------- #
# DPAPI secret storage
# --------------------------------------------------------------------------- #
class _DataBlob(ctypes.Structure):
    if IS_WINDOWS:
        from ctypes import wintypes

        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_protect(data: bytes, protect: bool) -> bytes:
    """CryptProtectData / CryptUnprotectData (per-user, machine bound)."""
    if not IS_WINDOWS:
        raise OSError("DPAPI only available on Windows")

    blob_in = _DataBlob()
    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in.cbData = len(data)
    blob_in.pbData = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))
    blob_out = _DataBlob()

    crypt32 = ctypes.windll.crypt32
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in), APP_NAME, None, None, None, 0, ctypes.byref(blob_out)
        )
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        )
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


class SecretStore:
    """Key/value secret storage, encrypted at rest on Windows."""

    def __init__(self, path: Path | None = None):
        self.path = path or secrets_path()
        self._data: dict[str, str] = {}
        self.secure = IS_WINDOWS
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self._data = {}
            return
        try:
            raw = self.path.read_bytes()
            if IS_WINDOWS:
                plain = _dpapi_protect(raw, protect=False)
            else:
                plain = base64.b64decode(raw)
            parsed = json.loads(plain.decode("utf-8"))
            self._data = parsed if isinstance(parsed, dict) else {}
        except Exception as exc:
            log.warning("could not read secret store: %s", exc)
            self._data = {}

    def save(self) -> None:
        plain = json.dumps(self._data, ensure_ascii=False).encode("utf-8")
        if IS_WINDOWS:
            payload = _dpapi_protect(plain, protect=True)
        else:
            payload = base64.b64encode(plain)
        self.path.write_bytes(payload)
        try:
            os.chmod(self.path, 0o600)
        except Exception:
            pass

    def get(self, key: str, default: str = "") -> str:
        return self._data.get(key, default)

    def set(self, key: str, value: str) -> None:
        if value:
            self._data[key] = value
        else:
            self._data.pop(key, None)
        self.save()

    def delete(self, key: str) -> None:
        self._data.pop(key, None)
        self.save()

    def keys(self) -> list[str]:
        return sorted(self._data.keys())


# --------------------------------------------------------------------------- #
# Autostart with Windows
# --------------------------------------------------------------------------- #
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(enabled: bool) -> bool:
    """Register (or remove) this executable in the per-user Run key."""
    if not IS_WINDOWS:
        log.info("autostart is only supported on Windows")
        return False
    try:
        import winreg

        exe = sys.executable
        if not exe.lower().endswith(".exe"):
            return False
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, f'"{exe}" --autostart')
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception as exc:
        log.error("could not set autostart: %s", exc)
        return False


def is_autostart_enabled() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# Single instance
# --------------------------------------------------------------------------- #
class SingleInstance:
    """Named-pipe guard. ``acquire()`` is False when another copy is running."""

    def __init__(self, name: str = MUTEX_NAME):
        self.name = name
        self._server = None

    def acquire(self) -> bool:
        try:
            from PySide6.QtNetwork import QLocalServer
        except Exception:
            return True  # cannot guard; allow running
        self._server = QLocalServer()
        self._server.removeServer(self.name)
        return self._server.listen(self.name)

    def release(self) -> None:
        if self._server is not None:
            try:
                self._server.close()
            except Exception:
                pass


def open_external(url: str) -> None:
    """Open a URL in the default browser, safely."""
    if not url:
        return
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(url))
    except Exception:
        if IS_WINDOWS:
            os.startfile(url)  # type: ignore[attr-defined]
        elif platform.system() == "Darwin":
            os.system(f'open "{url}"')
        else:
            os.system(f'xdg-open "{url}"')


def machine_id() -> str:
    """Stable per-install identifier (used only for local bookkeeping)."""
    seed = f"{platform.node()}-{os.environ.get('USERNAME', '')}-{APP_NAME}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
