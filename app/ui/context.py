"""Shared application context handed to every page."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class AppContext:
    """Everything a page needs, without pages importing the window."""

    db: Any
    settings: Any
    pipeline: Any
    scheduler: Any
    notifier: Any
    windows_notifier: Any
    log: Any

    # callbacks wired by the main window
    refresh_all: Callable[[], None] = lambda: None
    open_product: Callable[[int], None] = lambda _pid: None
    navigate: Callable[[str], None] = lambda _name: None
    request_scan: Callable[[str | None], None] = lambda _s: None
    toast: Callable[[str, str], None] = lambda _t, _m: None
    confirm: Callable[[str, str], bool] = lambda _t, _m: True
