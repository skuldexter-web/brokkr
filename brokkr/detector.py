"""What is already installed? Brokkr records, dpkg, then PATH."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass

from . import paths
from .catalog import Catalog, Tool
from .state import State
from .system import AptIndex, path_executables


@dataclass(frozen=True)
class ToolStatus:
    installed: bool
    how: str = ""          # brokkr | apt | path
    detail: str = ""       # package name, clone path or binary path
    bin: str | None = None

    @property
    def label(self) -> str:
        if not self.installed:
            return "not installed"
        return {"brokkr": "installed (brokkr)", "apt": "installed (apt)", "path": "on PATH"}.get(self.how, "installed")


NOT_INSTALLED = ToolStatus(False)


class Detector:
    def __init__(self, state: State, apt: AptIndex) -> None:
        self.state = state
        self.apt = apt
        self._lock = threading.RLock()
        self._exes: dict[str, str] = {}
        self._dpkg: dict[str, str] = {}
        self.refresh()

    def refresh(self) -> None:
        exes = path_executables(extra_dirs=[paths.bin_dir()])
        dpkg = self.apt.installed(refresh=True)
        with self._lock:
            self._exes = exes
            self._dpkg = dpkg

    def find_exe(self, name: str) -> str | None:
        with self._lock:
            return self._exes.get(name)

    def status(self, tool: Tool) -> ToolStatus:
        rec = self.state.install_record(tool.name)
        if rec:
            method = rec.get("method")
            if method == "apt":
                pkgs = rec.get("packages") or []
                with self._lock:
                    if any(p in self._dpkg for p in pkgs):
                        return ToolStatus(True, "apt", pkgs[0], self._first_bin(tool))
            else:
                path = rec.get("path", "")
                if path and os.path.isdir(path):
                    binp = rec.get("bin")
                    if binp and not os.path.exists(binp):
                        binp = None
                    return ToolStatus(True, "brokkr", path, binp or self._first_bin(tool))
        with self._lock:
            for pkg in tool.apt:
                if pkg in self._dpkg:
                    return ToolStatus(True, "apt", pkg, self._first_bin(tool))
            if tool.source != "blackarch" and tool.name.lower() in self._dpkg and not tool.apt:
                return ToolStatus(True, "apt", tool.name.lower(), self._first_bin(tool))
        binp = self._first_bin(tool)
        if binp:
            return ToolStatus(True, "path", binp, binp)
        return NOT_INSTALLED

    def _first_bin(self, tool: Tool) -> str | None:
        with self._lock:
            for b in tool.candidate_bins:
                p = self._exes.get(b)
                if p:
                    return p
        return None

    def snapshot(self, catalog: Catalog) -> dict[str, ToolStatus]:
        """Status of every catalog tool (fast: set lookups only)."""
        return {t.name: self.status(t) for t in catalog.tools.values()}

    def installed_names(self, catalog: Catalog) -> set[str]:
        return {name for name, st in self.snapshot(catalog).items() if st.installed}
