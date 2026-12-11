"""The proactive part: notice hardware and interfaces, then suggest matching tools.

Reads /sys only (no lsusb/iw dependency). Never installs or runs anything - it just
produces Events that the companion turns into speech bubbles.
"""

from __future__ import annotations

import os
import random
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import paths
from .catalog import Catalog
from .jsonio import load_json

ARPHRD_IEEE80211_RADIOTAP = 803  # interface type of a monitor-mode WiFi interface

WIFI_TOOLS = ["aircrack-ng", "kismet", "hcxdumptool", "wifite", "airgeddon", "bettercap"]
MONITOR_TOOLS = ["aircrack-ng", "kismet", "hcxdumptool", "wifite"]
BT_TOOLS = ["bettercap", "btscanner", "bluelog", "spooftooph"]


@dataclass
class Event:
    kind: str                  # usb | wifi | monitor | bluetooth | tip | catalog | greeting
    key: str
    title: str
    message: str
    tools: list[str] = field(default_factory=list)
    mood: str = "alert"        # alert | happy | idle


@dataclass
class Snapshot:
    usb: set[str] = field(default_factory=set)           # "vid:pid"
    ifaces: dict[str, int] = field(default_factory=dict)  # name -> ARPHRD type (wireless only)
    bluetooth: set[str] = field(default_factory=set)


def load_devices() -> tuple[dict[str, dict], dict[str, str]]:
    base = load_json(paths.PKG_DATA / "devices.json", {})
    user = load_json(paths.user_devices_file(), {})
    devices: dict[str, dict] = {}
    for entry in base.get("usb", []) + (user.get("usb", []) if isinstance(user, dict) else []):
        if isinstance(entry, dict) and entry.get("id"):
            devices[entry["id"].lower()] = entry
    kinds = dict(base.get("kinds", {}))
    if isinstance(user, dict):
        kinds.update(user.get("kinds", {}))
    return devices, kinds


def read_usb(sys_root: str = "/sys") -> set[str]:
    found: set[str] = set()
    base = Path(sys_root, "bus/usb/devices")
    try:
        entries = list(base.iterdir())
    except OSError:
        return found
    for dev in entries:
        try:
            vid = (dev / "idVendor").read_text().strip().lower()
            pid = (dev / "idProduct").read_text().strip().lower()
        except OSError:
            continue
        found.add(f"{vid}:{pid}")
    return found


def read_wireless(sys_root: str = "/sys") -> dict[str, int]:
    out: dict[str, int] = {}
    base = Path(sys_root, "class/net")
    try:
        entries = list(base.iterdir())
    except OSError:
        return out
    for iface in entries:
        if not ((iface / "wireless").exists() or (iface / "phy80211").exists()):
            continue
        try:
            out[iface.name] = int((iface / "type").read_text().strip())
        except (OSError, ValueError):
            out[iface.name] = 1
    return out


def read_bluetooth(sys_root: str = "/sys") -> set[str]:
    try:
        return {p.name for p in Path(sys_root, "class/bluetooth").iterdir() if p.name.startswith("hci")
                and ":" not in p.name}
    except OSError:
        return set()


def take_snapshot(sys_root: str = "/sys") -> Snapshot:
    return Snapshot(read_usb(sys_root), read_wireless(sys_root), read_bluetooth(sys_root))


