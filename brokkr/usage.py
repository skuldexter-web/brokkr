"""Usage text for a tool: man page, then --help, then the README of a cloned tool."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

from .catalog import Tool
from .system import run_capture

if TYPE_CHECKING:
    from .core import Core

_OVERSTRIKE = re.compile(r".\x08")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def _clean(text: str) -> str:
    return _ANSI.sub("", _OVERSTRIKE.sub("", text))


def usage_text(core: "Core", tool: Tool, max_chars: int = 60_000) -> str:
    st = core.detector.status(tool)
    rec = core.state.install_record(tool.name)
    names = [Path(st.bin).name] if st.bin else []
    names += [b for b in tool.candidate_bins if b not in names]
    if st.installed:
        env = dict(os.environ, MANWIDTH="100", MAN_KEEP_FORMATTING="0", PAGER="cat")
        for n in names[:3]:
            rc, _ = run_capture(["man", "-w", n], timeout=5)
            if rc == 0:
                rc, out = run_capture(["man", "-P", "cat", n], timeout=10, env=env)
                if rc == 0 and out.strip():
                    return _clean(out)[:max_chars]
        if st.bin and not tool.gui:
            for flag in ("--help", "-h"):
                rc, out = run_capture([st.bin, flag], timeout=6)
                if out.strip() and "not found" not in out[:80]:
                    return f"$ {Path(st.bin).name} {flag}\n\n" + _clean(out)[:max_chars]
    if rec and rec.get("path"):
        for readme in ("README.md", "README.rst", "README.txt", "README", "readme.md"):
            p = Path(rec["path"], readme)
            if p.is_file():
                try:
                    return f"{p}\n\n" + p.read_text(encoding="utf-8", errors="replace")[:max_chars]
                except OSError:
                    break
    if not st.installed:
        return (f"{tool.name} is not installed yet.\n\nInstall it to read its man page / --help here.\n"
                + (f"Project page: {tool.url}\n" if tool.url else ""))
    return "No man page, --help output or README found."
