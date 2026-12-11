"""The desktop pet: a transparent, always-on-top, click-through Brokkr sprite.

left click  -> chat        double click -> arsenal
right click -> menu        drag         -> carry him (he drops to the taskbar when roaming)
"""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING, Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_foreign("cairo")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import sprite  # noqa: E402

if TYPE_CHECKING:
    from .app import BrokkrApp

TICK_MS = 50
WALK_SPEED = 3          # px per tick (60 px/s)
GRAVITY = 2.2
CLICK_DELAY_MS = 260


class Pet(Gtk.Window):
    def __init__(self, app: "BrokkrApp") -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL, title="Brokkr")
        self.app = app
        self.cfg = app.core.cfg
        self.scale = max(2, min(8, int(self.cfg.get("pet_scale", 4) or 4)))
        self.w, self.h = sprite.W * self.scale, sprite.H * self.scale

        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_accept_focus(False)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_app_paintable(True)
        self.set_default_size(self.w, self.h)
        self.set_size_request(self.w, self.h)
        self.set_tooltip_text("Brokkr — click: chat · double-click: arsenal · right-click: menu")
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        self.composited = bool(visual is not None and screen.is_composited())
        if visual is not None and self.composited:
            self.set_visual(visual)
        screen.connect("composited-changed", self._on_composited_changed)

        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK)
        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_press)
        self.connect("button-release-event", self._on_release)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("enter-notify-event", self._on_enter)
        self.connect("realize", lambda *_: self.stick())

        # behaviour state
        self.state = "idle"             # idle | walk | sleep | drag | fall
        self.flags: set[str] = set()    # forge | think | talk
        self.alert_until = 0.0
        self.happy_until = 0.0
        self.anim = "idle"
        self.frame = 0
        self.frame_elapsed = 0
        self.flip = False
        self.px, self.py = 0.0, 0.0
        self.vy = 0.0
        self.target_x: float | None = None
        self.next_decision = time.time() + random.uniform(6, 14)
        self.last_interaction = time.time()
        self._press: tuple[float, float, float, float] | None = None
        self._dragging = False
        self._click_timer = 0
        self._surfaces: dict[tuple, cairo.ImageSurface] = {}
        self._regions: dict[tuple, object] = {}
        self._shape_key: tuple | None = None
        self.move_listeners: list[Callable[[], None]] = []

        self._place_initial()
        GLib.timeout_add(TICK_MS, self._tick)

    # ------------------------------------------------------------ geometry
    def _workarea(self) -> Gdk.Rectangle:
        display = Gdk.Display.get_default()
        mon = display.get_monitor_at_point(int(self.px + self.w / 2), int(self.py + self.h / 2)) \
            or display.get_primary_monitor() or display.get_monitor(0)
        return mon.get_workarea()

    def floor_y(self) -> float:
        wa = self._workarea()
        return wa.y + wa.height - self.h

    def _place_initial(self) -> None:
        x, y = self.cfg.get("pet_x"), self.cfg.get("pet_y")
        display = Gdk.Display.get_default()
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and \
                display.get_monitor_at_point(int(x), int(y)) is not None:
            self.px, self.py = float(x), float(y)
        else:
            mon = display.get_primary_monitor() or display.get_monitor(0)
            wa = mon.get_workarea()
            self.px = wa.x + wa.width - self.w - 60
            self.py = wa.y + wa.height - self.h
        if self.cfg.get("roam"):
            self.py = self.floor_y()
        self._clamp()
        self.move(int(self.px), int(self.py))

    def _clamp(self) -> None:
        wa = self._workarea()
        self.px = max(wa.x - self.w * 0.3, min(self.px, wa.x + wa.width - self.w * 0.7))
        self.py = max(wa.y, min(self.py, wa.y + wa.height - self.h))

    def _moved(self) -> None:
        self.move(int(self.px), int(self.py))
        for cb in list(self.move_listeners):
            cb()

    def anchor(self) -> tuple[int, int, int, int]:
        """(x, y, w, h) of the pet on screen, for positioning bubbles."""
        return int(self.px), int(self.py), self.w, self.h

    def save_position(self) -> None:
        self.cfg.update({"pet_x": int(self.px), "pet_y": int(self.py)})

    # ------------------------------------------------------------ moods (public API)
    def set_flag(self, name: str, on: bool) -> None:
        if on:
            self.flags.add(name)
            if self.state in ("walk", "sleep"):
                self.state = "idle"
        else:
            self.flags.discard(name)

    def alert(self, seconds: float = 3.0) -> None:
        self.wake()
        self.alert_until = time.time() + seconds

    def happy(self, seconds: float = 2.0) -> None:
        self.wake()
        self.happy_until = time.time() + seconds

    def wake(self) -> None:
        self.last_interaction = time.time()
        if self.state == "sleep":
            self.state = "idle"
            self.next_decision = time.time() + random.uniform(4, 10)

    def sleep(self) -> None:
        self.state = "sleep"
        self.target_x = None

    def set_scale(self, scale: int) -> None:
        self.scale = max(2, min(8, int(scale)))
        self.w, self.h = sprite.W * self.scale, sprite.H * self.scale
        self._surfaces.clear()
        self._regions.clear()
        self._shape_key = None
        self.set_size_request(self.w, self.h)
        self.resize(self.w, self.h)
        if self.cfg.get("roam"):
            self.py = self.floor_y()
        self._clamp()
        self._moved()
        self.queue_draw()

    # ------------------------------------------------------------ animation loop
    def _current_anim(self) -> str:
        now = time.time()
        if self.state in ("drag", "fall"):
            return "fall"
        for f in ("forge", "think", "talk"):
            if f in self.flags:
                return f
        if self.alert_until > now:
            return "alert"
        if self.happy_until > now:
            return "happy"
        return {"walk": "walk", "sleep": "sleep"}.get(self.state, "idle")

    def _tick(self) -> bool:
        now = time.time()
        anim = self._current_anim()
        redraw = False
        if anim != self.anim:
            self.anim, self.frame, self.frame_elapsed = anim, 0, 0
            redraw = True
        else:
            self.frame_elapsed += TICK_MS
            if self.frame_elapsed >= sprite.frame_ms(anim):
                self.frame_elapsed = 0
                self.frame = (self.frame + 1) % len(sprite.ANIMS[anim])
                redraw = True

        if self.state == "fall":
            self.vy += GRAVITY
            self.py += self.vy
            floor = self.floor_y()
            if self.py >= floor:
                self.py, self.vy = floor, 0.0
                self.state = "idle"
                self.happy(1.2)
                self.save_position()
            self._moved()
        elif self.state == "walk" and self.target_x is not None:
            dx = self.target_x - self.px
            step = min(WALK_SPEED, abs(dx))
            self.px += step if dx > 0 else -step
            self.flip = dx < 0
            self._moved()
            if abs(dx) <= WALK_SPEED:
                self.state, self.target_x = "idle", None
                self.next_decision = now + random.uniform(8, 25)
                self.save_position()
            redraw = True
        elif self.state == "idle" and not self.flags:
            self._decide(now)

        if redraw:
            self.queue_draw()
        return True

    def _decide(self, now: float) -> None:
        sleep_after = float(self.cfg.get("sleep_after_min", 12) or 0) * 60
        if sleep_after and now - self.last_interaction > sleep_after:
            self.sleep()
            return
        if now < self.next_decision:
            return
        self.next_decision = now + random.uniform(8, 25)
        if not self.cfg.get("roam") or self.app.chat_visible():
            return
        if abs(self.py - self.floor_y()) > 2:
            return  # parked somewhere by the user: stay put
        wa = self._workarea()
        lo, hi = wa.x + 10, wa.x + wa.width - self.w - 10
        if random.random() < 0.6:
            target = self.px + random.choice((-1, 1)) * random.uniform(60, 280)
            self.target_x = max(lo, min(hi, target))
            if abs(self.target_x - self.px) > WALK_SPEED * 2:
                self.state = "walk"

    # ------------------------------------------------------------ drawing
    def _surface(self, key: tuple) -> cairo.ImageSurface:
        surf = self._surfaces.get(key)
        if surf is None:
            anim, frame, flip = key
            grid = sprite.frames(anim)[frame]
            data, stride = sprite.to_cairo_argb(grid, flip=flip)
            surf = cairo.ImageSurface.create_for_data(data, cairo.FORMAT_ARGB32, sprite.W, sprite.H, stride)
            self._surfaces[key] = surf
        return surf

    def _paint_sprite(self, cr: cairo.Context, key: tuple) -> None:
        cr.save()
        cr.scale(self.scale, self.scale)
        cr.set_source_surface(self._surface(key), 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()
        cr.restore()

    def _on_draw(self, _widget, cr: cairo.Context) -> bool:
        key = (self.anim, self.frame % len(sprite.ANIMS[self.anim]), self.flip)
        cr.set_operator(cairo.OPERATOR_SOURCE)
        if self.composited:
            cr.set_source_rgba(0, 0, 0, 0)
        else:
            cr.set_source_rgb(0.03, 0.04, 0.07)  # no compositor: a dark plate instead of transparency
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        self._paint_sprite(cr, key)
        self._update_shape(key)
        return False

    def _update_shape(self, key: tuple) -> None:
        """Clicks pass through transparent pixels (only when a compositor makes them transparent)."""
        gdk_win = self.get_window()
        if gdk_win is None or not self.composited or key == self._shape_key:
            return
        region = self._regions.get(key)
        if region is None:
            mask = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.w, self.h)
            mcr = cairo.Context(mask)
            self._paint_sprite(mcr, key)
            region = Gdk.cairo_region_create_from_surface(mask)
            self._regions[key] = region
        gdk_win.input_shape_combine_region(region, 0, 0)
        self._shape_key = key

    def _on_composited_changed(self, screen) -> None:
        visual = screen.get_rgba_visual()
        self.composited = bool(visual is not None and screen.is_composited())
        if not self.composited and self.get_window() is not None:
            self.get_window().input_shape_combine_region(None, 0, 0)
        self._shape_key = None
        self.queue_draw()

    # ------------------------------------------------------------ input
    def _on_enter(self, *_):
        if self.state == "sleep":
            self.wake()
            self.alert(1.2)
        return False

    def _on_press(self, _w, ev: Gdk.EventButton) -> bool:
        self.last_interaction = time.time()
        if ev.button == 3 and ev.type == Gdk.EventType.BUTTON_PRESS:
            self.app.show_pet_menu(ev)
            return True
        if ev.button != 1:
            return False
        if ev.type == Gdk.EventType._2BUTTON_PRESS:
            if self._click_timer:
                GLib.source_remove(self._click_timer)
                self._click_timer = 0
            self._press = None
            self.wake()
            self.app.show_arsenal()
            return True
        if ev.type == Gdk.EventType.BUTTON_PRESS:
            self._press = (ev.x_root, ev.y_root, self.px, self.py)
            self._dragging = False
        return True

    def _on_motion(self, _w, ev: Gdk.EventMotion) -> bool:
        if not self._press:
            return False
        x0, y0, px0, py0 = self._press
        dx, dy = ev.x_root - x0, ev.y_root - y0
        if not self._dragging and (dx * dx + dy * dy) > 25:
            self._dragging = True
            self.state = "drag"
            self.target_x = None
        if self._dragging:
            self.px, self.py = px0 + dx, py0 + dy
            self._moved()
        return True

    def _on_release(self, _w, ev: Gdk.EventButton) -> bool:
        if ev.button != 1 or not self._press:
            return False
        self._press = None
        if self._dragging:
            self._dragging = False
            if self.cfg.get("roam"):
                self.state, self.vy = "fall", 0.0
            else:
                self.state = "idle"
                self._clamp()
                self._moved()
                self.save_position()
            return True
        if not self._click_timer:
            self._click_timer = GLib.timeout_add(CLICK_DELAY_MS, self._single_click)
        return True

    def _single_click(self) -> bool:
        self._click_timer = 0
        self.wake()
        self.app.toggle_chat()
        return False
