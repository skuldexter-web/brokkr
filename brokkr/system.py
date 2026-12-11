"""Thin wrappers around the Debian/Kali userland: apt, dpkg, PATH, privileges."""

from __future__ import annotations

import glob
import importlib.util
import os
import shutil
import subprocess
import threading
from pathlib import Path

from . import paths

APT_LISTS = "/var/lib/apt/lists"


def which(name: str) -> str | None:
    return shutil.which(name)


def run_capture(argv: list[str], timeout: float = 20, env: dict | None = None,
                cwd: str | None = None) -> tuple[int, str]:
    """Run a command, return (returncode, combined output). Never raises."""
    try:
        proc = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, timeout=timeout, text=True,
                              errors="replace", env=env, cwd=cwd)
        return proc.returncode, proc.stdout
    except FileNotFoundError:
        return 127, f"{argv[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]}: timed out after {timeout:.0f}s"
    except OSError as exc:
        return 126, f"{argv[0]}: {exc}"


def has_display() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def has_venv_support() -> bool:
    """Debian splits venv's pip bootstrap into python3-venv; without it `python3 -m venv` fails."""
    return importlib.util.find_spec("ensurepip") is not None


def root_prefix(interactive_tty: bool) -> list[str] | None:
    """How to run a command as root, or None if we cannot.

    root -> []; passwordless sudo -> sudo -n; terminal -> sudo (prompts);
    desktop -> pkexec (polkit password dialog).
    """
    if os.geteuid() == 0:
        return []
    if which("sudo"):
        rc, _ = run_capture(["sudo", "-n", "true"], timeout=5)
        if rc == 0:
            return ["sudo", "-n"]
        if interactive_tty:
            return ["sudo"]
    if not interactive_tty and which("pkexec") and has_display():
        return ["pkexec"]
    return None


def path_executables(extra_dirs: list[Path] | None = None) -> dict[str, str]:
    """Map executable name -> full path for everything on PATH (first hit wins)."""
    dirs = os.environ.get("PATH", "").split(os.pathsep)
    for d in (extra_dirs or []):
        if str(d) not in dirs:
            dirs.append(str(d))
    found: dict[str, str] = {}
    for d in dirs:
        if not d:
            continue
        try:
            with os.scandir(d) as it:
                for entry in it:
                    if entry.name in found:
                        continue
                    try:
                        if entry.is_file() and os.access(entry.path, os.X_OK):
                            found[entry.name] = entry.path
                    except OSError:
                        continue
        except OSError:
            continue
    return found


class AptIndex:
    """Cached view of what apt can install and what dpkg has installed."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._names: set[str] | None = None
        self._installed: dict[str, str] | None = None
        self._show_cache: dict[str, dict] = {}

    @staticmethod
    def available() -> bool:
        return bool(which("apt-cache") and which("dpkg-query"))

    @staticmethod
    def _lists_stamp() -> str:
        newest = 0.0
        for f in glob.glob(os.path.join(APT_LISTS, "*_Packages*")):
            try:
                newest = max(newest, os.path.getmtime(f))
            except OSError:
                pass
        return f"{newest:.0f}"

    def lists_empty(self) -> bool:
        return not glob.glob(os.path.join(APT_LISTS, "*_Packages*"))

    def names(self) -> set[str]:
        with self._lock:
            if self._names is not None:
                return self._names
            if not self.available():
                self._names = set()
                return self._names
            cache = paths.cache_dir() / "apt_pkgnames.txt"
            stamp = self._lists_stamp()
            try:
                lines = cache.read_text(encoding="utf-8").splitlines()
                if lines and lines[0] == f"#stamp {stamp}":
                    self._names = set(lines[1:])
                    return self._names
            except OSError:
                pass
            rc, out = run_capture(["apt-cache", "pkgnames"], timeout=60)
            names = set(out.split()) if rc == 0 else set()
            self._names = names
            if names:
                try:
                    cache.write_text(f"#stamp {stamp}\n" + "\n".join(sorted(names)), encoding="utf-8")
                except OSError:
                    pass
            return names

    def has(self, pkg: str) -> bool:
        return pkg in self.names()

    def show(self, pkg: str) -> dict:
        with self._lock:
            if pkg in self._show_cache:
                return self._show_cache[pkg]
        rc, out = run_capture(["apt-cache", "show", "--no-all-versions", pkg], timeout=15)
        info: dict[str, str] = {}
        if rc == 0:
            key = None
            for line in out.splitlines():
                if not line.strip():
                    break
                if line.startswith(" ") and key:
                    continue
                k, sep, v = line.partition(":")
                if sep:
                    key = k.strip()
                    info[key] = v.strip()
        with self._lock:
            self._show_cache[pkg] = info
        return info

    def installed(self, refresh: bool = False) -> dict[str, str]:
        with self._lock:
            if self._installed is not None and not refresh:
                return self._installed
            result: dict[str, str] = {}
            if which("dpkg-query"):
                rc, out = run_capture(["dpkg-query", "-W", "-f=${db:Status-Abbrev}\t${Package}\t${Version}\n"],
                                      timeout=30)
                if rc == 0:
                    for line in out.splitlines():
                        parts = line.split("\t")
                        if len(parts) == 3 and parts[0].startswith("ii"):
                            result[parts[1].split(":")[0]] = parts[2]
            self._installed = result
            return result

    def invalidate(self) -> None:
        with self._lock:
            self._names = None
            self._installed = None
            self._show_cache.clear()
