"""Install plans: the exact steps Brokkr will run, shown to the user before anything happens."""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field

from .catalog import Tool

# Step kinds
CMD = "cmd"            # run argv (optionally as root)
BUILD = "build"        # after cloning: detect build steps, ask again, run them
FINALIZE = "finalize"  # find the entry point, write the wrapper, record the install
RECORD = "record"      # record an apt/pip install
REMOVE = "remove"      # delete a Brokkr-managed folder + wrapper


@dataclass
class Step:
    argv: list[str]
    desc: str
    root: bool = False
    cwd: str | None = None
    env: dict[str, str] | None = None
    kind: str = CMD
    data: dict = field(default_factory=dict)

    def display(self) -> str:
        if self.kind == BUILD:
            return "# then: detect the build system and ask you again before running it"
        if self.kind == FINALIZE:
            return f"# then: write a launcher in ~/.local/bin and record the install"
        if self.kind == RECORD:
            return "# then: record the install"
        if self.kind == REMOVE:
            return "rm -rf " + " ".join(shlex.quote(p) for p in self.argv)
        env = " ".join(f"{k}={shlex.quote(v)}" for k, v in (self.env or {}).items())
        cmd = shlex.join(self.argv)
        if env:
            cmd = f"{env} {cmd}"
        if self.root:
            cmd = f"sudo {cmd}"
        if self.cwd:
            cmd = f"(cd {shlex.quote(self.cwd)} && {cmd})"
        return cmd


@dataclass
class InstallPlan:
    tool: Tool
    action: str = "install"          # install | update | remove
    method: str = "none"             # apt | pip | go | git | none
    steps: list[Step] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    apt_info: dict | None = None
    target_dir: str | None = None

    @property
    def ok(self) -> bool:
        return self.method != "none" and bool(self.steps)

    @property
    def needs_root(self) -> bool:
        return any(s.root for s in self.steps)

    def commands(self) -> list[str]:
        return [s.display() for s in self.steps]

    def describe(self) -> str:
        lines = [f"{self.action.upper()} {self.tool.name}  via {self.method}"]
        if self.tool.desc:
            lines.append(f"  {self.tool.desc}")
        for n in self.notes:
            lines.append(f"  - {n}")
        for w in self.warnings:
            lines.append(f"  ! {w}")
        if self.steps:
            lines.append("")
            lines.append("Commands:")
            lines.extend(f"  $ {c}" for c in self.commands())
        return "\n".join(lines)
