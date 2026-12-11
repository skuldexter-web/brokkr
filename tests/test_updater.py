from unittest import mock

from brokkr import updater
from brokkr.catalog import Catalog

from .helpers import FIXTURES, TempHome


def _html(rows):
    out = ['<table id="tbl-minimalist">']
    for name, ver, desc, group, url in rows:
        out.append(f"""<tr>
          <td class=tbl-name itemprop="name">{name}</td>
          <td class="tbl-version vcat" itemprop="version">{ver}</td>
          <td class="tbl-description dcat" itemprop="description">{desc}</td>
          <td class=tbl-categorie itemprop="genre"><a class=hcat href="x.html" title="{group}">{group}</a></td>
          <td class=tbl-homepage itemprop="mainEntityOfPage"><a href="{url}" target="_blank"><i></i></a></td>
        </tr>""")
    return "\n".join(out + ["</table>"])


class UpdaterTests(TempHome):
    def test_parse_data_file(self):
        rows = updater.parse_tools_data((FIXTURES / "blackarch_tools_sample.txt").read_text())
        by = {r["name"]: r for r in rows}
        self.assertIn("|", by["proxybroker2"]["desc"])           # description containing '|'
        self.assertEqual(by["proxybroker2"]["category"], "Proxy")
        self.assertEqual(by["airgeddon"]["category"], "WiFi Tools")
        self.assertNotIn("blackarch-officials", by)                # meta package skipped
        self.assertEqual(by["didier-stevens-suite"]["category"], "Misc")  # no group -> Misc

    def test_parse_html_fallback(self):
        html = _html([("airgeddon", "1", "Wireless &amp; more", " blackarch-wireless ", "https://x/air"),
                      ("blackarch-officials", "1", "meta", "", "https://blackarch.org")])
        rows = updater.parse_tools_html(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["desc"], "Wireless & more")
        self.assertEqual(rows[0]["url"], "https://x/air")
        self.assertEqual(rows[0]["category"], "WiFi Tools")

    def test_refresh_uses_first_good_source(self):
        good = "\n".join(f"tool{i}|1|desc {i}| blackarch-scanner |https://github.com/x/tool{i}" for i in range(600))
        c = Catalog()
        before = len(c)
        with mock.patch.object(updater, "_fetch", return_value=good):
            res = updater.refresh_catalog(c)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(res.total, 600)
        self.assertEqual(len(c), before + 600)
        self.assertIsNotNone(updater.catalog_age_days(c))

    def test_refresh_rejects_garbage_and_keeps_bundled(self):
        c = Catalog()
        before = len(c)
        with mock.patch.object(updater, "_fetch", side_effect=[ "<html>captive portal</html>", OSError("down")]):
            res = updater.refresh_catalog(c)
        self.assertFalse(res.ok)
        self.assertEqual(len(c), before)
        self.assertIn("bundled catalog stays in use", res.message)
