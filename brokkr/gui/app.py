"""Gtk.Application: wires the pet, bubbles, chat, arsenal, sentinel and install flows."""

from __future__ import annotations

import getpass
import os
import shlex
import signal
import sys
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import APP_ID, APP_NAME  # noqa: E402
from ..catalog import Tool  # noqa: E402
from ..core import Core  # noqa: E402
from ..disclaimer import needs_consent, record_consent  # noqa: E402
from ..launcher import terminal_argv, write_launch_script  # noqa: E402
from ..plan import InstallPlan  # noqa: E402
from ..sentinel import Event, Sentinel  # noqa: E402
from ..updater import catalog_age_days, plan_updates, refresh_catalog  # noqa: E402
from . import dialogs, theme  # noqa: E402
from .util import call_on_main_and_wait, run_bg  # noqa: E402


class BrokkrApp(Gtk.Application):
    def __init__(self) -> None:
        flags = Gio.ApplicationFlags.FLAGS_NONE
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            flags |= Gio.ApplicationFlags.NON_UNIQUE  # no session bus: skip single-instance check
        super().__init__(application_id=APP_ID, flags=flags)
        self.core: Core | None = None
        self.pet = None
        self.bubble = None
        self._chat = None
        self._arsenal = None
        self._menu = None
        self.sentinel: Sentinel | None = None

    # ------------------------------------------------------------ lifecycle
    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        theme.install()
        GLib.set_application_name(APP_NAME)

    def do_activate(self) -> None:
        if self.pet is not None:
            self.pet.alert(1.5)
            self.bubble.say("", "I'm already here, at your anvil.", seconds=4)
            return
        self.core = Core()
        if needs_consent(self.core.cfg):
            if not dialogs.ask_consent(None):
                self.quit()
                return
            record_consent(self.core.cfg, "gui")
        from .bubble import Bubble
        from .pet import Pet
        self.pet = Pet(self)
        self.add_window(self.pet)
        self.bubble = Bubble(self.pet)
        self.pet.show_all()

        self.sentinel = Sentinel(
            self.core.catalog, on_event=lambda ev: GLib.idle_add(self._on_event, ev),
            interval=float(self.core.cfg.get("sentinel_interval_s", 4)),
            mode=lambda: self.core.cfg.get("proactive", "quiet"),
            tip_minutes=lambda: float(self.core.cfg.get("tip_interval_min", 45)))
        self.core.sentinel = self.sentinel
        run_bg(self.core.apt.names)  # warm the apt index so install plans are instant
        GLib.timeout_add(1800, self._hello)

    def _hello(self) -> bool:
        try:
            user = getpass.getuser()
        except Exception:
            user = "smith"
        self.pet.happy(2.5)
        self.bubble.say(f"Hail, {user}!",
                        f"Brokkr at your anvil. {len(self.core.catalog)} tools in the hoard.\n"
                        "Click me to talk · double-click for the arsenal · right-click for more.",
                        seconds=8, on_click=self.show_chat)
        GLib.timeout_add(9000, self._start_sentinel)
        return False

    def _start_sentinel(self) -> bool:
        self.sentinel.start()
        age = catalog_age_days(self.core.catalog)
        max_age = float(self.core.cfg.get("catalog_max_age_days", 30))
        if self.core.cfg.get("proactive") != "off" and (age is None or age > max_age):
            GLib.timeout_add(20000, self._suggest_catalog_refresh, age)
        return False

    def _suggest_catalog_refresh(self, age) -> bool:
        if self.bubble.get_visible():
            return True  # try again later
        when = "never been refreshed" if age is None else f"is {int(age)} days old"
        self.bubble.say("Catalog", f"My tool index {when}. Pull the latest BlackArch list?",
                        actions=[("↻ Refresh", self.update_catalog), ("Later", lambda: None)])
        return False

    def shutdown_all(self) -> None:
        if self.sentinel:
            self.sentinel.stop()
        if self.pet:
            self.pet.save_position()
        self.quit()

    # ------------------------------------------------------------ sentinel events
    def _on_event(self, ev: Event) -> bool:
        if self.pet is None:
            return False
        if ev.mood == "happy":
            self.pet.happy(2)
        elif ev.mood == "alert":
            self.pet.alert(3)
        actions = []
        if ev.tools:
            actions.append(("⚒ Show tools", lambda: self.show_arsenal(names=ev.tools, title=ev.title)))
        if ev.kind in ("usb", "wifi", "monitor", "bluetooth", "greeting"):
            q = (f"{ev.title}. Which tools from my arsenal fit, and what's a sensible first step "
                 f"for an authorised test?")
            actions.append(("\U0001f4ac Ask Brokkr", lambda: self.show_chat(ask=q)))
        elif ev.kind == "tip" and ev.tools:
            tool = self.core.catalog.get(ev.tools[0])
            if tool:
                actions = [("Details", lambda: self.show_arsenal(select=tool.name))]
        self.bubble.say(ev.title, ev.message, actions=actions)
        return False

    # ------------------------------------------------------------ windows
    def chat_visible(self) -> bool:
        return bool(self._chat and self._chat.get_visible())

    def chat(self):
        if self._chat is None:
            from .chat import ChatWindow
            self._chat = ChatWindow(self)
            self.add_window(self._chat)
        return self._chat

    def show_chat(self, ask: str | None = None) -> None:
        c = self.chat()
        c.present_near_pet()
        if ask:
            c.ask(ask)

    def toggle_chat(self) -> None:
        if self.chat_visible() and self._chat.is_active():
            self._chat.hide()
        else:
            self.show_chat()

    def arsenal(self):
        if self._arsenal is None:
            from .arsenal import ArsenalWindow
            self._arsenal = ArsenalWindow(self)
            self.add_window(self._arsenal)
        return self._arsenal

    def show_arsenal(self, select: str | None = None, names: list[str] | None = None, title: str = "") -> None:
        a = self.arsenal()
        a.show_all()
        a._set_detail(a.selected)
        if names is not None:
            a.show_names(names, title)
        if select:
            a.select(select)
        a.present()

    # ------------------------------------------------------------ menu
    def show_pet_menu(self, ev) -> None:
        menu = Gtk.Menu()
        theme.style(menu, "brokkr-menu")
        self._menu = menu  # keep a reference while it is shown

        def item(label, cb, sensitive=True):
            mi = Gtk.MenuItem(label=label)
            mi.set_sensitive(sensitive)
            mi.connect("activate", lambda *_: cb())
            menu.append(mi)
            return mi

        def sub(label, names):
            mi = Gtk.MenuItem(label=label)
            sm = Gtk.Menu()
            theme.style(sm, "brokkr-menu")
            for n in names[:15]:
                t = self.core.catalog.get(n)
                if not t:
                    continue
                si = Gtk.MenuItem(label=n)
                si.connect("activate", lambda _w, tool=t: self._quick(tool))
                sm.append(si)
            if not names:
                empty = Gtk.MenuItem(label="(empty)")
                empty.set_sensitive(False)
                sm.append(empty)
            mi.set_submenu(sm)
            menu.append(mi)

        item("\U0001f4ac  Chat", self.show_chat)
        item("⚒  Arsenal", self.show_arsenal)
        sub("★  Favourites", self.core.state.favourites())
        sub("↺  Recent", self.core.state.recents())
        menu.append(Gtk.SeparatorMenuItem())
        item("↻  Update catalog", self.update_catalog)
        item("↻  Update installed tools…", lambda: self.update_installed(None))
        pm = Gtk.MenuItem(label="✨  Proactive")
        psub = Gtk.Menu()
        theme.style(psub, "brokkr-menu")
        group = None
        current = self.core.cfg.get("proactive")
        for key, text in (("off", "Off"), ("quiet", "Quiet (hardware)"), ("chatty", "Chatty (+ tips)")):
            r = Gtk.RadioMenuItem.new_with_label_from_widget(group, text)
            group = r
            r.set_active(key == current)
            r.connect("toggled", lambda w, k=key: w.get_active() and self.core.cfg.set("proactive", k))
            psub.append(r)
        pm.set_submenu(psub)
        menu.append(pm)
        roam = Gtk.CheckMenuItem(label="Walk around")
        roam.set_active(bool(self.core.cfg.get("roam")))
        roam.connect("toggled", lambda w: self._set_roam(w.get_active()))
        menu.append(roam)
        if self.pet.state == "sleep":
            item("☀  Wake up", lambda: (self.pet.wake(), self.pet.happy()))
        else:
            item("\U0001f4a4  Nap", self.pet.sleep)
        item("⚙  Settings", lambda: dialogs.show_settings(self))
        menu.append(Gtk.SeparatorMenuItem())
        item("About Brokkr", lambda: dialogs.show_about(None))
        item("Quit", self.shutdown_all)
        menu.show_all()
        if ev is not None:
            menu.popup_at_pointer(ev)
        else:
            menu.popup_at_widget(self.pet, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.SOUTH_WEST, None)

    def _quick(self, tool: Tool) -> None:
        if self.core.detector.status(tool).installed:
            self.request_launch(tool)
        else:
            self.show_arsenal(select=tool.name)

    def _set_roam(self, on: bool) -> None:
        self.core.cfg.set("roam", on)
        if on and self.pet.state == "idle":
            self.pet.state, self.pet.vy = "fall", 0.0

    def apply_settings(self) -> None:
        cfg = self.core.cfg
        self.core.launcher.terminal = cfg.get("terminal", "")
        if self.pet and int(cfg.get("pet_scale")) != self.pet.scale:
            self.pet.set_scale(int(cfg.get("pet_scale")))
        if self.pet and cfg.get("roam") and self.pet.state == "idle":
            self.pet.state, self.pet.vy = "fall", 0.0
        if self._chat:
            self._chat.refresh_status()

    # ------------------------------------------------------------ actions
    def request_launch(self, tool: Tool, args: str = "", sudo: bool = False, parent=None) -> None:
        res = self.core.launcher.launch(tool, args=args, sudo=sudo)
        if res.ok:
            self.pet.happy(1.5)
            self.bubble.say("", f"▶ {res.message}", seconds=4)
        else:
            self.pet.alert(2)
            self.bubble.say(tool.name, res.message,
                            actions=[("↓ Install", lambda: self.request_install(tool, parent))]
                            if "not installed" in res.message else None)

    def request_install(self, tool: Tool, parent=None) -> None:
        self.pet.set_flag("think", True)

        def done(plan, err):
            self.pet.set_flag("think", False)
            if err:
                self.bubble.say(tool.name, f"Could not plan the install: {err}")
                return
            self._confirm_and_run(plan, parent)
        run_bg(lambda: self.core.resolver.plan_install(tool, allow_network=True), done)

    def request_update(self, tool: Tool, parent=None) -> None:
        plan = self.core.resolver.plan_update(tool, self.core.state.install_record(tool.name),
                                              self.core.apt_package_of(tool))
        self._confirm_and_run(plan, parent)

    def request_remove(self, tool: Tool, parent=None) -> None:
        plan = self.core.resolver.plan_remove(tool, self.core.state.install_record(tool.name),
                                              self.core.apt_package_of(tool))
        self._confirm_and_run(plan, parent)

    def _confirm_and_run(self, plan: InstallPlan, parent) -> None:
        if self.core.installer.busy():
            self.bubble.say("One at a time", "I'm already forging something. Patience, smith.")
            return
        choice = dialogs.confirm_plan(parent, plan)
        if choice == dialogs.TERMINAL:
            self._run_in_terminal(plan)
        elif choice == dialogs.RUN:
            self._run_plan(plan, parent)

    def _run_in_terminal(self, plan: InstallPlan) -> None:
        verb = {"install": "install", "update": "update", "remove": "remove"}[plan.action]
        cmd = f"{shlex.quote(sys.executable)} -m brokkr {verb} {shlex.quote(plan.tool.name)}"
        pkg_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cmd = f"PYTHONPATH={shlex.quote(pkg_root)} {cmd}"
        script = write_launch_script(plan.tool, cmd, cwd=None)
        argv = terminal_argv(str(script), self.core.cfg.get("terminal", ""))
        if not argv:
            self.bubble.say("No terminal", "I couldn't find a terminal emulator. Try `brokkr install` in one.")
            return
        import subprocess
        subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _run_plan(self, plan: InstallPlan, parent) -> None:
        cancel = threading.Event()
        log = dialogs.ForgeLog(parent, f"{plan.action} {plan.tool.name}", on_cancel=cancel.set)
        log.show_all()
        self.pet.set_flag("forge", True)
        self.bubble.say("", f"⚒ Forging `{plan.tool.name}` …", seconds=5)

        def confirm(title, steps, notes):
            return bool(call_on_main_and_wait(lambda: dialogs.confirm_steps(log, title, steps, notes)))

        def work():
            return self.core.installer.execute(plan, log=log.append, confirm=confirm, interactive_tty=False,
                                               cancel=cancel)

        def done(res, err):
            self.pet.set_flag("forge", False)
            if err or res is None:
                log.finish(False, str(err))
                self.pet.alert(2)
                return
            log.finish(res.ok, res.message)
            self.core.detector.refresh()
            if self._arsenal:
                self._arsenal.reload()
            if res.ok:
                self.pet.happy(3)
                actions = None
                if plan.action == "install":
                    actions = [("▶ Launch", lambda: self.request_launch(plan.tool)),
                               ("\U0001f4ac How to use", lambda: self.show_chat(
                                   ask=self.core.brain.explain_prompt(plan.tool)))]
                self.bubble.say("Forged!" if not res.partial else "Partly forged", res.message, actions=actions)
            else:
                self.pet.alert(3)
                self.bubble.say("The forge cooled", res.message)
        run_bg(work, done, name="brokkr-forge")

    def update_installed(self, parent=None) -> None:
        def done(plans, err):
            if err or not plans:
                self.bubble.say("Updates", "Nothing installed via Brokkr or apt from the catalog yet."
                                if not err else f"Could not check: {err}")
                return
            self.show_arsenal(names=[p.tool.name for p in plans], title="updatable")
            self.bubble.say("Updates", f"{len(plans)} installed tool(s) can be re-tempered. Pick one in the "
                            "arsenal and press ↻ Update - each one shows its commands first.", seconds=10)
        run_bg(lambda: plan_updates(self.core.catalog, self.core.state, self.core.detector, self.core.resolver),
               done)

    def update_catalog(self) -> None:
        self.pet.set_flag("forge", True)
        self.bubble.say("", "Fetching the BlackArch tool list …", seconds=4)

        def done(res, err):
            self.pet.set_flag("forge", False)
            if err or res is None or not res.ok:
                self.pet.alert(2)
                self.bubble.say("Catalog", (res.message if res else str(err)))
                return
            self.pet.happy(2)
            self.bubble.say("Catalog refreshed", res.message)
            if self._arsenal:
                self._arsenal.reload()
        run_bg(lambda: refresh_catalog(self.core.catalog), done)


def run(argv: list[str] | None = None) -> int:
    if Gdk.Display.get_default() is None and not Gtk.init_check(sys.argv)[0]:
        print("brokkr: cannot open a display", file=sys.stderr)
        return 1
    app = BrokkrApp()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda *_: app.shutdown_all() or False)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_: app.shutdown_all() or False)
    return app.run(argv or sys.argv[:1])
