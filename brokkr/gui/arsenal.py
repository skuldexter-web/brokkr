"""The arsenal: browse / search the catalog, see install plans, install, launch, favourite."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gi.repository import Gdk, GLib, Gtk, Pango

from .. import RUNES
from ..catalog import Tool
from ..usage import usage_text
from . import theme
from .util import run_bg

if TYPE_CHECKING:
    from .app import BrokkrApp

ALL, FAVS, RECENT, INSTALLED = "•all", "•favs", "•recent", "•installed"
COL_STATUS, COL_NAME, COL_CAT, COL_DESC, COL_FAV = range(5)


class ArsenalWindow(Gtk.Window):
    def __init__(self, app: "BrokkrApp") -> None:
        super().__init__(title="Brokkr — arsenal")
        self.app = app
        self.core = app.core
        theme.style(self, "brokkr")
        self.set_default_size(1180, 720)
        self.filter = ALL
        self.custom_names: list[str] | None = None
        self.custom_title = ""
        self.selected: Tool | None = None
        self._search_timer = 0
        self._plan_token = 0

        hb = Gtk.HeaderBar(title=f"{RUNES} // ARSENAL")
        hb.set_show_close_button(True)
        self.hb = hb
        self.set_titlebar(hb)
        chat_btn = Gtk.Button(label="\U0001f4ac Ask Brokkr")
        chat_btn.connect("clicked", lambda *_: app.show_chat())
        hb.pack_end(chat_btn)
        upd = Gtk.Button(label="↻ Catalog")
        upd.set_tooltip_text("Refresh the catalog from the official BlackArch tool list")
        upd.connect("clicked", lambda *_: app.update_catalog())
        hb.pack_end(upd)
        upd_tools = Gtk.Button(label="↻ Tools")
        upd_tools.set_tooltip_text("Update tools installed via Brokkr / apt")
        upd_tools.connect("clicked", lambda *_: app.update_installed(parent=self))
        hb.pack_end(upd_tools)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.pack1(self._build_sidebar(), False, False)
        inner = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        inner.pack1(self._build_list(), True, False)
        inner.pack2(self._build_detail(), False, False)
        inner.set_position(700)
        paned.pack2(inner, True, False)
        paned.set_position(230)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.pack_start(paned, True, True, 0)
        self.status = theme.label("", "statusbar")
        root.pack_start(self.status, False, False, 0)
        self.add(root)
        self.connect("delete-event", lambda *_: self.hide() or True)
        self.connect("key-press-event", self._on_key)
        self.core.state.subscribe(lambda kind: GLib.idle_add(self._state_changed, kind))
        self.reload()

    # ------------------------------------------------------------ building
    def _build_sidebar(self) -> Gtk.Widget:
        self.cats = Gtk.ListBox()
        self.cats.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.cats.connect("row-selected", self._on_cat)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(self.cats)
        theme.style(sw, "sidebar")
        sw.set_size_request(210, -1)
        return sw

    def _cat_row(self, key: str, text: str, count: int | None, cls: str = "") -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.key = key
        box = Gtk.Box(spacing=6)
        lab = theme.label(text, *(c for c in [cls] if c))
        lab.set_ellipsize(Pango.EllipsizeMode.END)
        box.pack_start(lab, True, True, 0)
        if count is not None:
            box.pack_end(theme.label(str(count), "muted"), False, False, 0)
        row.add(box)
        return row

    def _build_list(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for side in ("top", "start", "end"):
            getattr(box, f"set_margin_{side}")(8)
        top = Gtk.Box(spacing=8)
        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Search tools …  e.g. wifi handshake, sdr, subdomain")
        self.search.connect("search-changed", self._on_search)
        self.search.connect("activate", lambda *_: self._activate_first())
        top.pack_start(self.search, True, True, 0)
        self.only_installed = Gtk.CheckButton(label="installed only")
        self.only_installed.connect("toggled", lambda *_: self.refresh())
        top.pack_start(self.only_installed, False, False, 0)
        box.pack_start(top, False, False, 0)
        self.count = theme.label("", "muted")
        box.pack_start(self.count, False, False, 0)

        self.store = Gtk.ListStore(str, str, str, str, str)
        self.view = Gtk.TreeView(model=self.store)
        self.view.set_headers_visible(True)
        self.view.set_enable_search(False)
        self.view.set_activate_on_single_click(False)

        def col(title, idx, markup=False, expand=False, width=None, ellipsize=False):
            r = Gtk.CellRendererText()
            if ellipsize:
                r.set_property("ellipsize", Pango.EllipsizeMode.END)
            c = Gtk.TreeViewColumn(title, r, **({"markup": idx} if markup else {"text": idx}))
            c.set_expand(expand)
            if width:
                c.set_fixed_width(width)
                c.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
            self.view.append_column(c)
            return r

        col("", COL_STATUS, markup=True, width=28)
        name_r = col("tool", COL_NAME, width=210, ellipsize=True)
        name_r.set_property("foreground", theme.CYAN)
        name_r.set_property("weight", Pango.Weight.BOLD)
        col("★", COL_FAV, width=24).set_property("foreground", theme.GOLD)
        col("category", COL_CAT, width=140, ellipsize=True).set_property("foreground", theme.MUTED)
        col("description", COL_DESC, expand=True, ellipsize=True)
        self.view.get_selection().connect("changed", self._on_select)
        self.view.connect("row-activated", lambda *_: self._primary_action())
        sw = Gtk.ScrolledWindow()
        sw.add(self.view)
        sw.set_vexpand(True)
        box.pack_start(sw, True, True, 0)
        return box

    def _build_detail(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(14)
        head = Gtk.Box(spacing=8)
        self.d_name = theme.label("Pick a tool", "h1", selectable=True)
        self.d_name.set_ellipsize(Pango.EllipsizeMode.END)
        head.pack_start(self.d_name, True, True, 0)
        self.fav_btn = Gtk.Button(label="☆")
        theme.style(self.fav_btn, "ghost")
        self.fav_btn.set_tooltip_text("Favourite")
        self.fav_btn.connect("clicked", lambda *_: self.selected and self.core.state.toggle_fav(self.selected.name))
        head.pack_end(self.fav_btn, False, False, 0)
        box.pack_start(head, False, False, 0)
        self.badges = Gtk.FlowBox()
        self.badges.set_selection_mode(Gtk.SelectionMode.NONE)
        self.badges.set_max_children_per_line(5)
        box.pack_start(self.badges, False, False, 0)
        self.d_desc = theme.label("", wrap=True, selectable=True)
        box.pack_start(self.d_desc, False, False, 0)
        self.d_url = Gtk.LinkButton.new_with_label("https://blackarch.org", "")
        self.d_url.set_halign(Gtk.Align.START)
        box.pack_start(self.d_url, False, False, 0)

        self.d_plan = theme.label("", "muted", wrap=True, selectable=True)
        box.pack_start(self.d_plan, False, False, 0)

        args_row = Gtk.Box(spacing=6)
        self.args = Gtk.Entry()
        self.args.set_placeholder_text("arguments (optional)")
        self.args.connect("activate", lambda *_: self._launch())
        self.sudo = Gtk.CheckButton(label="sudo")
        args_row.pack_start(self.args, True, True, 0)
        args_row.pack_start(self.sudo, False, False, 0)
        box.pack_start(args_row, False, False, 0)

        btns = Gtk.FlowBox()
        btns.set_selection_mode(Gtk.SelectionMode.NONE)
        btns.set_max_children_per_line(3)
        btns.set_column_spacing(6)
        btns.set_row_spacing(6)
        self.b_install = Gtk.Button(label="↓ Install")
        theme.style(self.b_install, "forge")
        self.b_install.connect("clicked", lambda *_: self.selected and self.app.request_install(self.selected, self))
        self.b_launch = Gtk.Button(label="▶ Launch")
        theme.style(self.b_launch, "forge")
        self.b_launch.connect("clicked", lambda *_: self._launch())
        self.b_usage = Gtk.Button(label="? Usage")
        self.b_usage.connect("clicked", lambda *_: self._usage())
        self.b_ask = Gtk.Button(label="\U0001f4ac Explain")
        self.b_ask.connect("clicked", lambda *_: self.selected and self.app.show_chat(
            ask=self.core.brain.explain_prompt(self.selected)))
        self.b_update = Gtk.Button(label="↻ Update")
        self.b_update.connect("clicked", lambda *_: self.selected and self.app.request_update(self.selected, self))
        self.b_remove = Gtk.Button(label="Remove")
        theme.style(self.b_remove, "danger")
        self.b_remove.connect("clicked", lambda *_: self.selected and self.app.request_remove(self.selected, self))
        for b in (self.b_install, self.b_launch, self.b_usage, self.b_ask, self.b_update, self.b_remove):
            btns.add(b)
        box.pack_start(btns, False, False, 0)

        self.usage_view = Gtk.TextView()
        self.usage_view.set_editable(False)
        self.usage_view.set_monospace(True)
        self.usage_view.set_wrap_mode(Gtk.WrapMode.NONE)
        self.usage_view.set_left_margin(8)
        self.usage_view.set_top_margin(6)
        usw = Gtk.ScrolledWindow()
        usw.add(self.usage_view)
        usw.set_vexpand(True)
        usw.set_min_content_height(160)
        box.pack_start(usw, True, True, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(box)
        theme.style(sw, "panel")
        sw.set_size_request(400, -1)
        self._set_detail(None)
        return sw

    # ------------------------------------------------------------ data
    def reload(self) -> None:
        """Rebuild the category list (after a catalog refresh) and the tool list."""
        selected_key = self.filter
        for row in self.cats.get_children():
            self.cats.remove(row)
        snap = self.core.detector.snapshot(self.core.catalog)
        installed = sum(1 for s in snap.values() if s.installed)
        self.cats.add(self._cat_row(ALL, "⌂  All tools", len(self.core.catalog), "cyan"))
        self.cats.add(self._cat_row(FAVS, "★  Favourites", len(self.core.state.favourites()), "gold"))
        self.cats.add(self._cat_row(RECENT, "↺  Recent", len(self.core.state.recents()), "magenta"))
        self.cats.add(self._cat_row(INSTALLED, "✔  Installed", installed, "green"))
        for name, count in self.core.catalog.categories():
            self.cats.add(self._cat_row("cat:" + name, name, count))
        self.cats.show_all()
        for row in self.cats.get_children():
            if row.key == selected_key:
                self.cats.select_row(row)
                break
        self.hb.set_subtitle(f"{len(self.core.catalog)} tools · {installed} installed")
        self.refresh()

    def show_names(self, names: list[str], title: str) -> None:
        """Show an ad-hoc set of tools (e.g. suggestions for new hardware)."""
        self.custom_names = names
        self.custom_title = title
        self.cats.unselect_all()
        self.search.set_text("")
        self.refresh()

    def _tools_for_filter(self) -> list[Tool]:
        core = self.core
        q = self.search.get_text().strip()
        if self.custom_names is not None:
            tools = [t for t in (core.catalog.get(n) for n in self.custom_names) if t]
            return core.catalog.search(q, names=[t.name for t in tools]) if q else tools
        if self.filter == FAVS:
            names = core.state.favourites()
        elif self.filter == RECENT:
            names = core.state.recents(40)
        elif self.filter == INSTALLED:
            names = sorted(core.detector.installed_names(core.catalog), key=str.lower)
        else:
            names = None
        if names is not None:
            if q:
                return core.catalog.search(q, names=names)
            return [t for t in (core.catalog.get(n) for n in names) if t]
        cat = self.filter[4:] if self.filter.startswith("cat:") else None
        return core.catalog.search(q, category=cat)

    def refresh(self) -> None:
        tools = self._tools_for_filter()
        snap = self.core.detector.snapshot(self.core.catalog)
        if self.only_installed.get_active():
            tools = [t for t in tools if snap.get(t.name) and snap[t.name].installed]
        favs = set(self.core.state.favourites())
        sel_name = self.selected.name if self.selected else None
        self.view.set_model(None)
        self.store.clear()
        sel_iter = None
        for t in tools:
            st = snap.get(t.name)
            mark = (f"<span foreground='{theme.GREEN}'>✔</span>" if st and st.installed
                    else f"<span foreground='{theme.MUTED}'>○</span>")
            it = self.store.append([mark, t.name, t.category, t.desc, "★" if t.name in favs else ""])
            if t.name == sel_name:
                sel_iter = it
        self.view.set_model(self.store)
        label = self.custom_title if self.custom_names is not None else ""
        self.count.set_text(f"{label + ' · ' if label else ''}{len(tools)} tool(s)")
        if sel_iter is not None:
            self.view.get_selection().select_iter(sel_iter)
        self.status.set_text("double-click or Enter = launch / install · Ctrl+F search · "
                             "installs always ask first")

    def select(self, name: str) -> None:
        t = self.core.catalog.get(name)
        if not t:
            return
        self.custom_names = None
        if not any(r[COL_NAME] == t.name for r in self.store):
            self.search.set_text("")
            for row in self.cats.get_children():
                if row.key == ALL:
                    self.cats.select_row(row)
            self.refresh()
        for row in self.store:
            if row[COL_NAME] == t.name:
                self.view.get_selection().select_iter(row.iter)
                self.view.scroll_to_cell(row.path, None, True, 0.3, 0)
                break

    # ------------------------------------------------------------ events
    def _on_key(self, _w, ev) -> bool:
        if ev.state & Gdk.ModifierType.CONTROL_MASK and ev.keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self.search.grab_focus()
            return True
        if ev.keyval == Gdk.KEY_Escape and not self.search.has_focus():
            self.hide()
            return True
        return False

    def _on_cat(self, _lb, row) -> None:
        if row is None:
            return
        self.filter = row.key
        self.custom_names = None
        self.refresh()

    def _on_search(self, *_):
        if self._search_timer:
            GLib.source_remove(self._search_timer)
        self._search_timer = GLib.timeout_add(140, self._do_search)

    def _do_search(self) -> bool:
        self._search_timer = 0
        self.refresh()
        return False

    def _activate_first(self) -> None:
        it = self.store.get_iter_first()
        if it:
            self.view.get_selection().select_iter(it)
            self.view.grab_focus()

    def _on_select(self, selection) -> None:
        model, it = selection.get_selected()
        tool = self.core.catalog.get(model[it][COL_NAME]) if it else None
        self._set_detail(tool)

    def _state_changed(self, kind: str) -> bool:
        if kind == "installed":
            self.core.detector.refresh()
            self.reload()
        else:
            self.refresh()
            if self.selected:
                self._set_detail(self.selected)
        return False

    def _primary_action(self) -> None:
        if not self.selected:
            return
        if self.core.detector.status(self.selected).installed:
            self._launch()
        else:
            self.app.request_install(self.selected, self)

    def _launch(self) -> None:
        if self.selected:
            self.app.request_launch(self.selected, args=self.args.get_text(), sudo=self.sudo.get_active(),
                                    parent=self)

    def _usage(self) -> None:
        tool = self.selected
        if not tool:
            return
        buf = self.usage_view.get_buffer()
        buf.set_text(f"reading usage for {tool.name} …")

        def done(text, err):
            if self.selected is tool:
                buf.set_text(text if not err else f"error: {err}")
        run_bg(lambda: usage_text(self.core, tool), done)

    # ------------------------------------------------------------ detail panel
    def _set_detail(self, tool: Tool | None) -> None:
        self.selected = tool
        for c in self.badges.get_children():
            self.badges.remove(c)
        self.usage_view.get_buffer().set_text("")
        widgets = (self.b_install, self.b_launch, self.b_usage, self.b_ask, self.b_update, self.b_remove,
                   self.args, self.sudo, self.fav_btn)
        if tool is None:
            self.d_name.set_text("Pick a tool")
            self.d_desc.set_text("Select a tool on the left to see what it does, how Brokkr would install it "
                                 "on Kali, and to launch it.")
            self.d_url.hide()
            self.d_plan.set_text("")
            for w in widgets:
                w.set_sensitive(False)
            return
        for w in widgets:
            w.set_sensitive(True)
        st = self.core.detector.status(tool)
        self.d_name.set_text(tool.name)
        self.fav_btn.set_label("★" if self.core.state.is_fav(tool.name) else "☆")

        def badge(text, *cls):
            self.badges.add(theme.label(text, "badge", *cls))
        badge(tool.category, "cat")
        badge(tool.source + (f" {tool.version}" if tool.version else ""), "src")
        badge(st.label, "ok" if st.installed else "")
        if tool.gui:
            badge("gui", "gui")
        self.badges.show_all()
        self.d_desc.set_text(tool.desc or "(no description)")
        if tool.url:
            self.d_url.set_uri(tool.url)
            self.d_url.set_label(tool.url if len(tool.url) < 60 else tool.url[:57] + "…")
            self.d_url.show()
        else:
            self.d_url.hide()
        self.b_install.set_visible(not st.installed)
        self.b_launch.set_visible(st.installed)
        self.args.set_visible(st.installed)
        self.sudo.set_visible(st.installed)
        managed = self.core.state.install_record(tool.name) is not None
        self.b_update.set_visible(st.installed and (managed or st.how == "apt"))
        self.b_remove.set_visible(st.installed and (managed or st.how == "apt"))
        if st.installed:
            where = st.detail or st.bin or ""
            self.d_plan.set_markup(f"<span foreground='{theme.GREEN}'>✔ {theme.esc(st.label)}</span>"
                                   + (f"\n<span foreground='{theme.MUTED}'>{theme.esc(where)}</span>" if where else ""))
            return
        self.d_plan.set_text("working out the best way to install on Kali …")
        self._plan_token += 1
        token = self._plan_token

        def done(plan, err):
            if token != self._plan_token or self.selected is not tool:
                return
            if err or plan is None:
                self.d_plan.set_text(f"could not plan: {err}")
                return
            if not plan.ok:
                self.d_plan.set_markup(f"<span foreground='{theme.GOLD}'>⚠ "
                                       f"{theme.esc(' '.join(plan.warnings))}</span>")
                self.b_install.set_sensitive(False)
                return
            first = plan.notes[0] if plan.notes else ""
            self.d_plan.set_markup(f"<b>install via <span foreground='{theme.MAGENTA}'>{plan.method}</span></b>\n"
                                   f"<span foreground='{theme.MUTED}'>{theme.esc(first)}</span>"
                                   + "".join(f"\n<span foreground='{theme.GOLD}'>⚠ {theme.esc(w)}</span>"
                                             for w in plan.warnings))
        run_bg(lambda: self.core.resolver.plan_install(tool, allow_network=False), done)
