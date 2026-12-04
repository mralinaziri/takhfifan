"""Background monitoring loop.

Runs in its own thread, survives failures, backs off on repeated errors and
keeps running while the window is closed to the tray. The Amazing Deals feed is
polled more often than the full category sweep, because it changes faster.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from app.core.pipeline import Pipeline

log = logging.getLogger("takhfifan.scheduler")


class Scheduler:
    """Periodic monitoring with jitter, backoff and graceful shutdown."""

    def __init__(
        self,
        pipeline: Pipeline,
        settings: Any,
        on_result: Callable[[Any], None] | None = None,
        on_state: Callable[[dict[str, Any]], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ):
        self.pipeline = pipeline
        self.settings = settings
        self.on_result = on_result
        self.on_state = on_state
        self.on_error = on_error

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()
        self._lock = threading.Lock()

        self.running = False
        self.last_run: datetime | None = None
        self.last_result: dict[str, Any] | None = None
        self.next_run: datetime | None = None
        self.consecutive_failures = 0
        self.paused = False

    # ------------------------------------------------------------------ #
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.running = True
        self._thread = threading.Thread(target=self._loop, name="takhfifan-monitor", daemon=True)
        self._thread.start()
        self._emit_state("started")
        log.info("scheduler started")

    def stop(self, timeout: float = 8.0) -> None:
        self.running = False
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None
        self._emit_state("stopped")
        log.info("scheduler stopped")

    def pause(self) -> None:
        self.paused = True
        self._emit_state("paused")

    def resume(self) -> None:
        self.paused = False
        self._wake.set()
        self._emit_state("resumed")

    def trigger_now(self) -> None:
        """Manual scan (supplementary — normal monitoring stays automatic)."""
        self._wake.set()

    # ------------------------------------------------------------------ #
    def _emit_state(self, event: str) -> None:
        if self.on_state is None:
            return
        try:
            self.on_state({
                "event": event,
                "running": self.running,
                "paused": self.paused,
                "last_run": self.last_run.isoformat(timespec="seconds") if self.last_run else None,
                "next_run": self.next_run.isoformat(timespec="seconds") if self.next_run else None,
                "failures": self.consecutive_failures,
            })
        except Exception:  # pragma: no cover
            log.exception("state callback failed")

    def _interval(self) -> int:
        try:
            value = int(self.settings.get("interval_minutes", 30))
        except Exception:
            value = 30
        return max(1, min(value, 24 * 60))

    def _amazing_interval(self) -> int:
        try:
            value = int(self.settings.get("amazing_interval_minutes", 15))
        except Exception:
            value = 15
        return max(1, min(value, 24 * 60))

    def _backoff(self) -> float:
        return min(2 ** min(self.consecutive_failures, 6), 600)

    # ------------------------------------------------------------------ #
    def _loop(self) -> None:
        # Small initial delay so the UI is interactive first.
        self._stop.wait(4)
        next_amazing = time.monotonic()
        next_full = time.monotonic() + 20

        while not self._stop.is_set():
            try:
                if self.paused:
                    self._stop.wait(2)
                    continue

                now = time.monotonic()
                due_amazing = now >= next_amazing
                due_full = now >= next_full

                if not (due_amazing or due_full):
                    self._wake.wait(timeout=5)
                    self._wake.clear()
                    continue

                self._wake.clear()
                sources = self._enabled_sources()

                if due_amazing:
                    # Fast lane: Amazing Deals + Technolife deals only.
                    fast = [s for s in ("digikala", "technolife") if s in sources]
                    if fast:
                        results = self.pipeline.run(sources=fast, max_pages=1)
                        self._handle_results(results)
                    next_amazing = time.monotonic() + self._amazing_interval() * 60

                if due_full:
                    results = self.pipeline.run(sources=sources,
                                                max_pages=int(self.settings.get("max_scan_pages", 2)))
                    self._handle_results(results)
                    next_full = time.monotonic() + self._interval() * 60

                # ``next_amazing``/``next_full`` are *monotonic* readings, not
                # epoch seconds: converting them with fromtimestamp() showed a
                # date in 1970 in the window. Only the remaining delay is real.
                remaining = max(0.0, min(next_amazing, next_full) - time.monotonic())
                self.next_run = datetime.now(timezone.utc) + timedelta(seconds=remaining)
                self._emit_state("cycle_complete")

            except Exception as exc:  # never let the loop die
                self.consecutive_failures += 1
                log.exception("monitor cycle failed")
                if self.on_error:
                    try:
                        self.on_error(str(exc))
                    except Exception:
                        pass
                self._stop.wait(self._backoff())
            else:
                self.consecutive_failures = 0

        self.running = False
        log.info("monitor loop exited")

    def _enabled_sources(self) -> list[str]:
        try:
            return list(self.settings.enabled_sources)
        except Exception:
            return ["digikala", "technolife", "torob", "emalls"]

    def _handle_results(self, results: list[Any]) -> None:
        self.last_run = datetime.now(timezone.utc)
        summary = [r.to_dict() for r in results]
        self.last_result = {"results": summary, "at": self.last_run.isoformat(timespec="seconds")}
        if self.on_result is not None:
            try:
                self.on_result(self.last_result)
            except Exception:  # pragma: no cover
                log.exception("result callback failed")
        for res in results:
            if res.errors:
                log.warning("scan %s: %s", res.source, res.errors[:2])

    # ------------------------------------------------------------------ #
    def status(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "paused": self.paused,
            "last_run": self.last_run.isoformat(timespec="seconds") if self.last_run else None,
            "next_run": self.next_run.isoformat(timespec="seconds") if self.next_run else None,
            "failures": self.consecutive_failures,
            "interval_minutes": self._interval(),
        }
