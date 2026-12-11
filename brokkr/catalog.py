"""The arsenal index.

Layers, merged in this order (later layers enrich, never duplicate):
  1. data/blackarch_catalog.json - the bundled BlackArch index (git-sourced tools)
  2. data/kali_core.json         - Kali-packaged essentials BlackArch takes from Arch
  3. data/overrides.json         - per-tool corrections (apt names, bins, GUI flags)
  4. catalog_online.json         - optional refresh from the official BlackArch list

BlackArch is used purely as an INDEX: nothing here talks to pacman.
"""

from __future__ import annotations

import difflib
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from . import paths
from .jsonio import load_json

_TOKEN = re.compile(r"[a-z0-9]+(?:[._+-][a-z0-9]+)*")

# Query expansion: what people type -> words the catalog uses.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "wifi": ("wireless", "wlan", "wpa", "802.11", "aircrack", "wifi"),
    "wlan": ("wireless", "wifi"),
    "wpa": ("wpa", "wpa2", "handshake", "pmkid", "psk"),
    "handshake": ("handshake", "wpa", "pmkid"),
    "sdr": ("sdr", "radio", "rtl", "rtlsdr", "rtl-sdr", "spectrum"),
    "radio": ("radio", "sdr", "rf"),
    "rtl": ("rtl", "rtlsdr", "rtl-sdr", "sdr"),
    "bt": ("bluetooth", "ble"),
    "ble": ("ble", "bluetooth", "low energy"),
    "ad": ("active directory", "kerberos", "ldap", "smb", "domain"),
    "kerberos": ("kerberos", "kerberoast", "ticket"),
    "subdomain": ("subdomain", "subdomains", "dns"),
    "subdomains": ("subdomain", "subdomains", "dns"),
    "dirbust": ("directory", "dirbust", "brute", "content discovery"),
    "osint": ("osint", "reconnaissance", "intelligence", "recon"),
    "password": ("password", "passwords", "crack", "cracker", "hash", "brute"),
    "crack": ("crack", "cracker", "cracking", "password", "hash"),
    "hash": ("hash", "hashes", "crack"),
    "sqli": ("sql", "injection", "sqli"),
    "xss": ("xss", "cross-site", "cross site scripting"),
    "mitm": ("mitm", "man-in-the-middle", "arp", "spoof", "intercept"),
    "phishing": ("phishing", "social", "credential"),
    "iphone": ("iphone", "ios", "apple", "idevice"),
    "ios": ("ios", "iphone", "apple"),
    "android": ("android", "apk", "dex", "adb"),
    "c2": ("c2", "command and control", "implant", "backdoor", "rat"),
    "pivot": ("pivot", "tunnel", "socks", "proxy"),
    "wardriving": ("wardriving", "wardrive", "gps", "kismet", "survey"),
    "gps": ("gps", "gnss", "wardriving"),
    "adsb": ("adsb", "ads-b", "mode s", "aircraft", "1090"),
    "gsm": ("gsm", "lte", "cellular", "bts", "imsi"),
    "rfid": ("rfid", "nfc", "proxmark", "mifare"),
    "nfc": ("nfc", "rfid", "mifare"),
    "firmware": ("firmware", "iot", "embedded", "binwalk"),
    "re": ("reverse", "reversing", "disassembler", "decompiler"),
    "reverse": ("reverse", "reversing", "disassembler", "decompiler"),
    "fuzz": ("fuzz", "fuzzer", "fuzzing"),
    "scan": ("scan", "scanner", "scanning"),
    "port": ("port", "ports", "portscan", "scanner"),
    "web": ("web", "http", "webapp", "website"),
    "smb": ("smb", "samba", "cifs", "netbios"),
    "stego": ("stego", "steganography", "hidden"),
}


STOPWORDS = frozenset("""
a an the and or but if of to in on at by for from with without into onto via over under about as is are was
were be been being it its this that these those there here what which who whom how why when where can could
should would will shall may might must do does did done have has had i me my mine we our you your yours he she
they them their please pls want wanna need needs needed like looking look find show give get got help some any
all best good great nice cool tool tools program programs software app apps script scripts use used using
recommend recommended suggest something thing things way ways kali linux run running make doing also just
""".split())


