"""Forge chat: talk to Brokkr (local Ollama), with action chips for every tool he names."""

from __future__ import annotations

import shlex
import threading
import time
from typing import TYPE_CHECKING

from gi.repository import Gdk, GLib, Gtk, Pango

from .. import RUNES
from ..ai.brain import Reply
from ..ai.ollama import OllamaError
from ..catalog import Tool
from . import theme
from .util import run_bg

if TYPE_CHECKING:
    from .app import BrokkrApp

HELP = """Commands (work without Ollama too):
/search <words>   search the arsenal
/info <tool>      open a tool in the arsenal
/install <tool>   install (asks first)
/run <tool> [args] launch an installed tool
/fav <tool>       toggle favourite
/favs  /recent    your favourites / recent tools
/hw               hardware Brokkr sees
/model <name>     switch Ollama model
/update-catalog   refresh from BlackArch
/clear            new conversation"""


class Message(Gtk.Box):
    def __init__(self, role: str, text: str = "") -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.role = role
        who = {"user": "YOU", "assistant": f"{RUNES[:2]} BROKKR", "system": ""}.get(role, "")
        if who:
            self.pack_start(theme.label(who, "who-user" if role == "user" else "who-bot",
                                        xalign=1.0 if role == "user" else 0.0), False, False, 0)
        self.body = Gtk.Label()
        self.body.set_line_wrap(True)
        self.body.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.body.set_selectable(True)
        self.body.set_can_focus(False)
        self.body.set_xalign(0.0)
        self.body.set_max_width_chars(64)
        frame = Gtk.Box()
        frame.pack_start(self.body, True, True, 0)
        theme.style(frame, {"user": "msg-user", "assistant": "msg-bot"}.get(role, "msg-sys"))
        frame.set_halign(Gtk.Align.END if role == "user" else Gtk.Align.START)
        self.pack_start(frame, False, False, 0)
        self.chips = Gtk.FlowBox()
        self.chips.set_selection_mode(Gtk.SelectionMode.NONE)
        self.chips.set_max_children_per_line(6)
        self.chips.set_column_spacing(6)
        self.chips.set_row_spacing(4)
        self.chips.set_min_children_per_line(2)
        self.chips.set_homogeneous(False)
        self.pack_start(self.chips, False, False, 2)
        self.text = ""
        self.set_text(text)

    def set_text(self, text: str) -> None:
        self.text = text
        if self.role == "user":
            self.body.set_text(text)
        else:
            try:
                self.body.set_markup(theme.md_to_pango(text) or " ")
            except GLib.Error:
                self.body.set_text(text)


