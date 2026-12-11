"""Command-line interface. Same core as the desktop companion; handy over SSH."""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import textwrap
import threading

from . import APP_NAME, BRAND, RUNES, __version__, osguard
from .disclaimer import cli_consent

# ----------------------------------------------------------------- colours
_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


cyan = lambda s: _c("1;38;5;51", s)
magenta = lambda s: _c("38;5;201", s)
gold = lambda s: _c("38;5;220", s)
green = lambda s: _c("38;5;48", s)
dim = lambda s: _c("2", s)
red = lambda s: _c("38;5;196", s)


def banner() -> str:
    return f"{cyan(RUNES)}  {magenta(APP_NAME.upper())} {dim('v' + __version__)}  {dim(BRAND + ' :: forge-smith of the arsenal')}"


def _core():
    from .core import Core
    return Core()


def _mark(st) -> str:
    return green("✔") if st.installed else dim("○")


def _fail(msg: str, code: int = 1) -> int:
    print(red("✖ ") + msg, file=sys.stderr)
    return code


def _get_tool(core, name: str):
    t = core.tool(name)
    if t:
        return t
    hits = core.catalog.suggest(name)
    hint = (" - did you mean: " + ", ".join(h.name for h in hits)) if hits else ""
    print(red("✖ ") + f"unknown tool '{name}'{hint}", file=sys.stderr)
    return None


def _confirm(prompt: str) -> bool:
    if not sys.stdin.isatty():
        print(red("refusing: confirmation needs an interactive terminal"), file=sys.stderr)
        return False
    try:
        return input(f"{gold('?')} {prompt} [y/N] ").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


# ----------------------------------------------------------------- commands
def cmd_search(core, args) -> int:
    query = " ".join(args.terms)
    tools = core.catalog.search(query, category=args.category, limit=None)
    if args.installed:
        tools = [t for t in tools if core.detector.status(t).installed]
    total = len(tools)
    tools = tools[: args.limit]
    width = max((len(t.name) for t in tools), default=10)
    for t in tools:
        st = core.detector.status(t)
        print(f"{_mark(st)} {cyan(t.name.ljust(width))}  {dim(t.category[:18].ljust(18))}  {t.desc[:90]}")
    more = f" (showing {len(tools)})" if total > len(tools) else ""
    print(dim(f"{total} match(es){more}"))
    return 0


def cmd_categories(core, args) -> int:
    for name, count in core.catalog.categories():
        print(f"  {cyan(name.ljust(22))} {count}")
    return 0


def cmd_info(core, args) -> int:
    t = _get_tool(core, args.tool)
    if not t:
        return 1
    st = core.detector.status(t)
    print(banner())
    print(f"\n  {cyan(t.name)}  {dim(t.category)}  {'[gui]' if t.gui else ''}")
    for line in textwrap.wrap(t.desc or "(no description)", 76):
        print("  " + line)
    print(f"\n  status   {green(st.label) if st.installed else dim(st.label)}" + (f"  {dim(st.detail)}" if st.detail else ""))
    print(f"  source   {t.source}" + (f"  ({t.version})" if t.version else ""))
    if t.url:
        print(f"  url      {t.url}")
    if core.state.is_fav(t.name):
        print(f"  {gold('★ favourite')}")
    if not st.installed:
        plan = core.resolver.plan_install(t, allow_network=args.online)
        print("\n" + textwrap.indent(plan.describe(), "  "))
    return 0


def _tty_confirm_steps(title: str, steps, notes) -> bool:
    print(f"\n{gold(title)}")
    for n in notes:
        print(dim(f"  - {n}"))
    for s in steps:
        print(f"  {magenta('$')} {s.display()}")
    return _confirm("Run these commands?")


def _execute(core, plan) -> int:
    print(textwrap.indent(plan.describe(), "  "))
    if not plan.ok:
        return 1
    if not _confirm(f"{plan.action.capitalize()} {plan.tool.name}?"):
        print(dim("cancelled - nothing was changed"))
        return 1
    res = core.installer.execute(plan, log=lambda line: print(dim("  │ ") + line),
                                 confirm=_tty_confirm_steps, interactive_tty=True)
    print((green("✔ ") if res.ok else red("✖ ")) + res.message)
    return 0 if res.ok else 1