@dataclass
class Tool:
    name: str
    category: str
    desc: str = ""
    url: str = ""
    itype: str = ""                 # git_python | git_generic | git_go | "" (apt / unknown)
    source: str = "blackarch"       # blackarch | kali | online
    version: str = ""
    apt: list[str] = field(default_factory=list)
    bins: list[str] | None = None   # None = guess from name; [] = do not PATH-detect
    gui: bool = False
    interactive: bool = False
    pip: str = ""
    go: str = ""
    tags: list[str] = field(default_factory=list)

    # search caches (filled by Catalog)
    _name_l: str = field(default="", repr=False, compare=False)
    _hay: str = field(default="", repr=False, compare=False)
    _words: frozenset = field(default=frozenset(), repr=False, compare=False)

    @property
    def candidate_bins(self) -> list[str]:
        if self.bins is not None:
            return list(self.bins)
        n = self.name
        out = [n]
        for alt in (n.lower(), n.replace("-", "_"), n.replace("_", "-")):
            if alt not in out:
                out.append(alt)
        return out

    @property
    def is_git(self) -> bool:
        return self.url.endswith(".git") or "github.com" in self.url or "gitlab.com" in self.url

    def to_dict(self) -> dict:
        return {
            "name": self.name, "category": self.category, "desc": self.desc, "url": self.url,
            "itype": self.itype, "source": self.source, "version": self.version,
            "apt": self.apt, "bins": self.bins, "gui": self.gui, "interactive": self.interactive,
            "pip": self.pip, "go": self.go, "tags": self.tags,
        }


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def _expand(token: str) -> tuple[str, ...]:
    return (token,) + tuple(s for s in SYNONYMS.get(token, ()) if s != token)


