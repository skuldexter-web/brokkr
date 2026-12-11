"""Shared test plumbing: every test runs against a throw-away BROKKR_HOME."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TempHome(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="brokkr-test-"))
        self._env = {k: os.environ.get(k) for k in ("BROKKR_HOME", "BROKKR_QUIET_OS")}
        os.environ["BROKKR_HOME"] = str(self.home)
        os.environ["BROKKR_QUIET_OS"] = "1"

    def tearDown(self) -> None:
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.home, ignore_errors=True)


class FakeApt:
    """Stand-in for system.AptIndex with a fixed package universe."""

    def __init__(self, names=(), installed=None, show=None):
        self._names = set(names)
        self._installed = dict(installed or {})
        self._show = dict(show or {})

    def available(self):
        return True

    def lists_empty(self):
        return not self._names

    def names(self):
        return self._names

    def has(self, pkg):
        return pkg in self._names

    def show(self, pkg):
        return self._show.get(pkg, {"Package": pkg, "Version": "1.0", "Description": f"{pkg} package"})

    def installed(self, refresh=False):
        return self._installed

    def invalidate(self):
        pass
