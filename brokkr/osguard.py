"""Kali / Debian only. Brokkr refuses to run anywhere else."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class OSInfo:
    id: str
    id_like: tuple[str, ...]
    pretty: str

    @property
    def is_kali(self) -> bool:
        return self.id == "kali"

    @property
    def is_debian_family(self) -> bool:
        return self.id in ("kali", "debian") or "debian" in self.id_like


def read_os_release(path: str | Path = "/etc/os-release") -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def detect(path: str | Path = "/etc/os-release") -> OSInfo:
    rel = read_os_release(path)
    return OSInfo(
        id=rel.get("ID", "").lower(),
        id_like=tuple(rel.get("ID_LIKE", "").lower().split()),
        pretty=rel.get("PRETTY_NAME", "unknown"),
    )


class UnsupportedOS(SystemExit):
    pass


def enforce(quiet: bool = False) -> OSInfo:
    """Exit unless running on Linux with a Debian-family userland (Kali first)."""
    if not sys.platform.startswith("linux"):
        raise UnsupportedOS("Brokkr runs on Kali Linux (Debian family) only.")
    info = detect()
    if not info.is_debian_family:
        raise UnsupportedOS(
            f"Brokkr runs on Kali Linux / Debian only - detected: {info.pretty}.\n"
            "It installs tools with apt and Debian paths; other distributions are not supported."
        )
    if not info.is_kali and not quiet and not os.environ.get("BROKKR_QUIET_OS"):
        print(f"[brokkr] note: {info.pretty} detected - Brokkr is built for Kali; "
              "some apt package names may be missing.", file=sys.stderr)
    return info
