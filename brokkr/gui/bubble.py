"""Speech bubbles above the pet (transparent popup with a neon border and a tail)."""

from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING, Callable

import cairo
from gi.repository import Gdk, GLib, Gtk, Pango

from . import theme

if TYPE_CHECKING:
    from .pet import Pet

TAIL = 12
PAD = 12
RADIUS = 10

Action = tuple[str, Callable[[], None]]


def _bubble_markup(text: str) -> str:
    out = theme.esc(text)
    out = re.sub(r"`([^`\n]+)`",
                 lambda m: f'<span font_family="monospace" foreground="{theme.CYAN}">{m.group(1)}</span>', out)
    return out


class Bubble(Gtk.Window):
    def __init__(self, pet: "Pet") -> None:
        super().__init__(type=Gtk.WindowType.POPUP)
        self.pet = pet
        self.below = False
        self._hide_timer = 0
        self._on_click: Callable[[], None] | None = None
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        self.composited = bool(visual is not None and screen.is_composited())
        if visual is not None and self.composited:
            self.set_visual(visual)
        self.set_app_paintable(True)
        theme.style(self, "brokkr", "bubble")
        self.connect("draw", self._on_draw)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", self._on_press)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.outer = outer
        head = Gtk.Box(spacing=8)
        self.title = theme.label("", "h2")
        self.title.set_hexpand(True)
        close = Gtk.Button(label="×")
        theme.style(close, "ghost")
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.connect("clicked", lambda *_: self.dismiss())
        head.pack_start(self.title, True, True, 0)
        head.pack_end(close, False, False, 0)
        self.text = theme.label("", wrap=True)
        self.text.set_max_width_chars(38)
        self.text.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.actions = Gtk.FlowBox()
        self.actions.set_selection_mode(Gtk.SelectionMode.NONE)
        self.actions.set_max_children_per_line(3)
        self.actions.set_column_spacing(6)
        self.actions.set_row_spacing(4)
        outer.pack_start(head, False, False, 0)
        outer.pack_start(self.text, False, False, 0)
        outer.pack_start(self.actions, False, False, 0)
        self.add(outer)
        pet.move_listeners.append(self._follow)

    # ------------------------------------------------------------------ API
    def say(self, title: str, text: str, actions: list[Action] | None = None, seconds: float | None = None,
            on_click: Callable[[], None] | None = None) -> None:
        self.title.set_text(title)
        self.title.set_visible(bool(title))
        self.text.set_markup(_bubble_markup(text))
        longest = max((len(line) for line in text.splitlines()), default=10)
        self.text.set_width_chars(max(14, min(38, longest)))
        for child in self.actions.get_children():
            self.actions.remove(child)
        for label, cb in (actions or [])[:4]:
            btn = Gtk.Button(label=label)
            theme.style(btn, "chip")
            btn.connect("clicked", self._run_action, cb)
            self.actions.add(btn)
        self.actions.set_visible(bool(actions))
        self._on_click = on_click
        self.show_all()
        if not actions:
            self.actions.hide()
        nat = self.get_preferred_size()[1]
        self.resize(max(nat.width, 180), nat.height)
        GLib.idle_add(self._follow)
        if self._hide_timer:
            GLib.source_remove(self._hide_timer)
            self._hide_timer = 0
        secs = seconds if seconds is not None else float(self.pet.cfg.get("bubble_seconds", 9))
        if actions:
            secs = max(secs, 16)
        if secs > 0:
            self._hide_timer = GLib.timeout_add(int(secs * 1000), self._auto_hide)

    def dismiss(self) -> None:
        if self._hide_timer:
            GLib.source_remove(self._hide_timer)
            self._hide_timer = 0
        self.hide()

    # ------------------------------------------------------------------ internals
    def _auto_hide(self) -> bool:
        self._hide_timer = 0
        self.hide()
        return False

    def _run_action(self, _btn, cb: Callable[[], None]) -> None:
        self.dismiss()
        cb()

    def _on_press(self, _w, ev) -> bool:
        if ev.button == 1 and self._on_click:
            cb = self._on_click
            self.dismiss()
            cb()
            return True
        return False

    def _follow(self) -> bool:
        if not self.get_visible():
            return False
        px, py, pw, ph = self.pet.anchor()
        req = self.get_preferred_size()[1]
        bw, bh = max(req.width, 180), req.height
        display = Gdk.Display.get_default()
        mon = display.get_monitor_at_point(px + pw // 2, py + ph // 2) or display.get_monitor(0)
        wa = mon.get_workarea()
        x = px + pw // 2 - bw // 2
        y = py - bh + int(ph * 0.08)
        self.below = y < wa.y
        if self.below:
            y = py + ph - int(ph * 0.05)
        x = max(wa.x + 4, min(x, wa.x + wa.width - bw - 4))
        self._tail_x = max(RADIUS + TAIL, min(px + pw // 2 - x, bw - RADIUS - TAIL))
        margin_top = PAD + (TAIL if self.below else 0)
        margin_bottom = PAD + (0 if self.below else TAIL)
        self.outer.set_margin_top(margin_top)
        self.outer.set_margin_bottom(margin_bottom)
        self.outer.set_margin_start(PAD + 2)
        self.outer.set_margin_end(PAD - 2)
        self.move(int(x), int(y))
        self.queue_draw()
        return False

    def _on_draw(self, _w, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w, h = alloc.width, alloc.height
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        top = TAIL if self.below else 0
        bottom = h - (0 if self.below else TAIL)
        x0, y0, x1, y1 = 1.5, top + 1.5, w - 1.5, bottom - 1.5
        tx = getattr(self, "_tail_x", w / 2)
        r = RADIUS
        cr.new_path()
        cr.arc(x0 + r, y0 + r, r, math.pi, 1.5 * math.pi)
        if self.below:
            cr.line_to(tx - TAIL * 0.7, y0)
            cr.line_to(tx, 1.5)
            cr.line_to(tx + TAIL * 0.7, y0)
        cr.arc(x1 - r, y0 + r, r, 1.5 * math.pi, 2 * math.pi)
        cr.arc(x1 - r, y1 - r, r, 0, 0.5 * math.pi)
        if not self.below:
            cr.line_to(tx + TAIL * 0.7, y1)
            cr.line_to(tx, h - 1.5)
            cr.line_to(tx - TAIL * 0.7, y1)
        cr.arc(x0 + r, y1 - r, r, 0.5 * math.pi, math.pi)
        cr.close_path()
        cr.set_source_rgba(0.047, 0.067, 0.114, 0.97 if self.composited else 1.0)
        cr.fill_preserve()
        # neon edge: soft glow + crisp line
        cr.set_source_rgba(0.0, 0.94, 1.0, 0.18)
        cr.set_line_width(4)
        cr.stroke_preserve()
        cr.set_source_rgba(0.0, 0.94, 1.0, 0.9)
        cr.set_line_width(1.4)
        cr.stroke()
        # tiny magenta rune-notch top-left
        cr.set_source_rgba(1.0, 0.17, 0.84, 0.95)
        cr.rectangle(x0 + r + 2, y0 - 0.5, 18, 2)
        cr.fill()
        return False