def cmd_install(core, args) -> int:
    t = _get_tool(core, args.tool)
    if not t:
        return 1
    st = core.detector.status(t)
    if st.installed and not args.reinstall:
        print(green("✔ ") + f"{t.name} is already {st.label}" + (f" ({st.detail})" if st.detail else ""))
        return 0
    return _execute(core, core.resolver.plan_install(t))


def cmd_update(core, args) -> int:
    if args.tool:
        t = _get_tool(core, args.tool)
        if not t:
            return 1
        plan = core.resolver.plan_update(t, core.state.install_record(t.name), core.apt_package_of(t))
        return _execute(core, plan)
    from .updater import plan_updates
    plans = plan_updates(core.catalog, core.state, core.detector, core.resolver)
    if not plans:
        print(dim("nothing installed via Brokkr or apt from the catalog - nothing to update"))
        return 0
    print(gold(f"{len(plans)} tool(s) can be updated:"))
    for p in plans:
        print(f"  {cyan(p.tool.name.ljust(24))} {p.method}")
    if not args.all:
        print(dim("update one with `brokkr update <tool>`, or all of them with `brokkr update --all`"))
        return 0
    if not _confirm(f"Update all {len(plans)} tools (each one's commands are shown as they run)?"):
        return 1
    failed = 0
    for p in plans:
        res = core.installer.execute(p, log=lambda line: print(dim("  │ ") + line),
                                     confirm=_tty_confirm_steps, interactive_tty=True)
        failed += 0 if res.ok else 1
        print((green("✔ ") if res.ok else red("✖ ")) + res.message)
    return 1 if failed else 0


def cmd_remove(core, args) -> int:
    t = _get_tool(core, args.tool)
    if not t:
        return 1
    plan = core.resolver.plan_remove(t, core.state.install_record(t.name), core.apt_package_of(t))
    return _execute(core, plan)


def cmd_run(core, args) -> int:
    t = _get_tool(core, args.tool)
    if not t:
        return 1
    binary, workdir = core.launcher.resolve_bin(t)
    if not binary and not workdir:
        print(red("✖ ") + f"{t.name} is not installed - `brokkr install {t.name}`", file=sys.stderr)
        return 1
    if args.window:
        res = core.launcher.launch(t, args=shlex.join(args.args), sudo=args.sudo)
        print((green("✔ ") if res.ok else red("✖ ")) + res.message)
        return 0 if res.ok else 1
    core.state.touch_recent(t.name)
    if not binary:
        print(dim(f"no entry point detected - opening a shell in {workdir}"))
        os.chdir(workdir)
        os.execvp(os.environ.get("SHELL", "bash"), [os.environ.get("SHELL", "bash")])
    argv = ([ "sudo"] if args.sudo else []) + [binary] + list(args.args)
    print(dim(f"$ {shlex.join(argv)}"))
    try:
        os.execvp(argv[0], argv)
    except OSError as exc:
        return _fail(f"could not run {t.name}: {exc}")
    return 0


def cmd_fav(core, args) -> int:
    if args.action in ("add", "rm"):
        if not args.tool:
            return _fail("which tool?")
        t = _get_tool(core, args.tool)
        if not t:
            return 1
        core.state.set_fav(t.name, args.action == "add")
        print(gold("★ ") + (f"{t.name} added to favourites" if args.action == "add" else f"{t.name} removed"))
        return 0
    for name in core.state.favourites():
        t = core.tool(name)
        st = core.detector.status(t) if t else None
        print(f"{_mark(st) if st else ' '} {cyan(name)}  {dim(t.desc[:80] if t else '')}")
    return 0


def cmd_recent(core, args) -> int:
    for name in core.state.recents(args.limit):
        print(f"  {cyan(name)}")
    return 0


