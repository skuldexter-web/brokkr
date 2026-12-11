"""Refresh the catalog from the official BlackArch tool list, and update installed tools."""

from __future__ import annotations

import html
import re
import time
import urllib.request
from dataclasses import dataclass

from . import __version__, paths
from .catalog import Catalog, Tool
from .detector import Detector
from .jsonio import load_json, save_json
from .plan import InstallPlan
from .resolver import Resolver
from .state import State

# Same data the blackarch.org tools page is generated from (name|version|desc|group|url).
SOURCES = [
    ("blackarch-site (GitHub)", "https://raw.githubusercontent.com/BlackArch/blackarch-site/master/data/tools", "data"),
    ("blackarch.org", "https://blackarch.org/tools.html", "html"),
]


@dataclass
class RefreshResult:
    ok: bool
    source: str = ""
    total: int = 0
    new: int = 0
    message: str = ""


def _fetch(url: str, timeout: float) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": f"brokkr/{__version__} (+catalog refresh)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(8_000_000).decode("utf-8", "replace")


def _group_map() -> tuple[dict[str, str], set[str]]:
    data = load_json(paths.PKG_DATA / "categories.json", {})
    return data.get("groups", {}), set(data.get("skip", []))


def _category(groups: str, gmap: dict[str, str]) -> str:
    for g in groups.split():
        if g in gmap:
            return gmap[g]
    return "Misc"


def parse_tools_data(text: str) -> list[dict]:
    """Parse blackarch-site data/tools. Descriptions may themselves contain '|'."""
    gmap, skip = _group_map()
    out: list[dict] = []
    seen: set[str] = set()
    for line in text.splitlines():
        parts = line.split("|")
        if len(parts) < 5:
            continue
        name, version = parts[0].strip(), parts[1].strip()
        url, groups = parts[-1].strip(), parts[-2].strip()
        desc = "|".join(parts[2:-2]).strip()
        if not name or name in skip or name in seen or not re.match(r"^[A-Za-z0-9][\w.+-]*$", name):
            continue
        seen.add(name)
        out.append({"name": name, "version": version, "desc": desc, "url": url,
                    "category": _category(groups, gmap)})
    return out


_ROW = re.compile(
    r"<td[^>]*tbl-name[^>]*>(?P<name>.*?)</td>\s*"
    r"<td[^>]*tbl-version[^>]*>(?P<version>.*?)</td>\s*"
    r"<td[^>]*tbl-description[^>]*>(?P<desc>.*?)</td>\s*"
    r"<td[^>]*tbl-categorie[^>]*>(?P<groups>.*?)</td>\s*"
    r"<td[^>]*tbl-homepage[^>]*>(?P<home>.*?)</td>", re.S)


def parse_tools_html(text: str) -> list[dict]:
    """Fallback: scrape blackarch.org/tools.html."""
    gmap, skip = _group_map()
    strip = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
    out: list[dict] = []
    seen: set[str] = set()
    for m in _ROW.finditer(text):
        name = strip(m.group("name"))
        if not name or name in skip or name in seen:
            continue
        seen.add(name)
        href = re.search(r'href="([^"]+)"', m.group("home"))
        out.append({"name": name, "version": strip(m.group("version")), "desc": strip(m.group("desc")),
                    "url": html.unescape(href.group(1)) if href else "",
                    "category": _category(strip(m.group("groups")), gmap)})
    return out


def refresh_catalog(catalog: Catalog, timeout: float = 25.0) -> RefreshResult:
    before = {t.lower() for t in catalog.tools}
    errors: list[str] = []
    for label, url, kind in SOURCES:
        try:
            text = _fetch(url, timeout)
        except Exception as exc:  # network errors vary wildly; report and try the next source
            errors.append(f"{label}: {exc}")
            continue
        tools = parse_tools_data(text) if kind == "data" else parse_tools_html(text)
        if len(tools) < 500:  # sanity check: the real list has ~2800 entries
            errors.append(f"{label}: only {len(tools)} entries parsed - ignoring")
            continue
        save_json(paths.online_catalog_file(), {
            "source": label, "url": url, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "fetched_ts": int(time.time()), "count": len(tools), "tools": tools,
        })
        catalog.load()
        new = len({t.lower() for t in catalog.tools} - before)
        return RefreshResult(True, label, len(tools), new,
                             f"{len(tools)} tools from {label}; {new} new in your catalog")
    return RefreshResult(False, message="Catalog refresh failed - " + "; ".join(errors)
                         + ". The bundled catalog stays in use.")


def catalog_age_days(catalog: Catalog) -> float | None:
    ts = catalog.online_meta.get("fetched_ts")
    if not ts:
        return None
    return (time.time() - float(ts)) / 86400


def plan_updates(catalog: Catalog, state: State, detector: Detector, resolver: Resolver) -> list[InstallPlan]:
    """Update plans for everything Brokkr installed (git/pip/go) and catalog tools installed via apt."""
    plans: list[InstallPlan] = []
    records = state.installed_records()
    for name, rec in sorted(records.items()):
        tool = catalog.get(name) or Tool(name=name, category="Misc")
        p = resolver.plan_update(tool, rec)
        if p.ok:
            plans.append(p)
    for tool in catalog:
        if tool.name in records:
            continue
        st = detector.status(tool)
        if st.installed and st.how == "apt":
            p = resolver.plan_update(tool, None, apt_pkg=st.detail)
            if p.ok:
                plans.append(p)
    return plans