class Sentinel:
    """Polls /sys, diffs snapshots, emits Events through `on_event` (called on its own thread)."""

    def __init__(self, catalog: Catalog, on_event: Callable[[Event], None], interval: float = 4.0,
                 mode: Callable[[], str] = lambda: "quiet", tip_minutes: Callable[[], float] = lambda: 45,
                 sys_root: str = "/sys") -> None:
        self.catalog = catalog
        self.on_event = on_event
        self.interval = max(1.0, interval)
        self.mode = mode
        self.tip_minutes = tip_minutes
        self.sys_root = sys_root
        self.devices, self.kinds = load_devices()
        self._prev: Snapshot | None = None
        self._cooldown: dict[str, float] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._next_tip = time.time() + 60 * 8
        self.current = Snapshot()

    # ---------------------------------------------------------------- public
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="brokkr-sentinel", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def hardware_summary(self) -> list[str]:
        """Human-readable list of interesting hardware right now (handed to the AI as context)."""
        snap = self.current
        out = [self.devices[u]["name"] for u in sorted(snap.usb) if u in self.devices]
        for name, typ in sorted(snap.ifaces.items()):
            out.append(f"{name} ({'monitor mode' if typ == ARPHRD_IEEE80211_RADIOTAP else 'wifi'})")
        out += [f"{h} (bluetooth)" for h in sorted(snap.bluetooth)]
        return list(dict.fromkeys(out))

    # --------------------------------------------------------------- polling
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                for ev in self.poll():
                    self.on_event(ev)
            except Exception:  # never let the watcher die on a weird /sys entry
                pass
            self._stop.wait(self.interval)

    def poll(self, now: float | None = None) -> list[Event]:
        now = now or time.time()
        snap = take_snapshot(self.sys_root)
        self.current = snap
        mode = self.mode()
        events: list[Event] = []
        if self._prev is None:
            self._prev = snap
            if mode != "off":
                greet = self._greeting(snap)
                if greet:
                    events.append(greet)
            return events
        prev, self._prev = self._prev, snap
        if mode == "off":
            return events

        for usb in sorted(snap.usb - prev.usb):
            dev = self.devices.get(usb)
            if dev:
                events.append(self._device_event(dev, usb))
        for name, typ in sorted(snap.ifaces.items()):
            old = prev.ifaces.get(name)
            if typ == ARPHRD_IEEE80211_RADIOTAP and old != ARPHRD_IEEE80211_RADIOTAP:
                events.append(Event("monitor", f"mon:{name}", f"{name} is in monitor mode",
                                    f"{name} is listening in monitor mode. Capture time - in scope only.",
                                    self._known(MONITOR_TOOLS)))
            elif old is None:
                events.append(Event("wifi", f"wifi:{name}", f"New WiFi interface: {name}",
                                    f"{name} just showed up. Want the WiFi tools?", self._known(WIFI_TOOLS)))
        for hci in sorted(snap.bluetooth - prev.bluetooth):
            events.append(Event("bluetooth", f"bt:{hci}", f"Bluetooth adapter {hci}",
                                f"{hci} is up. Bluetooth recon tools ready.", self._known(BT_TOOLS)))

        if mode == "chatty" and now >= self._next_tip:
            self._next_tip = now + 60 * max(5.0, float(self.tip_minutes()))
            tip = self._tip()
            if tip:
                events.append(tip)

        fresh = []
        for ev in events:
            if now - self._cooldown.get(ev.key, 0) >= 60:
                self._cooldown[ev.key] = now
                fresh.append(ev)
        return fresh

    # --------------------------------------------------------------- helpers
    def _known(self, names: list[str]) -> list[str]:
        return [n for n in names if self.catalog.get(n)]

    def _device_event(self, dev: dict, usb: str) -> Event:
        blurb = self.kinds.get(dev.get("kind", ""), "")
        note = f" ({dev['note']})" if dev.get("note") else ""
        return Event("usb", f"usb:{usb}", f"{dev['name']} connected",
                     f"{dev['name']} plugged in{note}. {blurb}".strip(), self._known(dev.get("tools", [])))

    def _greeting(self, snap: Snapshot) -> Event | None:
        names = self.hardware_summary()
        if not names:
            return None
        tools: list[str] = []
        for usb in snap.usb:
            tools += self.devices.get(usb, {}).get("tools", [])
        if snap.ifaces:
            tools += WIFI_TOOLS
        tools = list(dict.fromkeys(self._known(tools)))[:6]
        return Event("greeting", "greeting", "Hardware on the anvil",
                     "I see " + ", ".join(names[:4]) + ".", tools, mood="happy")

    def _tip(self) -> Event | None:
        pool = [t for t in self.catalog.tools.values() if t.desc and len(t.desc) > 25]
        if not pool:
            return None
        t = random.choice(pool)
        return Event("tip", f"tip:{t.name}", "Tool from the hoard",
                     f"From the hoard: `{t.name}` - {t.desc[:120]}", [t.name], mood="idle")