def cmd_status(core, args) -> int:
    snap = core.detector.snapshot(core.catalog)
    inst = sorted((n for n, s in snap.items() if s.installed), key=str.lower)
    for n in inst:
        print(f"{green('✔')} {cyan(n.ljust(26))} {dim(snap[n].label)}")
    print(dim(f"{len(inst)} of {len(core.catalog)} catalog tools installed"))
    return 0


def cmd_update_catalog(core, args) -> int:
    from .updater import refresh_catalog
    print(dim("fetching the official BlackArch tool list ..."))
    res = refresh_catalog(core.catalog)
    print((green("✔ ") if res.ok else red("✖ ")) + res.message)
    return 0 if res.ok else 1


def cmd_ask(core, args) -> int:
    from .ai.ollama import OllamaError
    question = " ".join(args.question).strip()
    if not question:
        return _fail("ask what?")
    stop = threading.Event()
    try:
        stream, ctx = core.brain.ask_stream(question, [], stop)
        print(magenta("BROKKR › "), end="", flush=True)
        text = ""
        for piece in stream:
            text += piece
            print(piece, end="", flush=True)
        print()
        tools = core.brain.mentions(text, ctx)
    except KeyboardInterrupt:
        stop.set()
        print()
        return 130
    except OllamaError as exc:
        reply = core.brain.offline_answer(question, str(exc))
        print(reply.text)
        tools = reply.tools
    if tools:
        print(dim("\ntools mentioned: ") + ", ".join(
            (green(t.name) if core.detector.status(t).installed else t.name) for t in tools))
        print(dim("install with `brokkr install <tool>` - always asks first"))
    return 0


def cmd_doctor(core, args) -> int:
    from .launcher import find_terminal
    from .system import has_display, has_venv_support, root_prefix, which
    info = osguard.detect()
    rows = []
    rows.append(("OS", info.pretty, info.is_kali))
    rows.append(("python", sys.version.split()[0], sys.version_info >= (3, 10)))
    try:
        import gi  # noqa: F401
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk  # noqa: F401
        rows.append(("GTK 3 (desktop pet)", "python3-gi OK", True))
    except Exception:
        rows.append(("GTK 3 (desktop pet)", "missing: sudo apt install python3-gi gir1.2-gtk-3.0 python3-gi-cairo", False))
    rows.append(("display", "yes" if has_display() else "none (CLI only)", has_display()))
    term = find_terminal(core.cfg.get("terminal", ""))
    rows.append(("terminal", term[0][0] if term else "none found", bool(term)))
    rows.append(("apt index", f"{len(core.apt.names())} packages" if core.apt.names() else "empty - run sudo apt update",
                 bool(core.apt.names())))
    rows.append(("git", which("git") or "missing (apt install git)", bool(which("git"))))
    rows.append(("python3-venv", "ok" if has_venv_support() else "missing (installed on demand)", has_venv_support()))
    rows.append(("go", which("go") or "missing (installed on demand)", bool(which("go"))))
    pref = root_prefix(sys.stdin.isatty())
    rows.append(("root via", " ".join(pref) if pref else ("root" if pref == [] else "none"), pref is not None))
    on, model = core.brain.status()
    rows.append(("ollama", f"{core.cfg.get('ollama_url')} model={model}" if on else
                 f"not reachable at {core.cfg.get('ollama_url')} (optional)", on))
    from . import paths
    on_path = str(paths.bin_dir()) in os.environ.get("PATH", "").split(os.pathsep)
    rows.append(("launchers dir", str(paths.bin_dir()) + ("" if on_path else "  (not on PATH!)"), on_path))
    st = core.catalog.stats()
    rows.append(("catalog", f"{st['total']} tools / {st['categories']} categories {st['by_source']}", True))
    print(banner() + "\n")
    for label, value, ok in rows:
        print(f"  {(green('✔') if ok else gold('!'))} {label.ljust(20)} {value}")
    return 0


