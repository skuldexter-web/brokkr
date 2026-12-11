import json

from brokkr import paths
from brokkr.catalog import Catalog

from .helpers import TempHome


class CatalogTests(TempHome):
    def test_bundled_layers_load(self):
        c = Catalog()
        stats = c.stats()
        self.assertGreater(stats["by_source"]["blackarch"], 1700)
        self.assertGreater(stats["by_source"]["kali"], 50)
        self.assertEqual(len({t.lower() for t in c.tools}), len(c.tools))
        self.assertGreaterEqual(stats["categories"], 40)

    def test_kali_core_and_overrides(self):
        c = Catalog()
        nmap = c.get("NMAP")
        self.assertEqual(nmap.source, "kali")
        self.assertIn("nmap", nmap.apt)
        burp = c.get("burpsuite")
        self.assertEqual(burp.source, "blackarch")
        self.assertTrue(burp.gui)
        self.assertIn("portswigger", burp.url)          # override replaced the misleading plugin URL
        self.assertEqual(c.get("jshell").candidate_bins, [])  # collides with Java's jshell

    def test_search_ranking(self):
        c = Catalog()
        self.assertEqual(c.search("nmap")[0].name, "nmap")
        top = [t.name for t in c.search("subdomains", limit=6)]
        self.assertTrue({"amass", "subfinder"} & set(top), top)
        sdr = [t.name for t in c.search("adsb aircraft", limit=3)]
        self.assertIn("dump1090", sdr)

    def test_search_and_vs_or(self):
        c = Catalog()
        and_hits = c.search("wifi handshake")
        or_hits = c.search("wifi handshake", match_all=False)
        self.assertLessEqual(len(and_hits), len(or_hits))

    def test_stopwords_do_not_pollute(self):
        c = Catalog()
        hits = [t.name for t in c.search("which tool for adsb with my rtl-sdr", match_all=False, limit=4)]
        self.assertIn("dump1090", hits)
        self.assertNotIn("gittools", hits)

    def test_category_filter_and_names(self):
        c = Catalog()
        radio = c.search("", category="RTL-SDR Radio")
        self.assertTrue(radio and all(t.category == "RTL-SDR Radio" for t in radio))
        subset = c.search("", names=["nmap", "kismet", "does-not-exist"])
        self.assertEqual([t.name for t in subset], ["kismet", "nmap"])

    def test_find_mentions(self):
        c = Catalog()
        text = "Run `sudo airodump-ng wlan0mon`, then `hashcat -m 22000` - or try kismet. The scan is quick."
        names = [t.name for t in c.find_mentions(text, context=["kismet"])]
        self.assertIn("hashcat", names)
        self.assertIn("kismet", names)
        names_no_ctx = [t.name for t in c.find_mentions(text)]
        self.assertNotIn("kismet", names_no_ctx)  # bare words need context

    def test_online_overlay_merges(self):
        paths.online_catalog_file().write_text(json.dumps({
            "source": "test", "fetched_ts": 1,
            "tools": [{"name": "brandnewtool", "category": "Misc", "desc": "fresh", "url": "", "version": "1"},
                      {"name": "nmap", "category": "Scanning & Recon", "desc": "x", "version": "7.95"}]}))
        c = Catalog()
        self.assertEqual(c.get("brandnewtool").source, "online")
        self.assertEqual(c.get("nmap").version, "7.95")
        self.assertEqual(c.get("nmap").source, "kali")  # never duplicated or replaced

    def test_device_suggestions_exist_in_catalog(self):
        c = Catalog()
        devices = json.loads((paths.PKG_DATA / "devices.json").read_text())
        missing = [(d["name"], t) for d in devices["usb"] for t in d["tools"] if not c.get(t)]
        self.assertEqual(missing, [])
