"""SK7LD cyber-neon x Norse theme (GTK3 CSS) and small markup helpers."""

from __future__ import annotations

import html
import re

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

CYAN = "#00f0ff"
MAGENTA = "#ff2bd6"
GOLD = "#ffc83d"
GREEN = "#39ff9f"
MUTED = "#7586ab"
CODE_BG = "#05070c"
CODE_FG = "#b8ffef"

CSS = """
@define-color bk_bg0 #070910;
@define-color bk_bg1 #0c111d;
@define-color bk_bg2 #121a2b;
@define-color bk_line #1d2a44;
@define-color bk_fg #d6e2ff;
@define-color bk_muted #7586ab;
@define-color bk_cyan #00f0ff;
@define-color bk_magenta #ff2bd6;
@define-color bk_gold #ffc83d;
@define-color bk_green #39ff9f;
@define-color bk_red #ff4d6d;

.brokkr { background-color: @bk_bg0; color: @bk_fg; }
.brokkr.bubble { background-color: transparent; }
/* window managers without compositing: GTK falls back to "solid-csd" with a light frame */
.brokkr decoration { box-shadow: 0 0 0 1px alpha(@bk_cyan, 0.35), 0 6px 24px rgba(0, 0, 0, 0.55); }
.brokkr.solid-csd decoration {
  padding: 3px; border-radius: 0; background-color: @bk_bg1; border: 1px solid alpha(@bk_cyan, 0.45); box-shadow: none;
}
.brokkr, .brokkr * {
  font-family: "JetBrains Mono", "Fira Code", "Hack", "DejaVu Sans Mono", monospace;
}
.brokkr headerbar {
  background-image: none; background-color: @bk_bg1; box-shadow: none;
  border-bottom: 1px solid alpha(@bk_cyan, 0.35); min-height: 38px; padding: 0 8px;
}
.brokkr headerbar .title { color: @bk_cyan; font-weight: bold; }
.brokkr headerbar .subtitle { color: @bk_muted; }

.brokkr button {
  background-image: none; background-color: @bk_bg2; color: @bk_fg; box-shadow: none; text-shadow: none;
  border: 1px solid alpha(@bk_cyan, 0.30); border-radius: 6px; padding: 4px 10px; -gtk-icon-shadow: none;
}
.brokkr button:hover { border-color: @bk_cyan; color: @bk_cyan; background-color: alpha(@bk_cyan, 0.08); }
.brokkr button:active, .brokkr button:checked { background-color: alpha(@bk_cyan, 0.20); }
.brokkr button:disabled { color: alpha(@bk_fg, 0.35); border-color: alpha(@bk_muted, 0.25); }
.brokkr button.forge { border-color: @bk_magenta; color: @bk_magenta; font-weight: bold; }
.brokkr button.forge:hover { background-color: alpha(@bk_magenta, 0.16); }
.brokkr button.forge:disabled { color: alpha(@bk_magenta, 0.35); border-color: alpha(@bk_magenta, 0.2); background-color: @bk_bg1; }
.brokkr button.danger:hover { border-color: @bk_red; color: @bk_red; background-color: alpha(@bk_red, 0.10); }
.brokkr button.chip { padding: 1px 9px; border-radius: 11px; min-height: 0; }
.brokkr button.ghost { border-color: transparent; background-color: transparent; }
.brokkr button.ghost:hover { border-color: alpha(@bk_cyan, 0.4); }

.brokkr entry, .brokkr spinbutton {
  background-image: none; background-color: @bk_bg2; color: @bk_fg; box-shadow: none;
  border: 1px solid alpha(@bk_cyan, 0.30); border-radius: 6px; caret-color: @bk_magenta;
}
.brokkr entry { padding: 5px 8px; }
.brokkr entry:focus { border-color: @bk_cyan; box-shadow: 0 0 0 1px alpha(@bk_cyan, 0.45); }
.brokkr entry selection, .brokkr textview text selection { background-color: alpha(@bk_magenta, 0.45); }

.brokkr treeview.view { background-color: @bk_bg0; color: @bk_fg; }
.brokkr treeview.view:selected { background-color: alpha(@bk_cyan, 0.18); color: @bk_cyan; }
.brokkr treeview header button {
  background-color: @bk_bg1; color: @bk_muted; border: none; border-radius: 0;
  border-bottom: 1px solid @bk_line; padding: 3px 6px;
}

.brokkr list { background-color: @bk_bg1; }
.brokkr list row { padding: 5px 10px; }
.brokkr list row label { color: @bk_fg; }
.brokkr list row:hover { background-color: alpha(@bk_cyan, 0.07); }
.brokkr list row:selected { background-color: alpha(@bk_magenta, 0.20); color: @bk_fg; }

.brokkr textview, .brokkr textview text { background-color: #05070c; color: #b8ffef; }
.brokkr scrolledwindow { background-color: transparent; }
.brokkr scrollbar { background-color: transparent; border: none; }
.brokkr scrollbar slider {
  background-color: alpha(@bk_cyan, 0.28); border: none; border-radius: 4px; min-width: 6px; min-height: 6px;
}
.brokkr scrollbar slider:hover { background-color: alpha(@bk_cyan, 0.6); }
.brokkr paned > separator { background-image: none; background-color: @bk_line; min-width: 1px; min-height: 1px; }

.brokkr check, .brokkr radio {
  background-image: none; background-color: @bk_bg2; border: 1px solid alpha(@bk_cyan, 0.5); color: @bk_cyan;
}
.brokkr switch { background-image: none; background-color: @bk_bg2; border: 1px solid alpha(@bk_cyan, 0.4); }
.brokkr switch:checked { background-color: alpha(@bk_cyan, 0.35); }
.brokkr switch slider { background-image: none; background-color: @bk_fg; border: none; box-shadow: none; }
.brokkr combobox button { padding: 3px 8px; }
.brokkr popover, .brokkr-pop {
  background-color: @bk_bg1; color: @bk_fg; border: 1px solid alpha(@bk_cyan, 0.45); border-radius: 8px;
}
.brokkr-pop * { font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace; }

menu.brokkr-menu, .brokkr-menu {
  background-color: @bk_bg1; color: @bk_fg; border: 1px solid alpha(@bk_cyan, 0.45); padding: 4px 0;
}
menu.brokkr-menu menuitem { padding: 5px 14px; }
menu.brokkr-menu menuitem:hover { background-color: alpha(@bk_magenta, 0.25); color: #ffffff; }
menu.brokkr-menu menuitem:disabled label { color: @bk_muted; }
menu.brokkr-menu separator { background-color: @bk_line; min-height: 1px; margin: 4px 0; }
menu.brokkr-menu check, menu.brokkr-menu radio { color: @bk_cyan; }

.brokkr .muted { color: @bk_muted; }
.brokkr .cyan { color: @bk_cyan; }
.brokkr .magenta { color: @bk_magenta; }
.brokkr .gold { color: @bk_gold; }
.brokkr .green { color: @bk_green; }
.brokkr .h1 { font-size: 17pt; font-weight: bold; color: @bk_cyan; }
.brokkr .h2 { font-size: 11pt; font-weight: bold; color: @bk_magenta; }
.brokkr .runes { color: alpha(@bk_cyan, 0.55); }
.brokkr .badge {
  border-radius: 4px; padding: 0 6px; font-size: 8.5pt; background-color: @bk_bg2; color: @bk_muted;
  border: 1px solid @bk_line;
}
.brokkr .badge.ok { color: @bk_bg0; background-color: @bk_green; border-color: @bk_green; font-weight: bold; }
.brokkr .badge.cat { color: @bk_cyan; border-color: alpha(@bk_cyan, 0.45); }
.brokkr .badge.src { color: @bk_gold; border-color: alpha(@bk_gold, 0.45); }
.brokkr .badge.gui { color: @bk_magenta; border-color: alpha(@bk_magenta, 0.45); }
.brokkr .sidebar { background-color: @bk_bg1; border-right: 1px solid @bk_line; }
.brokkr .panel { background-color: @bk_bg1; }
.brokkr .card {
  background-color: @bk_bg1; border: 1px solid @bk_line; border-radius: 8px; padding: 10px;
}
.brokkr .warn { color: @bk_gold; }
.brokkr .msg-user {
  background-color: alpha(@bk_cyan, 0.07); border: 1px solid alpha(@bk_cyan, 0.28); border-radius: 10px;
  padding: 7px 11px;
}
.brokkr .msg-bot {
  background-color: alpha(@bk_magenta, 0.05); border: 1px solid alpha(@bk_magenta, 0.28); border-radius: 10px;
  padding: 7px 11px;
}
.brokkr .msg-sys { color: @bk_muted; font-size: 9pt; }
.brokkr .who-user { color: @bk_cyan; font-weight: bold; font-size: 8.5pt; }
.brokkr .who-bot { color: @bk_magenta; font-weight: bold; font-size: 8.5pt; }
.brokkr .statusbar {
  background-color: @bk_bg1; border-top: 1px solid @bk_line; padding: 3px 10px; color: @bk_muted; font-size: 9pt;
}
"""

