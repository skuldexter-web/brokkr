"""Runs an InstallPlan. One tool at a time, output streamed, second confirmation for builds."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import paths
from .builder import detect_build, find_entry, is_managed_wrapper, write_wrapper
from .catalog import Tool
from .detector import Detector
from .plan import BUILD, CMD, FINALIZE, RECORD, REMOVE, InstallPlan, Step
from .state import State
from .system import AptIndex, root_prefix

LogFn = Callable[[str], None]
# confirm(title, steps, notes) -> bool
ConfirmFn = Callable[[str, list, list], bool]

_busy = threading.Lock()


@dataclass
class InstallResult:
    ok: bool
    message: str
    bin: str | None = None
    partial: bool = False


class InstallError(Exception):
    pass


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _open_log(plan: InstallPlan):
    """Append-only audit log per tool: ~/.cache/brokkr/logs/install-<tool>.log."""
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in plan.tool.name) or "tool"
    try:
        fh = open(paths.logs_dir() / f"install-{safe}.log", "a", encoding="utf-8")
        fh.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')}  {plan.action} {plan.tool.name} via {plan.method}\n")
        for cmd in plan.commands():
            fh.write(f"  plan: {cmd}\n")
        return fh
    except OSError:
        return None


class Installer:
    def __init__(self, state: State, detector: Detector, apt: AptIndex) -> None:
        self.state = state
        self.detector = detector
        self.apt = apt

    @staticmethod
    def busy() -> bool:
        return _busy.locked()

    def execute(self, plan: InstallPlan, log: LogFn, confirm: ConfirmFn, interactive_tty: bool,
                cancel: threading.Event | None = None) -> InstallResult:
        if not plan.ok:
            return InstallResult(False, "; ".join(plan.warnings) or "Nothing to do.")
        if not _busy.acquire(blocking=False):
            return InstallResult(False, "Another install is running - one tool at a time.")
        logfile = _open_log(plan)

        def tee(line: str) -> None:
            if logfile:
                try:
                    logfile.write(line.rstrip("\n") + "\n")
                    logfile.flush()
                except OSError:
                    pass
            log(line)
        try:
            result = self._run(plan, tee, confirm, interactive_tty, cancel or threading.Event())
            if logfile:
                tee(f"=== {'ok' if result.ok else 'failed'}{' (partial)' if result.partial else ''}: {result.message}")
            return result
        finally:
            if logfile:
                logfile.close()
            _busy.release()
            self.apt.invalidate()
            self.detector.refresh()

    # ----------------------------------------------------------------- internals
    def _run(self, plan: InstallPlan, log: LogFn, confirm: ConfirmFn, tty: bool,
             cancel: threading.Event) -> InstallResult:
        tool = plan.tool
        self._prefix: list[str] | None = None
        self._prefix_checked = False
        partial = False
        produced_bin: str | None = None
        log(f"ᛒ {plan.action} {tool.name} via {plan.method}")
        try:
            for step in plan.steps:
                if cancel.is_set():
                    raise InstallError("cancelled")
                if step.kind == CMD:
                    self._run_step(step, log, tty, cancel)
                elif step.kind == REMOVE:
                    self._remove(step, log)
                elif step.kind == BUILD:
                    ok = self._build(tool, Path(step.data["path"]), bool(step.data.get("update")), log, confirm,
                                     tty, cancel)
                    partial = partial or not ok
                elif step.kind == FINALIZE:
                    produced_bin = self._finalize(tool, step.data, log)
                elif step.kind == RECORD:
                    self._record(tool, step.data, log)
        except InstallError as exc:
            log(f"✖ {exc}")
            return InstallResult(False, f"{plan.action} of {tool.name} failed: {exc}")
        if partial:
            return InstallResult(True, f"{tool.name}: {plan.action} finished with skipped or failed build steps",
                                 produced_bin, partial=True)
        log(f"✔ {tool.name} {plan.action} complete")
        return InstallResult(True, f"{tool.name} {plan.action} complete", produced_bin)

    def _root(self, tty: bool) -> list[str]:
        if not self._prefix_checked:
            self._prefix = root_prefix(tty)
            self._prefix_checked = True
        if self._prefix is None:
            raise InstallError("this step needs root, but neither sudo nor pkexec is usable here. "
                               "Run `brokkr install <tool>` from a terminal instead.")
        return self._prefix

    def _run_step(self, step: Step, log: LogFn, tty: bool, cancel: threading.Event) -> None:
        argv = list(step.argv)
        if step.root:
            argv = self._root(tty) + argv
        env = dict(os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"      # dead repos must fail, not hang on a password prompt
        env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        if step.env:
            env.update(step.env)
        log(f"$ {step.display()}")
        try:
            proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=None if tty else subprocess.DEVNULL, cwd=step.cwd, env=env,
                                    text=True, errors="replace", bufsize=1,
                                    start_new_session=not tty)
        except FileNotFoundError:
            raise InstallError(f"{argv[0]} not found")
        except OSError as exc:
            raise InstallError(f"{argv[0]}: {exc}")
        watcher = threading.Thread(target=self._watch_cancel, args=(proc, cancel, tty), daemon=True)
        watcher.start()
        assert proc.stdout is not None
        with proc.stdout:
            for line in proc.stdout:
                log(line.rstrip("\n"))
        rc = proc.wait()
        if cancel.is_set():
            raise InstallError("cancelled")
        if rc != 0:
            if step.root and rc in (126, 127) and argv and argv[0] == "pkexec":
                raise InstallError("authorisation was refused or cancelled")
            raise InstallError(f"`{step.argv[0]}` exited with code {rc}")

    @staticmethod
    def _watch_cancel(proc: subprocess.Popen, cancel: threading.Event, tty: bool) -> None:
        while proc.poll() is None:
            if cancel.wait(0.3):
                try:
                    if tty:
                        proc.terminate()
                    else:
                        os.killpg(proc.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    pass
                return

    def _remove(self, step: Step, log: LogFn) -> None:
        for raw in step.argv:
            p = Path(raw)
            if p.is_dir() and _inside(p, paths.tools_dir()):
                log(f"removing {p}")
                shutil.rmtree(p, ignore_errors=True)
            elif (p.is_file() or p.is_symlink()) and _inside(p, paths.bin_dir()) and is_managed_wrapper(p):
                log(f"removing {p}")
                p.unlink(missing_ok=True)
            elif p.exists():
                log(f"refusing to delete {p}: not inside Brokkr's own folders")

    def _build(self, tool: Tool, repo: Path, update: bool, log: LogFn, confirm: ConfirmFn, tty: bool,
               cancel: threading.Event) -> bool:
        steps, notes = detect_build(repo, tool, update=update)
        for n in notes:
            log(f"  - {n}")
        if not steps:
            return True
        if not confirm(f"Build {tool.name}?", steps, notes):
            log("build skipped - the source stays in " + str(repo))
            return False
        for s in steps:
            try:
                self._run_step(s, log, tty, cancel)
            except InstallError as exc:
                if str(exc) == "cancelled":
                    raise
                log(f"! build step failed: {exc} - continuing so you can inspect {repo}")
                return False
        return True

    def _finalize(self, tool: Tool, data: dict, log: LogFn) -> str | None:
        repo = Path(data["path"])
        entry = find_entry(repo, tool)
        wrapper = None
        if entry:
            wrapper = write_wrapper(tool, entry, repo)
            if wrapper:
                log(f"launcher: {wrapper} -> {entry}")
                if str(paths.bin_dir()) not in os.environ.get("PATH", "").split(os.pathsep):
                    log(f"note: {paths.bin_dir()} is not on your PATH yet (log out/in, or add it to ~/.zshrc)")
            else:
                log(f"entry point: {entry} (a foreign file already owns the launcher name)")
        else:
            log(f"no entry point detected - Launch opens a shell in {repo}")
        self.state.record_install(tool.name, {
            "method": data.get("method", "git"),
            "path": str(repo),
            "url": data.get("url", ""),
            "entry": str(entry) if entry else "",
            "wrapper": str(wrapper) if wrapper else "",
            "bin": str(wrapper or entry or ""),
        })
        return str(wrapper or entry) if (wrapper or entry) else None

    def _record(self, tool: Tool, data: dict, log: LogFn) -> None:
        if data.get("forget"):
            self.state.forget_install(tool.name)
            return
        self.state.record_install(tool.name, {k: v for k, v in data.items()})
