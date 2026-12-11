"""XDG-compliant locations. Everything Brokkr writes lives under the user's home.

Set BROKKR_HOME to relocate all state into one directory (used by the tests).
"""

from __future__ import annotations

import os
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent
PKG_DATA = PKG_DIR / "data"


def _xdg(var: str, fallback: str) -> Path:
    value = os.environ.get(var, "").strip()
    return Path(value) if value else Path.home() / fallback


def _ensure(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _home_override() -> Path | None:
    value = os.environ.get("BROKKR_HOME", "").strip()
    return Path(value) if value else None


def config_dir() -> Path:
    root = _home_override()
    return _ensure(root / "config" if root else _xdg("XDG_CONFIG_HOME", ".config") / "brokkr")


def data_dir() -> Path:
    root = _home_override()
    return _ensure(root / "data" if root else _xdg("XDG_DATA_HOME", ".local/share") / "brokkr")


def cache_dir() -> Path:
    root = _home_override()
    return _ensure(root / "cache" if root else _xdg("XDG_CACHE_HOME", ".cache") / "brokkr")


def tools_dir() -> Path:
    """Where git-sourced tools are cloned (one folder per tool)."""
    return _ensure(data_dir() / "tools")


def bin_dir() -> Path:
    """Where Brokkr writes wrapper scripts. ~/.local/bin is on PATH on Kali."""
    root = _home_override()
    return _ensure(root / "bin" if root else Path.home() / ".local" / "bin")


def logs_dir() -> Path:
    return _ensure(cache_dir() / "logs")


def config_file() -> Path:
    return config_dir() / "config.json"


def state_file() -> Path:
    return data_dir() / "state.json"


def online_catalog_file() -> Path:
    return data_dir() / "catalog_online.json"


def user_devices_file() -> Path:
    return config_dir() / "devices.json"
