"""Favourites, recently used tools and Brokkr-managed installs (~/.local/share/brokkr/state.json)."""

from __future__ import annotations

import threading
import time
from typing import Any

from . import paths
from .jsonio import load_json, save_json

MAX_RECENTS = 40


class State:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._path = paths.state_file()
        data = load_json(self._path, {})
        if not isinstance(data, dict):
            data = {}
        self._favs: list[str] = [str(x) for x in data.get("favourites", []) if isinstance(x, str)]
        self._recents: list[dict[str, Any]] = [r for r in data.get("recents", []) if isinstance(r, dict)]
        self._installed: dict[str, dict[str, Any]] = data.get("installed", {}) if isinstance(
            data.get("installed"), dict) else {}
        self._listeners: list = []

    # ---------------------------------------------------------------- plumbing
    def subscribe(self, callback) -> None:
        """callback(kind: str) is called after favourites/recents/installed change."""
        self._listeners.append(callback)

    def _changed(self, kind: str) -> None:
        self._save()
        for cb in list(self._listeners):
            try:
                cb(kind)
            except Exception:  # a broken listener must not break state
                pass

    def _save(self) -> None:
        with self._lock:
            save_json(self._path, {
                "favourites": self._favs,
                "recents": self._recents[:MAX_RECENTS],
                "installed": self._installed,
            })

    # -------------------------------------------------------------- favourites
    def favourites(self) -> list[str]:
        with self._lock:
            return list(self._favs)

    def is_fav(self, name: str) -> bool:
        with self._lock:
            return name in self._favs

    def set_fav(self, name: str, on: bool) -> None:
        with self._lock:
            if on and name not in self._favs:
                self._favs.append(name)
            elif not on and name in self._favs:
                self._favs.remove(name)
            else:
                return
        self._changed("favourites")

    def toggle_fav(self, name: str) -> bool:
        on = not self.is_fav(name)
        self.set_fav(name, on)
        return on

    # ----------------------------------------------------------------- recents
    def touch_recent(self, name: str) -> None:
        with self._lock:
            self._recents = [r for r in self._recents if r.get("name") != name]
            self._recents.insert(0, {"name": name, "ts": int(time.time())})
            del self._recents[MAX_RECENTS:]
        self._changed("recents")

    def recents(self, limit: int = 15) -> list[str]:
        with self._lock:
            return [r["name"] for r in self._recents[:limit] if "name" in r]

    def clear_recents(self) -> None:
        with self._lock:
            self._recents = []
        self._changed("recents")

    # --------------------------------------------------------------- installed
    def record_install(self, name: str, record: dict[str, Any]) -> None:
        with self._lock:
            rec = dict(record)
            rec.setdefault("installed_at", time.strftime("%Y-%m-%dT%H:%M:%S"))
            self._installed[name] = rec
        self._changed("installed")

    def forget_install(self, name: str) -> None:
        with self._lock:
            if self._installed.pop(name, None) is None:
                return
        self._changed("installed")

    def install_record(self, name: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self._installed.get(name)
            return dict(rec) if rec else None

    def installed_records(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {k: dict(v) for k, v in self._installed.items()}
