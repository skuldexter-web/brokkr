"""Consent, install-plan confirmation, live forge log, settings and about dialogs."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Callable

from gi.repository import GLib, Gtk, Pango

from .. import APP_NAME, BRAND, REPO_URL, RUNES, __version__
from ..disclaimer import TEXT as CONSENT_TEXT
from ..disclaimer import TITLE as CONSENT_TITLE
from ..plan import InstallPlan, Step
from . import theme

if TYPE_CHECKING:
    from .app import BrokkrApp


def _mono_view(text: str, height: int = 140) -> Gtk.ScrolledWindow:
    view = Gtk.TextView()
    view.set_editable(False)
    view.set_cursor_visible(False)
    view.set_monospace(True)
    view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    view.set_left_margin(8)
    view.set_right_margin(8)
    view.set_top_margin(6)
    view.set_bottom_margin(6)
    view.get_buffer().set_text(text)
    sw = Gtk.ScrolledWindow()
    sw.set_min_content_height(height)
    sw.add(view)
    return sw


def _dialog(parent: Gtk.Window | None, title: str, width: int = 560) -> Gtk.Dialog:
    dlg = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dlg.set_default_size(width, -1)
    dlg.set_position(Gtk.WindowPosition.CENTER)
    theme.style(dlg, "brokkr")
    area = dlg.get_content_area()
    area.set_spacing(10)
    for side in ("top", "bottom", "start", "end"):
        getattr(area, f"set_margin_{side}")(16)
    return dlg


# ---------------------------------------------------------------- consent
def ask_consent(parent: Gtk.Window | None = None) -> bool:
    dlg = _dialog(parent, f"{APP_NAME} — {CONSENT_TITLE}", 600)
    dlg.set_keep_above(True)
    area = dlg.get_content_area()
    area.pack_start(theme.label(f"{RUNES}   {APP_NAME.upper()}", "h1"), False, False, 0)
    area.pack_start(theme.label(CONSENT_TITLE.upper(), "h2"), False, False, 0)
    body = theme.label(CONSENT_TEXT, wrap=True)
    body.set_max_width_chars(70)
    area.pack_start(body, False, False, 4)
    check = Gtk.CheckButton(label="I only test systems I own or am authorised in writing to test.")
    area.pack_start(check, False, False, 6)
    dlg.add_button("Quit", Gtk.ResponseType.CANCEL)
    agree = dlg.add_button("I agree", Gtk.ResponseType.OK)
    theme.style(agree, "forge")
    agree.set_sensitive(False)
    check.connect("toggled", lambda c: agree.set_sensitive(c.get_active()))
    dlg.show_all()
    resp = dlg.run()
    dlg.destroy()
    return resp == Gtk.ResponseType.OK


# ---------------------------------------------------------------- plan confirmation
RUN, TERMINAL = "run", "terminal"


def confirm_plan(parent: Gtk.Window | None, plan: InstallPlan) -> str | None:
    """Returns RUN, TERMINAL or None."""
    verb = {"install": "Forge", "update": "Re-temper", "remove": "Melt down"}.get(plan.action, plan.action)
    dlg = _dialog(parent, f"{verb} {plan.tool.name}?", 640)
    area = dlg.get_content_area()
    head = Gtk.Box(spacing=10)
    head.pack_start(theme.label(f"{verb} <b>{theme.esc(plan.tool.name)}</b>", "h1", markup=True), False, False, 0)
    head.pack_start(theme.label(f"via {plan.method}", "badge", "cat"), False, False, 0)
    area.pack_start(head, False, False, 0)
    if plan.tool.desc:
        area.pack_start(theme.label(plan.tool.desc, "muted", wrap=True), False, False, 0)
    for n in plan.notes:
        area.pack_start(theme.label("• " + n, wrap=True, selectable=True), False, False, 0)
    for w in plan.warnings:
        area.pack_start(theme.label("⚠ " + w, "warn", wrap=True), False, False, 0)
    if plan.steps:
        area.pack_start(theme.label("Exact commands Brokkr will run:", "h2"), False, False, 4)
        area.pack_start(_mono_view("\n".join("$ " + c for c in plan.commands()), 120), True, True, 0)
        if plan.needs_root:
            area.pack_start(theme.label("Root steps ask for your password (polkit) when they start.", "muted",
                                        wrap=True), False, False, 0)
    dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
    if plan.ok:
        dlg.add_button("Open in terminal", 2)
        go = dlg.add_button(f"⚒ {verb} it", Gtk.ResponseType.OK)
        theme.style(go, "forge")
        go.grab_default()
    dlg.show_all()
    resp = dlg.run()
    dlg.destroy()
    return {Gtk.ResponseType.OK: RUN, 2: TERMINAL}.get(resp)


def confirm_steps(parent: Gtk.Window | None, title: str, steps: list[Step], notes: list[str]) -> bool:
    """Second confirmation (post-clone build steps). Must run on the main loop."""
    dlg = _dialog(parent, title, 620)
    area = dlg.get_content_area()
    area.pack_start(theme.label(title, "h1"), False, False, 0)
    area.pack_start(theme.label("The source is cloned. To finish, Brokkr wants to run:", wrap=True), False, False, 0)
    for n in notes:
        area.pack_start(theme.label("• " + n, "muted", wrap=True), False, False, 0)
    area.pack_start(_mono_view("\n".join("$ " + s.display() for s in steps), 120), True, True, 0)
    dlg.add_button("Skip build", Gtk.ResponseType.CANCEL)
    go = dlg.add_button("⚒ Build", Gtk.ResponseType.OK)
    theme.style(go, "forge")
    dlg.show_all()
    resp = dlg.run()
    dlg.destroy()
    return resp == Gtk.ResponseType.OK


# ---------------------------------------------------------------- forge log
class ForgeLog(Gtk.Window):
    """Live output of an install/update/remove."""

    def __init__(self, parent: Gtk.Window | None, title: str, on_cancel: Callable[[], None]) -> None:
        super().__init__(title=title)
        theme.style(self, "brokkr")
        self.set_transient_for(parent)
        self.set_default_size(760, 420)
        hb = Gtk.HeaderBar(title=f"{RUNES} // {title}")
        hb.set_show_close_button(True)
        self.set_titlebar(hb)
        self.spinner = Gtk.Spinner()
        hb.pack_start(self.spinner)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.view = Gtk.TextView()
        self.view.set_editable(False)
        self.view.set_cursor_visible(False)
        self.view.set_monospace(True)
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.view.set_left_margin(10)
        self.view.set_top_margin(8)
        self.buf = self.view.get_buffer()
        self.tag_cmd = self.buf.create_tag("cmd", foreground=theme.MAGENTA, weight=Pango.Weight.BOLD)
        self.tag_ok = self.buf.create_tag("ok", foreground=theme.GREEN, weight=Pango.Weight.BOLD)
        self.tag_err = self.buf.create_tag("err", foreground="#ff4d6d", weight=Pango.Weight.BOLD)
        self.tag_head = self.buf.create_tag("head", foreground=theme.CYAN, weight=Pango.Weight.BOLD)
        sw = Gtk.ScrolledWindow()
        sw.add(self.view)
        sw.set_vexpand(True)
        box.pack_start(sw, True, True, 0)
        bar = Gtk.Box(spacing=8)
        theme.style(bar, "statusbar")
        self.status = theme.label("forging …", "muted")
        bar.pack_start(self.status, True, True, 0)
        self.cancel_btn = Gtk.Button(label="Cancel")
        theme.style(self.cancel_btn, "danger")
        self._cancel_handler = self.cancel_btn.connect("clicked", lambda *_: on_cancel())
        bar.pack_end(self.cancel_btn, False, False, 0)
        box.pack_start(bar, False, False, 0)
        self.add(box)
        self.spinner.start()
        self._pending: list[str] = []
        self._flush_id = 0

    def append(self, line: str) -> None:
        """Thread-safe: lines are batched and flushed on the main loop."""
        self._pending.append(line)
        if not self._flush_id:
            self._flush_id = GLib.timeout_add(80, self._flush)

    def _flush(self) -> bool:
        self._flush_id = 0
        lines, self._pending = self._pending, []
        end = self.buf.get_end_iter()
        for line in lines:
            tag = None
            if line.startswith("$ "):
                tag = self.tag_cmd
            elif line.startswith("✔"):
                tag = self.tag_ok
            elif line.startswith(("✖", "! ")):
                tag = self.tag_err
            elif line.startswith("ᛒ"):
                tag = self.tag_head
            if tag:
                self.buf.insert_with_tags(end, line + "\n", tag)
            else:
                self.buf.insert(end, line + "\n")
        mark = self.buf.create_mark(None, self.buf.get_end_iter(), False)
        self.view.scroll_to_mark(mark, 0, False, 0, 1)
        self.buf.delete_mark(mark)
        return False

    def finish(self, ok: bool, message: str) -> None:
        self._flush()
        self.spinner.stop()
        self.status.set_text(("✔ " if ok else "✖ ") + message)
        self.cancel_btn.set_label("Close")
        if self._cancel_handler:
            self.cancel_btn.disconnect(self._cancel_handler)
            self._cancel_handler = 0
        self.cancel_btn.connect("clicked", lambda *_: self.destroy())


# ---------------------------------------------------------------- settings
def show_settings(app: "BrokkrApp", parent: Gtk.Window | None = None) -> None:
    cfg = app.core.cfg
    dlg = _dialog(parent, f"{APP_NAME} settings", 520)
    area = dlg.get_content_area()
    grid = Gtk.Grid(column_spacing=12, row_spacing=10)
    area.pack_start(theme.label("Settings", "h1"), False, False, 0)
    area.pack_start(grid, True, True, 0)
    row = 0

    def add(label_text: str, widget: Gtk.Widget, hint: str = "") -> None:
        nonlocal row
        lab = theme.label(label_text)
        grid.attach(lab, 0, row, 1, 1)
        widget.set_hexpand(True)
        grid.attach(widget, 1, row, 1, 1)
        if hint:
            widget.set_tooltip_text(hint)
        row += 1

    ai = Gtk.Switch(active=bool(cfg.get("ai_enabled")), halign=Gtk.Align.START)
    add("AI (local Ollama)", ai)
    url = Gtk.Entry(text=cfg.get("ollama_url"))
    add("Ollama URL", url)
    model = Gtk.ComboBoxText.new_with_entry()
    model.get_child().set_text(cfg.get("ollama_model") or "")
    model.get_child().set_placeholder_text("auto (first available)")
    add("Model", model)

    def fill_models():
        models = app.core.brain.client().models()
        GLib.idle_add(lambda: [model.append_text(m) for m in models] and False)
    threading.Thread(target=fill_models, daemon=True).start()

    proactive = Gtk.ComboBoxText()
    for key, text in (("off", "Off — only speaks when spoken to"),
                      ("quiet", "Quiet — hardware & interfaces"),
                      ("chatty", "Chatty — plus tools from the hoard")):
        proactive.append(key, text)
    proactive.set_active_id(cfg.get("proactive"))
    add("Proactive", proactive)
    roam = Gtk.Switch(active=bool(cfg.get("roam")), halign=Gtk.Align.START)
    add("Walk along the taskbar", roam)
    scale = Gtk.SpinButton.new_with_range(2, 8, 1)
    scale.set_value(int(cfg.get("pet_scale")))
    add("Pet size", scale)
    sleep_after = Gtk.SpinButton.new_with_range(0, 240, 1)
    sleep_after.set_value(float(cfg.get("sleep_after_min")))
    add("Nap after (min, 0 = never)", sleep_after)
    tips = Gtk.SpinButton.new_with_range(5, 600, 5)
    tips.set_value(float(cfg.get("tip_interval_min")))
    add("Tip interval (min)", tips)
    term = Gtk.Entry(text=cfg.get("terminal") or "")
    term.set_placeholder_text("auto (x-terminal-emulator)")
    add("Terminal", term)

    dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
    save = dlg.add_button("Save", Gtk.ResponseType.OK)
    theme.style(save, "forge")
    dlg.show_all()
    if dlg.run() == Gtk.ResponseType.OK:
        cfg.update({
            "ai_enabled": ai.get_active(),
            "ollama_url": url.get_text().strip() or "http://127.0.0.1:11434",
            "ollama_model": model.get_child().get_text().strip(),
            "proactive": proactive.get_active_id() or "quiet",
            "roam": roam.get_active(),
            "pet_scale": int(scale.get_value()),
            "sleep_after_min": int(sleep_after.get_value()),
            "tip_interval_min": int(tips.get_value()),
            "terminal": term.get_text().strip(),
        })
        app.apply_settings()
    dlg.destroy()


def show_about(parent: Gtk.Window | None = None) -> None:
    dlg = _dialog(parent, f"About {APP_NAME}", 460)
    area = dlg.get_content_area()
    area.pack_start(theme.label(RUNES, "runes", xalign=0.5), False, False, 0)
    area.pack_start(theme.label(f"{APP_NAME.upper()}  v{__version__}", "h1", xalign=0.5), False, False, 0)
    area.pack_start(theme.label(f"{BRAND} :: forge-smith of the arsenal", "magenta", xalign=0.5), False, False, 0)
    area.pack_start(theme.label(
        "Kali desktop companion with the BlackArch catalog built in.\n"
        "Install on demand, launch, and ask your local Ollama.\n\nAuthorised security testing only.",
        "muted", wrap=True, xalign=0.5), False, False, 6)
    links = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
    links.pack_start(Gtk.LinkButton.new_with_label(REPO_URL, "GitHub"), False, False, 0)
    links.pack_start(Gtk.LinkButton.new_with_label("https://instagram.com/s.k.7.l.d", "@s.k.7.l.d"), False, False, 0)
    area.pack_start(links, False, False, 0)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)
    dlg.show_all()
    dlg.run()
    dlg.destroy()
