import io
import json
import os
import stat
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from brokkr import cli, osguard, paths
from brokkr.catalog import Tool
from brokkr.config import Config
from brokkr.disclaimer import needs_consent, record_consent
from brokkr.launcher import find_terminal, terminal_argv, write_launch_script
from brokkr.state import State

from .helpers import TempHome


class OSGuardTests(TempHome):
    def _rel(self, text):
        p = self.home / "os-release"
        p.write_text(text)
        return osguard.detect(p)

    def test_detection(self):
        self.assertTrue(self._rel('ID=kali\nID_LIKE=debian\nPRETTY_NAME="Kali GNU/Linux Rolling"\n').is_kali)
        self.assertTrue(self._rel("ID=debian\n").is_debian_family)
        self.assertTrue(self._rel("ID=parrot\nID_LIKE=debian\n").is_debian_family)
        self.assertFalse(self._rel("ID=fedora\nID_LIKE=\"rhel centos\"\n").is_debian_family)
        self.assertFalse(self._rel("ID=arch\n").is_debian_family)

    def test_enforce_refuses_non_debian(self):
        with mock.patch.object(osguard, "detect", return_value=osguard.OSInfo("arch", (), "Arch Linux")):
            with self.assertRaises(osguard.UnsupportedOS):
                osguard.enforce(quiet=True)
        with mock.patch.object(osguard.sys, "platform", "win32"):
            with self.assertRaises(osguard.UnsupportedOS):
                osguard.enforce(quiet=True)


class StateConfigTests(TempHome):
    def test_favourites_and_recents_persist(self):
        s = State()
        self.assertTrue(s.toggle_fav("nmap"))
        s.touch_recent("kismet")
        s.touch_recent("nmap")
        s.touch_recent("kismet")
        s2 = State()
        self.assertEqual(s2.favourites(), ["nmap"])
        self.assertEqual(s2.recents(), ["kismet", "nmap"])

    def test_corrupt_files_recover(self):
        paths.state_file().write_text("{nope")
        paths.config_file().write_text("[1,2")
        self.assertEqual(State().favourites(), [])
        self.assertEqual(Config().get("proactive"), "quiet")
        self.assertTrue(Path(str(paths.state_file()) + ".corrupt").exists())

    def test_consent(self):
        cfg = Config()
        self.assertTrue(needs_consent(cfg))
        record_consent(cfg, "test")
        self.assertFalse(needs_consent(Config()))


class LauncherTests(TempHome):
    def _stub(self, name):
        d = self.home / "pathbin"
        d.mkdir(exist_ok=True)
        p = d / name
        p.write_text("#!/bin/sh\n")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
        return d

    def test_terminal_detection_follows_alternative(self):
        d = self._stub("qterminal")
        (d / "x-terminal-emulator").symlink_to(d / "qterminal")
        with mock.patch.dict(os.environ, {"PATH": str(d), "TERMINAL": ""}):
            prefix, mode = find_terminal()
            self.assertTrue(prefix[0].endswith("qterminal"))
            self.assertEqual(mode, "string")
            argv = terminal_argv("/tmp/x y.sh")
            self.assertEqual(argv[-1], "bash '/tmp/x y.sh'")

    def test_xterm_argv_mode(self):
        d = self._stub("xterm")
        with mock.patch.dict(os.environ, {"PATH": str(d), "TERMINAL": ""}):
            self.assertEqual(terminal_argv("/tmp/s.sh")[-3:], ["-e", "bash", "/tmp/s.sh"])

    def test_launch_script(self):
        tool = Tool("nmap", "Scanning & Recon", desc="it's a scanner")
        script = write_launch_script(tool, "nmap -h", cwd=None)
        body = script.read_text()
        self.assertIn("nmap -h", body)
        self.assertIn("authorised use only", body)
        self.assertIn("exec zsh -i", body)
        rcdir = next(script.parent.glob("rc-*"))
        self.assertIn("print -s -- 'nmap -h'", (rcdir / ".zshrc").read_text())
        self.assertIn("history -s 'nmap -h'", (rcdir / ".bashrc").read_text())


class CLITests(TempHome):
    def _run(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_requires_consent_without_tty(self):
        with mock.patch.object(cli.sys.stdin, "isatty", return_value=False):
            rc, _, err = self._run("search", "nmap")
        self.assertEqual(rc, 3)
        self.assertIn("agreement", err)

    def test_search_info_fav(self):
        record_consent(Config(), "test")
        rc, out, _ = self._run("search", "nmap", "-n", "3")
        self.assertEqual(rc, 0)
        self.assertIn("nmap", out.splitlines()[0])
        rc, out, _ = self._run("fav", "add", "kismet")
        self.assertEqual(rc, 0)
        self.assertEqual(State().favourites(), ["kismet"])
        rc, _, err = self._run("info", "nmapp")
        self.assertEqual(rc, 1)
        self.assertIn("did you mean", err)

    def test_install_never_runs_without_confirmation(self):
        record_consent(Config(), "test")
        with mock.patch.object(cli.sys.stdin, "isatty", return_value=False), \
                mock.patch("brokkr.installer.Installer.execute") as execute:
            rc, out, err = self._run("install", "apt2")
        execute.assert_not_called()
        self.assertEqual(rc, 1)
