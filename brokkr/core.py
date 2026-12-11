"""Wires the modules together. The GUI and the CLI both work on one Core."""

from __future__ import annotations

from .ai.brain import Brain
from .catalog import Catalog, Tool
from .config import Config
from .detector import Detector
from .installer import Installer
from .launcher import Launcher
from .resolver import Resolver
from .sentinel import Sentinel, take_snapshot
from .state import State
from .system import AptIndex


class Core:
    def __init__(self) -> None:
        self.cfg = Config()
        self.catalog = Catalog()
        self.state = State()
        self.apt = AptIndex()
        self.detector = Detector(self.state, self.apt)
        self.resolver = Resolver(self.apt)
        self.installer = Installer(self.state, self.detector, self.apt)
        self.launcher = Launcher(self.detector, self.state, self.cfg.get("terminal", ""))
        self.sentinel: Sentinel | None = None
        self.brain = Brain(self.catalog, self.detector, self.state, self.cfg, hardware=self.hardware_summary)

    def hardware_summary(self) -> list[str]:
        if self.sentinel is not None:
            return self.sentinel.hardware_summary()
        probe = Sentinel(self.catalog, on_event=lambda e: None)
        probe.current = take_snapshot()
        return probe.hardware_summary()

    def tool(self, name: str) -> Tool | None:
        return self.catalog.get(name)

    def apt_package_of(self, tool: Tool) -> str | None:
        st = self.detector.status(tool)
        return st.detail if st.installed and st.how == "apt" else None