class Catalog:
    def __init__(self, data_dir: Path | None = None, online_file: Path | None = None) -> None:
        self._data_dir = data_dir or paths.PKG_DATA
        self._online_file = online_file
        self._lock = threading.RLock()
        self.tools: dict[str, Tool] = {}
        self.online_meta: dict = {}
        self.load()

    # ------------------------------------------------------------------ loading
    def load(self) -> None:
        with self._lock:
            tools: dict[str, Tool] = {}
            for entry in load_json(self._data_dir / "blackarch_catalog.json", []):
                try:
                    t = Tool(
                        name=str(entry["name"]).strip(),
                        category=str(entry.get("category") or "Misc"),
                        desc=str(entry.get("desc") or ""),
                        url=str(entry.get("url") or ""),
                        itype=str(entry.get("itype") or ""),
                        source="blackarch",
                    )
                except (KeyError, TypeError):
                    continue
                if t.name:
                    tools[t.name.lower()] = t

            core = load_json(self._data_dir / "kali_core.json", {}).get("tools", [])
            for entry in core:
                key = entry["name"].lower()
                existing = tools.get(key)
                if existing:
                    self._enrich(existing, entry)
                else:
                    tools[key] = Tool(
                        name=entry["name"], category=entry.get("category", "Misc"),
                        desc=entry.get("desc", ""), url=entry.get("url", ""), itype="",
                        source="kali", apt=list(entry.get("apt", [])),
                        bins=list(entry["bins"]) if "bins" in entry else None,
                        gui=bool(entry.get("gui")), interactive=bool(entry.get("interactive")),
                        tags=list(entry.get("tags", [])),
                    )

            overrides = load_json(self._data_dir / "overrides.json", {}).get("tools", {})
            for name, patch in overrides.items():
                t = tools.get(name.lower())
                if t:
                    self._enrich(t, patch, force=True)

            online_path = self._online_file or paths.online_catalog_file()
            online = load_json(online_path, {})
            self.online_meta = {k: v for k, v in online.items() if k != "tools"} if isinstance(online, dict) else {}
            for entry in (online.get("tools", []) if isinstance(online, dict) else []):
                name = str(entry.get("name", "")).strip()
                if not name:
                    continue
                t = tools.get(name.lower())
                if t:
                    if not t.version:
                        t.version = entry.get("version", "")
                    if not t.desc:
                        t.desc = entry.get("desc", "")
                    if not t.url:
                        t.url = entry.get("url", "")
                else:
                    url = entry.get("url", "")
                    tools[name.lower()] = Tool(
                        name=name, category=entry.get("category", "Misc"), desc=entry.get("desc", ""),
                        url=url, itype="", source="online", version=entry.get("version", ""),
                    )

            for t in tools.values():
                self._index(t)
            self.tools = tools

    @staticmethod
    def _enrich(t: Tool, patch: dict, force: bool = False) -> None:
        for key in ("apt", "tags"):
            if key in patch:
                merged = list(getattr(t, key))
                for v in patch[key]:
                    if v not in merged:
                        merged.append(v)
                setattr(t, key, merged)
        if "bins" in patch:
            t.bins = list(patch["bins"])
        for key in ("gui", "interactive"):
            if key in patch:
                setattr(t, key, bool(patch[key]))
        for key in ("pip", "go", "category"):
            if patch.get(key):
                setattr(t, key, patch[key])
        for key in ("url", "desc"):
            if patch.get(key) and (force or not getattr(t, key)):
                setattr(t, key, patch[key])

    @staticmethod
    def _index(t: Tool) -> None:
        t._name_l = t.name.lower()
        t._hay = " ".join([t._name_l, t.category.lower(), t.desc.lower(), " ".join(t.tags).lower()])
        t._words = frozenset(tokenize(t._hay))

    # ------------------------------------------------------------------ queries
    def __len__(self) -> int:
        return len(self.tools)

    def __iter__(self):
        return iter(sorted(self.tools.values(), key=lambda t: t._name_l))

    def get(self, name: str) -> Tool | None:
        if not name:
            return None
        return self.tools.get(name.strip().lower())

    def categories(self) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for t in self.tools.values():
            counts[t.category] = counts.get(t.category, 0) + 1
        return sorted(counts.items(), key=lambda kv: kv[0].lower())

    def in_category(self, category: str) -> list[Tool]:
        return sorted((t for t in self.tools.values() if t.category == category), key=lambda t: t._name_l)

    def search(self, query: str, category: str | None = None, limit: int | None = None,
               match_all: bool = True, names: Iterable[str] | None = None) -> list[Tool]:
        """Ranked keyword search.

        match_all=True: every query word must hit (arsenal search box).
        match_all=False: any word may hit (used to give the AI relevant context).
        """
        pool: Iterable[Tool] = self.tools.values()
        if names is not None:
            wanted = {n.lower() for n in names}
            pool = [t for t in pool if t._name_l in wanted]
        if category:
            pool = [t for t in pool if t.category == category]

        q = query.strip().lower()
        if not q:
            return sorted(pool, key=lambda t: t._name_l)[:limit] if limit else sorted(pool, key=lambda t: t._name_l)

        tokens = [tok for tok in tokenize(q) if tok]
        meaningful = [tok for tok in tokens if tok not in STOPWORDS]
        if meaningful:
            tokens = meaningful
        # naive singular: "subdomains" -> "subdomain" (still a substring of the plural)
        tokens = [tok[:-1] if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss") else tok
                  for tok in tokens]
        if not tokens:
            return []
        scored: list[tuple[float, Tool]] = []
        for t in pool:
            total = 0.0
            hits = 0
            if t._name_l == q:
                total += 200
            elif t._name_l.startswith(q):
                total += 60
            for tok in tokens:
                best = 0.0
                for i, variant in enumerate(_expand(tok)):
                    direct = i == 0
                    s = 0.0
                    if t._name_l == variant:
                        s = 120 if direct else 40
                    elif variant in t._name_l:
                        if direct:
                            s = 40 if t._name_l.startswith(variant) else 30
                        else:
                            s = 8
                    elif variant in t._words:
                        s = 14 if direct else 7
                    elif " " in variant and variant in t._hay:
                        s = 10 if direct else 6
                    elif len(variant) >= 4 and variant in t._hay:
                        s = 4 if direct else 2
                    best = max(best, s)
                if best > 0:
                    hits += 1
                    total += best
            if hits == 0 or (match_all and hits < len(tokens)):
                continue
            if t.source == "kali":
                total += 3  # packaged in Kali: tends to be the well-maintained pick
            scored.append((total, t))
        scored.sort(key=lambda st: (-st[0], st[1]._name_l))
        result = [t for _, t in scored]
        return result[:limit] if limit else result

    def suggest(self, name: str, n: int = 5) -> list[Tool]:
        """Did-you-mean: close spellings first, then ordinary search hits."""
        out: list[Tool] = []
        for match in difflib.get_close_matches(name.lower(), list(self.tools), n=n, cutoff=0.72):
            out.append(self.tools[match])
        for t in self.search(name, limit=n):
            if t not in out:
                out.append(t)
        return out[:n]

    def find_mentions(self, text: str, limit: int = 8, context: Iterable[str] | None = None) -> list[Tool]:
        """Catalog tools named in free text.

        Backticked names always count. Bare words only count when the tool was in
        `context` (the tools handed to the AI), so ordinary English words that happen
        to be tool names do not turn into action chips.
        """
        found: list[Tool] = []
        seen: set[str] = set()
        ctx = {c.lower() for c in context} if context else set()

        def add(name: str) -> None:
            t = self.get(name)
            if t and t._name_l not in seen:
                seen.add(t._name_l)
                found.append(t)

        for m in re.finditer(r"`([^`\n]{2,60})`", text):
            raw = m.group(1).strip()
            parts = raw.split()
            if self.get(raw):
                add(raw)
            elif parts:
                head = parts[0]
                if head in ("sudo", "proxychains4", "proxychains") and len(parts) > 1:
                    head = parts[1]
                add(head)
        if ctx:
            for m in re.finditer(r"(?<![\w/.-])([A-Za-z0-9][A-Za-z0-9_.+-]{2,})(?![\w/-])", text):
                word = m.group(1).rstrip(".")
                if word.lower() in ctx:
                    add(word)
        return found[:limit]

    def stats(self) -> dict:
        by_source: dict[str, int] = {}
        for t in self.tools.values():
            by_source[t.source] = by_source.get(t.source, 0) + 1
        return {"total": len(self.tools), "categories": len(self.categories()), "by_source": by_source,
                "online": self.online_meta}
