import io
from unittest import mock

from brokkr import resolver
from brokkr.catalog import Catalog, Tool
from brokkr.plan import BUILD, FINALIZE, RECORD, REMOVE
from brokkr.resolver import Resolver, git_url, pkgbuild_source

from .helpers import FakeApt, TempHome

PKGBUILD = """
pkgname=airgeddon
pkgdesc='Multi-use bash script for Linux systems to audit wireless networks.'
url='https://github.com/v1s1t0r1sh3r3/airgeddon'
source=("git+https://github.com/v1s1t0r1sh3r3/$pkgname.git")
"""


class ResolverTests(TempHome):
    def setUp(self):
        super().setUp()
        self.cat = Catalog()

    def test_apt_first_with_known_name(self):
        r = Resolver(FakeApt(names={"metasploit-framework"}))
        plan = r.plan_install(self.cat.get("metasploit"), allow_network=False)
        self.assertEqual(plan.method, "apt")
        self.assertTrue(plan.needs_root)
        self.assertIn("metasploit-framework", plan.steps[0].argv)
        self.assertEqual(plan.steps[-1].kind, RECORD)
        self.assertFalse(plan.warnings)

    def test_apt_name_match_warns(self):
        r = Resolver(FakeApt(names={"airgeddon"}))
        plan = r.plan_install(self.cat.get("apt2") if False else Tool("hoover", "WiFi Tools"), allow_network=False)
        self.assertEqual(plan.method, "none")
        plan = r.plan_install(Tool("airgeddon", "WiFi Tools", url="https://github.com/x/airgeddon.git"),
                              allow_network=False)
        self.assertEqual(plan.method, "apt")
        self.assertTrue(any("name only" in w for w in plan.warnings))

    def test_git_fallback_with_prereqs(self):
        r = Resolver(FakeApt(names={"something-else"}))
        tool = self.cat.get("apt2")
        with mock.patch.object(resolver, "which", return_value=None), \
                mock.patch.object(resolver, "has_venv_support", return_value=False):
            plan = r.plan_install(tool, allow_network=False)
        self.assertEqual(plan.method, "git")
        self.assertIn("git", plan.steps[0].argv)
        self.assertIn("python3-venv", plan.steps[0].argv)
        kinds = [s.kind for s in plan.steps]
        self.assertEqual(kinds[-2:], [BUILD, FINALIZE])
        clone = [s for s in plan.steps if s.argv[:2] == ["git", "clone"]][0]
        self.assertTrue(clone.argv[-1].startswith(str(self.home)))   # stays inside the user's data dir

    def test_existing_clone_is_replaced_safely(self):
        r = Resolver(FakeApt())
        tool = self.cat.get("apt2")
        target = resolver.paths.tools_dir() / "apt2"
        target.mkdir(parents=True)
        plan = r.plan_install(tool, allow_network=False)
        self.assertTrue(any(s.kind == REMOVE for s in plan.steps))
        self.assertTrue(plan.warnings)

    def test_go_tool(self):
        r = Resolver(FakeApt())
        plan = r.plan_install(self.cat.get("dnsgrep"), allow_network=False)
        self.assertEqual(plan.method, "go")

    def test_no_source(self):
        r = Resolver(FakeApt())
        plan = r.plan_install(Tool("mystery", "Misc", url="http://example.org/tool.tar.gz"), allow_network=False)
        self.assertFalse(plan.ok)
        self.assertIn("install it by hand", plan.warnings[-1])

    def test_git_url_normalisation(self):
        self.assertEqual(git_url("https://github.com/a/b"), "https://github.com/a/b.git")
        self.assertEqual(git_url("https://github.com/a/b.git"), "https://github.com/a/b.git")
        self.assertEqual(git_url("https://gitlab.com/a/b/-/tree/main"), "https://gitlab.com/a/b.git")
        self.assertIsNone(git_url("http://github.com/a/b"))
        self.assertIsNone(git_url("https://example.org/x"))

    def test_pkgbuild_lookup(self):
        fake = mock.MagicMock()
        fake.__enter__.return_value = io.BytesIO(PKGBUILD.encode())
        with mock.patch.object(resolver.urllib.request, "urlopen", return_value=fake):
            src = pkgbuild_source("airgeddon")
        self.assertEqual(src["git"], "https://github.com/v1s1t0r1sh3r3/airgeddon.git")
        self.assertIn("wireless", src["desc"])
        self.assertEqual(pkgbuild_source("../../etc/passwd"), {})  # names are validated

    def test_update_and_remove_plans(self):
        r = Resolver(FakeApt())
        tool = self.cat.get("apt2")
        repo = resolver.paths.tools_dir() / "apt2"
        (repo / ".git").mkdir(parents=True)
        rec = {"method": "git", "path": str(repo), "wrapper": str(resolver.paths.bin_dir() / "apt2")}
        up = r.plan_update(tool, rec)
        self.assertEqual(up.steps[0].argv[:3], ["git", "-C", str(repo)])
        rm = r.plan_remove(tool, rec)
        self.assertEqual(rm.steps[0].kind, REMOVE)
        apt_rm = r.plan_remove(self.cat.get("nmap"), None, apt_pkg="nmap")
        self.assertIn("remove", apt_rm.steps[0].argv)
        self.assertTrue(apt_rm.steps[0].root)
        nothing = r.plan_update(tool, None)
        self.assertFalse(nothing.ok)