_installed = False


def install() -> None:
    global _installed
    if _installed:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS.encode())
    screen = Gdk.Screen.get_default()
    if screen is not None:
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    settings = Gtk.Settings.get_default()
    if settings is not None:
        settings.set_property("gtk-application-prefer-dark-theme", True)
    _installed = True


def style(widget: Gtk.Widget, *classes: str) -> Gtk.Widget:
    ctx = widget.get_style_context()
    for c in classes:
        ctx.add_class(c)
    return widget


def label(text: str = "", *classes: str, markup: bool = False, wrap: bool = False, xalign: float = 0.0,
          selectable: bool = False) -> Gtk.Label:
    lab = Gtk.Label()
    if markup:
        lab.set_markup(text)
    else:
        lab.set_text(text)
    lab.set_xalign(xalign)
    if wrap:
        lab.set_line_wrap(True)
        lab.set_line_wrap_mode(2)  # Pango.WrapMode.WORD_CHAR
    lab.set_selectable(selectable)
    return style(lab, *classes)


def esc(text: str) -> str:
    return html.escape(text, quote=False)


_FENCE = re.compile(r"```[^\n]*\n(.*?)(?:```|\Z)", re.S)
_INLINE = re.compile(r"`([^`\n]+)`")
_BOLD = re.compile(r"\*\*([^*\n]+)\*\*")
_ITALIC = re.compile(r"(?<![*\w])\*([^*\n]+?)\*(?![*\w])")


def md_to_pango(text: str) -> str:
    """Tiny markdown subset -> Pango markup (fenced code, `code`, **bold**, headings, bullets)."""
    out: list[str] = []
    pos = 0
    for m in _FENCE.finditer(text):
        out.append(_inline(text[pos:m.start()]))
        code = m.group(1).rstrip("\n")
        out.append(f'<span font_family="monospace" background="{CODE_BG}" foreground="{CODE_FG}">'
                   f'{esc(code)}</span>')
        pos = m.end()
    out.append(_inline(text[pos:]))
    return "".join(out).strip("\n")


def _inline(chunk: str) -> str:
    lines = []
    for line in chunk.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            line = "<b>" + esc(stripped.lstrip("#").strip()) + "</b>"
            lines.append(line)
            continue
        bullet = ""
        if stripped.startswith(("- ", "* ")):
            bullet = "  • "
            line = stripped[2:]
        line = esc(line)
        line = _INLINE.sub(lambda m: f'<span font_family="monospace" foreground="{CYAN}">{m.group(1)}</span>', line)
        line = _BOLD.sub(r"<b>\1</b>", line)
        line = _ITALIC.sub(r"<i>\1</i>", line)
        lines.append(bullet + line)
    return "\n".join(lines)