def cmd_gui(args) -> int:
    from .system import has_display
    if not has_display():
        return _fail("no graphical session (DISPLAY/WAYLAND_DISPLAY unset) - use the CLI commands, see `brokkr -h`")
    if os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
        # the pet needs X11 window placement, keep-above and input shapes: run through XWayland
        os.environ.setdefault("GDK_BACKEND", "x11")
    try:
        from .gui.app import run
    except ImportError as exc:
        return _fail(f"GTK 3 is missing ({exc}).\n  sudo apt install python3-gi gir1.2-gtk-3.0 python3-gi-cairo")
    return run(sys.argv[:1])


# ----------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="brokkr", formatter_class=argparse.RawDescriptionHelpFormatter,
        description=f"{APP_NAME} {__version__} - {BRAND} desktop companion with the BlackArch arsenal built in.\n"
                    "Kali Linux only. Authorised security testing only.",
        epilog="Run without a command to start the desktop companion.")
    p.add_argument("--version", action="version", version=f"brokkr {__version__}")
    sub = p.add_subparsers(dest="cmd", metavar="command")

    sub.add_parser("gui", help="start the desktop companion (default)")
    s = sub.add_parser("search", help="search the catalog")
    s.add_argument("terms", nargs="*")
    s.add_argument("-c", "--category")
    s.add_argument("-i", "--installed", action="store_true", help="only installed tools")
    s.add_argument("-n", "--limit", type=int, default=40)
    sub.add_parser("categories", help="list categories")
    s = sub.add_parser("info", help="details + install plan for a tool")
    s.add_argument("tool")
    s.add_argument("--online", action="store_true", help="allow a PKGBUILD lookup for unknown sources")
    s = sub.add_parser("install", help="install one tool (always asks first)")
    s.add_argument("tool")
    s.add_argument("--reinstall", action="store_true")
    s = sub.add_parser("run", help="run an installed tool")
    s.add_argument("tool")
    s.add_argument("args", nargs=argparse.REMAINDER)
    s.add_argument("--sudo", action="store_true")
    s.add_argument("-w", "--window", action="store_true", help="open in a new terminal window")
    s = sub.add_parser("update", help="update one installed tool, or list/update all")
    s.add_argument("tool", nargs="?")
    s.add_argument("--all", action="store_true")
    s = sub.add_parser("remove", help="remove a tool Brokkr installed")
    s.add_argument("tool")
    s = sub.add_parser("fav", help="favourites: list | add TOOL | rm TOOL")
    s.add_argument("action", nargs="?", choices=["list", "add", "rm"], default="list")
    s.add_argument("tool", nargs="?")
    s = sub.add_parser("recent", help="recently used tools")
    s.add_argument("-n", "--limit", type=int, default=15)
    sub.add_parser("status", help="installed catalog tools")
    sub.add_parser("update-catalog", help="refresh the catalog from the official BlackArch list")
    s = sub.add_parser("ask", help="ask Brokkr (local Ollama)")
    s.add_argument("question", nargs=argparse.REMAINDER)
    sub.add_parser("doctor", help="check the environment")
    return p


COMMANDS = {
    "search": cmd_search, "categories": cmd_categories, "info": cmd_info, "install": cmd_install,
    "run": cmd_run, "update": cmd_update, "remove": cmd_remove, "fav": cmd_fav, "recent": cmd_recent,
    "status": cmd_status, "update-catalog": cmd_update_catalog, "ask": cmd_ask, "doctor": cmd_doctor,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        osguard.enforce(quiet=args.cmd in (None, "gui"))
    except osguard.UnsupportedOS as exc:
        print(red(str(exc)), file=sys.stderr)
        return 2
    if args.cmd in (None, "gui"):
        return cmd_gui(args)  # the GUI shows its own first-run agreement
    from .config import Config
    if args.cmd != "doctor" and not cli_consent(Config()):
        return 3
    try:
        return COMMANDS[args.cmd](_core(), args)
    except KeyboardInterrupt:
        print()
        return 130
    except BrokenPipeError:
        return 0
