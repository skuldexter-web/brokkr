"""User settings (~/.config/brokkr/config.json)."""

from __future__ import annotations

import copy
import threading
from typing import Any

from . import paths
from .jsonio import load_json, save_json

PROACTIVE_MODES = ("off", "quiet", "chatty")

DEFAULTS: dict[str, Any] = {
    # Local AI
    "ai_enabled": True,
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "",          # empty = first model Ollama reports
    "ollama_timeout": 180,
    "ai_context_tools": 12,      # catalog entries handed to the model per question
    # Companion behaviour
    "proactive": "quiet",        # off | quiet (hardware events) | chatty (+ tips)
    "tip_interval_min": 45,
    "roam": True,                # walk along the bottom of the screen
    "pet_scale": 4,              # pixel size of the sprite
    "pet_x": None,
    "pet_y": None,
    "sleep_after_min": 12,
    "bubble_seconds": 9,
    # Tools
    "terminal": "",              # empty = auto (x-terminal-emulator, qterminal, ...)
    "catalog_max_age_days": 30,
    "sentinel_interval_s": 4,
    # Consent
    "consent": None,             # {"version": 1, "accepted_at": "...", "user": "..."}
}


class Config:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._path = paths.config_file()
        stored = load_json(self._path, {})
        if not isinstance(stored, dict):
            stored = {}
        self._data = copy.deepcopy(DEFAULTS)
        self._data.update({k: v for k, v in stored.items() if k in DEFAULTS})
        if self._data.get("proactive") not in PROACTIVE_MODES:
            self._data["proactive"] = DEFAULTS["proactive"]

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any, save: bool = True) -> None:
        with self._lock:
            self._data[key] = value
            if save:
                self.save()

    def update(self, values: dict[str, Any]) -> None:
        with self._lock:
            self._data.update(values)
            self.save()

    def save(self) -> None:
        with self._lock:
            save_json(self._path, self._data)

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)
