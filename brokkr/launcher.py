"""Launch tools: GUI apps detached, CLI tools in a terminal window."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import paths
from .catalog import Tool
from .detector import Detector
from .state import State
from .system import has_display

# How each terminal takes a command. "argv": rest of argv is the command; "string": one string.
TERMINALS: dict[str, tuple[list[str], str]] = {
    "qterminal": (["qterminal", "-e"], "string"),
    "xfce4-terminal": (["xfce4-terminal", "-x"], "argv"),
    "gnome-terminal": (["gnome-terminal", "--"], "argv"),
    "mate-terminal": (["mate-terminal", "-x"], "argv"),
    "konsole": (["konsole", "-e"], "argv"),
    "terminator": (["terminator", "-x"], "argv"),
    "tilix": (["tilix", "-e"], "string"),
    "kitty": (["kitty"], "argv"),
    "alacritty": (["alacritty", "-e"], "argv"),
    "foot": (["foot"], "argv"),
    "wezterm": (["wezterm", "start", "--"], "argv"),
    "lxterminal": (["lxterminal", "-e"], "string"),
    "urxvt": (["urxvt", "-e"], "argv"),
    "xterm": (["xterm", "-e"], "argv"),
}
SEARCH_ORDER = ["x-terminal-emulator", "qterminal", "xfce4-terminal", "gnome-terminal", "konsole",
                "terminator", "tilix", "kitty", "alacritty", "foot", "wezterm", "mate-terminal",
                "lxterminal", "urxvt", "xterm"]


@dataclass
class LaunchResult:
    ok: bool
    message: str


def find_terminal(preferred: str = "") -> tuple[list[str], str] | None:
    """Return (prefix, mode) for the user's terminal emulator."""
    order = [preferred] if preferred else []
    env_term = os.environ.get("TERMINAL", "")
    if env_term:
        order.append(env_term)
    order += SEARCH_ORDER
    for name in order:
        if not name:
            continue
        path = shutil.which(name)
        if not path:
            continue
        real = Path(os.path.realpath(path)).name
        # x-terminal-emulator is a Debian alternative (often a *.wrapper): call the real program
        for key in (name, real, real.removesuffix(".wrapper")):
            if key in TERMINALS:
                prefix, mode = TERMINALS[key]
                return [shutil.which(key) or path] + prefix[1:], mode
        # unknown emulator: Debian policy says `-e command args`
        return [path, "-e"], "argv"
    return None


def terminal_argv(script: str, preferred: str = "") -> list[str] | None:
    term = find_terminal(preferred)
    if not term:
        return None
    prefix, mode = term
    cmd = ["bash", script]
    return prefix + ([shlex.join(cmd)] if mode == "string" else cmd)


def _banner(tool: Tool) -> str:
    desc = tool.desc.replace("'", "'\\''")[:150]
    return (
        f"printf '\\033]0;brokkr :: {tool.name}\\007'\n"
        f"printf '\\n\\033[1;38;5;51m  ᛒᚱᛟᚲᚲᚱ :: {tool.name}\\033[0m  "
        f"\\033[38;5;201m[authorised use only]\\033[0m\\n'\n"
        f"printf '\\033[2m  %s\\033[0m\\n\\n' '{desc}'\n"
    )


