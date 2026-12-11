"""Threading glue: run work off the GTK main loop and come back safely."""

from __future__ import annotations

import threading
import traceback
from typing import Any, Callable

from gi.repository import GLib


def on_main(fn: Callable, *args) -> None:
    """Schedule fn(*args) on the GTK main loop (safe from any thread)."""
    def _call():
        try:
            fn(*args)
        except Exception:
            traceback.print_exc()
        return False
    GLib.idle_add(_call)


def run_bg(work: Callable[[], Any], done: Callable[[Any, BaseException | None], None] | None = None,
           name: str = "brokkr-worker") -> threading.Thread:
    """Run work() on a thread; call done(result, error) on the main loop."""
    def _target():
        result, error = None, None
        try:
            result = work()
        except BaseException as exc:  # handed to the UI, never swallowed
            error = exc
        if done is not None:
            on_main(done, result, error)
    t = threading.Thread(target=_target, name=name, daemon=True)
    t.start()
    return t


def call_on_main_and_wait(fn: Callable[[], Any], timeout: float | None = None) -> Any:
    """From a worker thread: run fn on the main loop, block until it returns (for confirmations)."""
    box: dict[str, Any] = {}
    ev = threading.Event()

    def _call():
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            ev.set()
        return False
    GLib.idle_add(_call)
    ev.wait(timeout)
    if "error" in box:
        raise box["error"]
    return box.get("value")
