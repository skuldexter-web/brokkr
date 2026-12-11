from pathlib import Path

from brokkr.catalog import Catalog
from brokkr.sentinel import ARPHRD_IEEE80211_RADIOTAP, Sentinel

from .helpers import TempHome


class FakeSys:
    def __init__(self, root: Path):
        self.root = root
        (root / "bus/usb/devices").mkdir(parents=True)
        (root / "class/net").mkdir(parents=True)
        (root / "class/bluetooth").mkdir(parents=True)
        self.add_usb("1-1", "1d6b", "0002")  # root hub: not interesting

    def add_usb(self, name, vid, pid):
        d = self.root / "bus/usb/devices" / name
        d.mkdir()
        (d / "idVendor").write_text(vid + "\n")
        (d / "idProduct").write_text(pid + "\n")

    def add_iface(self, name, typ=1, wireless=True):
        d = self.root / "class/net" / name
        d.mkdir(exist_ok=True)
        if wireless:
            (d / "wireless").mkdir(exist_ok=True)
        (d / "type").write_text(f"{typ}\n")


class SentinelTests(TempHome):
    def setUp(self):
        super().setUp()
        self.sys = FakeSys(self.home / "sys")
        self.mode = "quiet"
        self.s = Sentinel(Catalog(), on_event=lambda e: None, mode=lambda: self.mode,
                          sys_root=str(self.sys.root))

    def test_quiet_start_no_hardware(self):
        self.assertEqual(self.s.poll(now=1000), [])

    def test_greeting_lists_existing_hardware(self):
        self.sys.add_usb("1-2", "0bda", "2838")
        events = self.s.poll(now=1000)
        self.assertEqual(events[0].kind, "greeting")
        self.assertIn("RTL2832U", events[0].message)
        self.assertIn("rtl_433", events[0].tools)

    def test_hotplug_sdr_and_monitor_mode(self):
        self.s.poll(now=1000)
        self.sys.add_usb("1-3", "1d50", "6089")
        self.sys.add_iface("wlan1")
        events = self.s.poll(now=1010)
        kinds = {e.kind: e for e in events}
        self.assertIn("usb", kinds)
        self.assertIn("HackRF", kinds["usb"].title)
        self.assertIn("wifi", kinds)
        self.sys.add_iface("wlan1", typ=ARPHRD_IEEE80211_RADIOTAP)
        events = self.s.poll(now=1020)
        self.assertEqual(events[0].kind, "monitor")
        self.assertIn("aircrack-ng", events[0].tools)
        self.assertIn("wlan1 (monitor mode)", self.s.hardware_summary())

    def test_cooldown_and_off_mode(self):
        self.s.poll(now=1000)
        self.sys.add_usb("1-4", "1546", "01a7")
        self.assertEqual(len(self.s.poll(now=1001)), 1)
        # unplug + replug within a minute: no spam
        import shutil
        shutil.rmtree(self.sys.root / "bus/usb/devices/1-4")
        self.s.poll(now=1002)
        self.sys.add_usb("1-4", "1546", "01a7")
        self.assertEqual(self.s.poll(now=1003), [])
        self.mode = "off"
        self.sys.add_usb("1-5", "0bda", "2838")
        self.assertEqual(self.s.poll(now=2000), [])

    def test_chatty_tips(self):
        self.mode = "chatty"
        self.s.poll(now=1000)
        self.s._next_tip = 0
        events = self.s.poll(now=5000)
        self.assertEqual(events[0].kind, "tip")