def write_launch_script(tool: Tool, command: str | None, cwd: str | None, note: str = "") -> Path:
    """A throw-away script: banner, run the command, then hand over to the user's own shell
    with the command in its history (arrow-up to run it again)."""
    d = paths.cache_dir() / "launch"
    d.mkdir(parents=True, exist_ok=True)
    stamp = f"{int(time.time() * 1000)}"
    script = d / f"{tool.name.replace('/', '_')}-{stamp}.sh"
    rcdir = d / f"rc-{stamp}"
    rcdir.mkdir(exist_ok=True)
    q = shlex.quote(command) if command else "''"
    (rcdir / ".bashrc").write_text(
        "[ -f ~/.bashrc ] && . ~/.bashrc\n" + (f"history -s {q}\n" if command else ""), encoding="utf-8")
    (rcdir / ".zshrc").write_text(
        "[ -f ~/.zshrc ] && ZDOTDIR=$HOME source ~/.zshrc\n" + (f"print -s -- {q}\n" if command else "")
        + "export ZDOTDIR=$HOME\n", encoding="utf-8")
    lines = ["#!/usr/bin/env bash", _banner(tool)]
    if cwd:
        lines.append(f"cd {shlex.quote(cwd)} || true")
    if note:
        lines.append(f"printf '\\033[38;5;214m  %s\\033[0m\\n\\n' {shlex.quote(note)}")
    if command:
        lines.append(f"printf '\\033[38;5;51m$ %s\\033[0m\\n' {q}")
        lines.append(command)
        lines.append("rc=$?")
        lines.append("printf '\\n\\033[2m[brokkr] exited with %s - this shell stays open "
                     "(arrow-up runs it again)\\033[0m\\n' \"$rc\"")
    lines.append(f"rm -f {shlex.quote(str(script))}")
    lines.append('case "$(basename "${SHELL:-bash}")" in')
    lines.append(f"  zsh) export ZDOTDIR={shlex.quote(str(rcdir))}; exec zsh -i ;;")
    lines.append(f"  *) exec bash --rcfile {shlex.quote(str(rcdir / '.bashrc'))} -i ;;")
    lines.append("esac")
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(0o700)
    return script


class Launcher:
    def __init__(self, detector: Detector, state: State, terminal: str = "") -> None:
        self.detector = detector
        self.state = state
        self.terminal = terminal

    def resolve_bin(self, tool: Tool) -> tuple[str | None, str | None]:
        """(binary, working_dir). Binary None + dir set = cloned tool without entry point."""
        rec = self.state.install_record(tool.name)
        if rec and rec.get("method") in ("git", "go", "pip"):
            b = rec.get("bin") or ""
            if b and os.path.exists(b):
                return b, None
            return None, rec.get("path")
        st = self.detector.status(tool)
        return st.bin, None

    def build_command(self, tool: Tool, binary: str, args: str = "", sudo: bool = False) -> str:
        exe = Path(binary).name if self.detector.find_exe(Path(binary).name) == binary else binary
        cmd = shlex.quote(exe)
        if args.strip():
            cmd += " " + args.strip()
        elif not tool.interactive and not tool.gui:
            cmd += " -h"
        return ("sudo " + cmd) if sudo else cmd

    def launch(self, tool: Tool, args: str = "", sudo: bool = False) -> LaunchResult:
        binary, workdir = self.resolve_bin(tool)
        if not binary and not workdir:
            return LaunchResult(False, f"{tool.name} is not installed yet.")
        self.state.touch_recent(tool.name)

        if binary and tool.gui and not sudo and has_display():
            log = paths.logs_dir() / f"{tool.name}.log"
            try:
                with open(log, "ab") as fh:
                    subprocess.Popen([binary] + shlex.split(args), stdout=fh, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
            except (OSError, ValueError) as exc:
                return LaunchResult(False, f"could not start {tool.name}: {exc}")
            return LaunchResult(True, f"{tool.name} started (log: {log})")

        if binary:
            command = self.build_command(tool, binary, args, sudo)
            script = write_launch_script(tool, command, cwd=None)
        else:
            script = write_launch_script(
                tool, None, cwd=workdir,
                note="No entry point was detected - you are in the tool's folder. Check README for usage.")
        if not has_display():
            return LaunchResult(False, f"no graphical session - run it here: bash {script}")
        argv = terminal_argv(str(script), self.terminal)
        if not argv:
            return LaunchResult(False, "No terminal emulator found (install qterminal or xterm).")
        try:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            return LaunchResult(False, f"could not open a terminal: {exc}")
        return LaunchResult(True, f"{tool.name} opened in a terminal")