class ChatWindow(Gtk.Window):
    def __init__(self, app: "BrokkrApp") -> None:
        super().__init__(title="Brokkr — forge chat")
        self.app = app
        self.core = app.core
        theme.style(self, "brokkr")
        self.set_default_size(560, 680)
        self.set_icon_name("utilities-terminal")
        self.history: list[dict] = []
        self.stop_event: threading.Event | None = None
        self.busy = False

        hb = Gtk.HeaderBar(title=f"{RUNES} // FORGE CHAT")
        hb.set_show_close_button(True)
        hb.set_subtitle("checking the forge-fire …")
        self.hb = hb
        self.set_titlebar(hb)
        arsenal_btn = Gtk.Button(label="⚒ Arsenal")
        arsenal_btn.connect("clicked", lambda *_: app.show_arsenal())
        hb.pack_end(arsenal_btn)
        clear_btn = Gtk.Button(label="New")
        clear_btn.set_tooltip_text("Start a new conversation")
        clear_btn.connect("clicked", lambda *_: self.clear())
        hb.pack_end(clear_btn)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(self.list, f"set_margin_{side}")(14)
        self.scroller.add(self.list)
        self.scroller.set_vexpand(True)
        root.pack_start(self.scroller, True, True, 0)

        bar = Gtk.Box(spacing=8)
        for side in ("top", "bottom", "start", "end"):
            getattr(bar, f"set_margin_{side}")(10)
        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("Ask Brokkr …  (/help for commands)")
        self.entry.connect("activate", lambda *_: self._on_send())
        self.send_btn = Gtk.Button(label="Send")
        theme.style(self.send_btn, "forge")
        self.send_btn.connect("clicked", lambda *_: self._on_send())
        bar.pack_start(self.entry, True, True, 0)
        bar.pack_end(self.send_btn, False, False, 0)
        root.pack_start(bar, False, False, 0)
        self.add(root)
        self.connect("delete-event", self._on_close)
        self.connect("key-press-event", self._on_key)
        self._greet()

    # ------------------------------------------------------------ window plumbing
    def _on_close(self, *_):
        self.hide()
        return True

    def _on_key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            if self.busy and self.stop_event:
                self.stop_event.set()
            else:
                self.hide()
            return True
        return False

    def present_near_pet(self) -> None:
        if not self.get_visible():
            px, py, pw, ph = self.app.pet.anchor()
            w, h = self.get_size()
            display = Gdk.Display.get_default()
            mon = display.get_monitor_at_point(px + pw // 2, py + ph // 2) or display.get_monitor(0)
            wa = mon.get_workarea()
            x = px + pw // 2 - w // 2
            x = max(wa.x + 8, min(x, wa.x + wa.width - w - 8))
            y = max(wa.y + 8, py - h - 10)
            self.move(x, y)
        self.show_all()
        self.present()
        self.entry.grab_focus()
        self.refresh_status()

    def refresh_status(self) -> None:
        def work():
            return self.core.brain.status()

        def done(res, err):
            if err or not res:
                return
            online, model = res
            if not self.core.cfg.get("ai_enabled"):
                self.hb.set_subtitle("AI off · catalog mode")
            elif online and model:
                self.hb.set_subtitle(f"ollama · {model}")
            elif online:
                self.hb.set_subtitle("ollama running · no models pulled")
            else:
                self.hb.set_subtitle("ollama offline · catalog mode")
        run_bg(work, done)

    # ------------------------------------------------------------ messages
    def _greet(self) -> None:
        self.add_message("assistant",
                         "Hail! I'm **Brokkr**, smith of the SK7LD arsenal. "
                         f"{len(self.core.catalog)} tools in the hoard. Ask me what to use for a job, "
                         "e.g. *\"capture a WPA handshake\"* or *\"decode 433 MHz sensors\"*. "
                         "Type `/help` for commands.")

    def add_message(self, role: str, text: str) -> Message:
        msg = Message(role, text)
        self.list.pack_start(msg, False, False, 0)
        msg.show_all()
        msg.chips.hide()
        self._scroll_end()
        return msg

    def _scroll_end(self) -> None:
        def go():
            adj = self.scroller.get_vadjustment()
            adj.set_value(adj.get_upper() - adj.get_page_size())
            return False
        GLib.timeout_add(30, go)

    def clear(self) -> None:
        if self.stop_event:
            self.stop_event.set()
        for child in self.list.get_children():
            self.list.remove(child)
        self.history = []
        self._greet()

    def add_chips(self, msg: Message, tools: list[Tool]) -> None:
        for child in msg.chips.get_children():
            msg.chips.remove(child)
        if not tools:
            return
        status = self.core.detector.snapshot(self.core.catalog)
        for t in tools:
            st = status.get(t.name)
            mark = "✔" if st and st.installed else "○"
            btn = Gtk.Button(label=f"{mark} {t.name}")
            theme.style(btn, "chip")
            btn.set_tooltip_text(t.desc)
            btn.connect("clicked", self._chip_popover, t)
            msg.chips.add(btn)
        msg.chips.show_all()

    def _chip_popover(self, btn: Gtk.Button, tool: Tool) -> None:
        pop = Gtk.Popover.new(btn)
        theme.style(pop, "brokkr-pop")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(10)
        st = self.core.detector.status(tool)
        title = theme.label(f"<b>{theme.esc(tool.name)}</b>  <span foreground='{theme.MUTED}'>"
                            f"{theme.esc(tool.category)}</span>", markup=True)
        box.pack_start(title, False, False, 0)
        desc = theme.label(tool.desc, wrap=True)
        desc.set_max_width_chars(42)
        box.pack_start(desc, False, False, 0)
        row = Gtk.Box(spacing=6)

        def act(label_text, cb, cls=None):
            b = Gtk.Button(label=label_text)
            if cls:
                theme.style(b, cls)
            b.connect("clicked", lambda *_: (pop.popdown(), cb()))
            row.pack_start(b, False, False, 0)

        if st.installed:
            act("▶ Launch", lambda: self.app.request_launch(tool, parent=self), "forge")
        else:
            act("↓ Install", lambda: self.app.request_install(tool, parent=self), "forge")
        act("Details", lambda: self.app.show_arsenal(select=tool.name))
        fav = self.core.state.is_fav(tool.name)
        act("★" if fav else "☆", lambda: self.core.state.toggle_fav(tool.name))
        act("Explain", lambda: self.ask(self.core.brain.explain_prompt(tool)))
        box.pack_start(row, False, False, 0)
        pop.add(box)
        box.show_all()
        pop.popup()

    # ------------------------------------------------------------ sending
    def _on_send(self) -> None:
        if self.busy:
            if self.stop_event:
                self.stop_event.set()
            return
        text = self.entry.get_text().strip()
        if not text:
            return
        self.entry.set_text("")
        self.ask(text)

    def ask(self, text: str) -> None:
        if not self.get_visible():
            self.present_near_pet()
        if self.busy:
            return
        if text.startswith("/"):
            self.add_message("user", text)
            self._command(text)
            return
        self.add_message("user", text)
        bot = self.add_message("assistant", "…")
        self._set_busy(True)
        self.app.pet.set_flag("think", True)
        stop = threading.Event()
        self.stop_event = stop
        history = list(self.history)
        state = {"text": "", "last": 0.0, "started": False}

        def push(final=False):
            bot.set_text(state["text"] or "…")
            if not final:
                self._scroll_end()
            return False

        def work():
            try:
                stream, ctx = self.core.brain.ask_stream(text, history, stop)
                for piece in stream:
                    if not state["started"]:
                        state["started"] = True
                        GLib.idle_add(self._talking)
                    state["text"] += piece
                    now = time.time()
                    if now - state["last"] > 0.06:
                        state["last"] = now
                        GLib.idle_add(push)
                if stop.is_set():
                    state["text"] += "\n\n*(stopped)*"
                return Reply(state["text"], self.core.brain.mentions(state["text"], ctx))
            except OllamaError as exc:
                return self.core.brain.offline_answer(text, str(exc))

        def done(reply: Reply | None, err):
            self._set_busy(False)
            self.app.pet.set_flag("think", False)
            self.app.pet.set_flag("talk", False)
            if err or reply is None:
                bot.set_text(f"✖ {err}")
                return
            bot.set_text(reply.text)
            self.add_chips(bot, reply.tools)
            if not reply.offline:
                self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": reply.text}]
            self._scroll_end()
            if not self.is_active():
                self.app.bubble.say("Brokkr", reply.text[:160] + ("…" if len(reply.text) > 160 else ""),
                                    on_click=self.present_near_pet)

        run_bg(work, done, name="brokkr-chat")

    def _talking(self) -> bool:
        self.app.pet.set_flag("think", False)
        self.app.pet.set_flag("talk", True)
        return False

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.send_btn.set_label("Stop" if busy else "Send")

    # ------------------------------------------------------------ slash commands
    def _command(self, text: str) -> None:
        try:
            parts = shlex.split(text)
        except ValueError:
            parts = text.split()
        cmd, args = parts[0].lower(), parts[1:]
        core = self.core
        say = lambda t, tools=None: self.add_chips(self.add_message("assistant", t), tools or [])

        def tool_arg() -> Tool | None:
            if not args:
                say("Which tool?")
                return None
            t = core.catalog.get(args[0])
            if not t:
                hits = core.catalog.suggest(args[0])
                say(f"No tool called `{args[0]}`." + (" Did you mean:" if hits else ""), hits)
            return t

        if cmd in ("/help", "/?"):
            say("```\n" + HELP + "\n```")
        elif cmd == "/search":
            hits = core.catalog.search(" ".join(args), limit=12)
            say(f"{len(hits)} best matches for `{' '.join(args)}`:" if hits else "Nothing matched.", hits)
        elif cmd == "/info":
            t = tool_arg()
            if t:
                self.app.show_arsenal(select=t.name)
        elif cmd == "/install":
            t = tool_arg()
            if t:
                self.app.request_install(t, parent=self)
        elif cmd == "/run":
            t = tool_arg()
            if t:
                self.app.request_launch(t, args=shlex.join(args[1:]), parent=self)
        elif cmd == "/fav":
            t = tool_arg()
            if t:
                on = core.state.toggle_fav(t.name)
                say(f"★ `{t.name}` {'added to' if on else 'removed from'} favourites.")
        elif cmd == "/favs":
            tools = [core.catalog.get(n) for n in core.state.favourites()]
            say("Your favourites:" if tools else "No favourites yet - `/fav <tool>`.", [t for t in tools if t])
        elif cmd == "/recent":
            tools = [core.catalog.get(n) for n in core.state.recents()]
            say("Recently used:" if tools else "Nothing launched yet.", [t for t in tools if t])
        elif cmd == "/hw":
            hw = core.hardware_summary()
            say("I see: " + ", ".join(hw) if hw else "No interesting hardware on the anvil right now.")
        elif cmd == "/model":
            if args:
                core.cfg.set("ollama_model", args[0])
                say(f"Model set to `{args[0]}`.")
                self.refresh_status()
            else:
                run_bg(lambda: core.brain.client().models(),
                       lambda models, err: say("Models: " + ", ".join(f"`{m}`" for m in models)
                                               if models else "No models (is Ollama running?)."))
        elif cmd == "/update-catalog":
            self.app.update_catalog()
        elif cmd == "/clear":
            self.clear()
        else:
            say(f"Unknown command `{cmd}` - try `/help`.")
