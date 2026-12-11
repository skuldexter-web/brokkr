"""End-to-end install/remove against local fixture repos (file:// clones, no network, no third-party code)."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from brokkr import paths
from brokkr.builder import detect_build, find_entry, write_wrapper
from brokkr.catalog import Tool
from brokkr.detector import Detector
from brokkr.installer import Installer
from brokkr.plan import REMOVE, InstallPlan, Step
from brokkr.resolver import Resolver
from brokkr.state import State

from .helpers import FakeApt, TempHome


def make_repo(root: Path, files: dict[str, str], executable=()) -> str:
    root.mkdir(parents=True)
    for name, body in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
    for name in executable:
        (root / name).chmod(0o755)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    for cmd in (["git", "init", "-q"], ["git", "add", "."], ["git", "commit", "-q", "-m", "init"]):
        subprocess.run(cmd, cwd=root, check=True, env=env, stdout=subprocess.DEVNULL)
    return f"file://{root}"


@unittest.skipUnless(shutil.which("git"), "git not installed")
class InstallFlowTests(TempHome):
    def setUp(self):
        super().setUp()
        self.src = Path(tempfile.mkdtemp(prefix="brokkr-src-"))
        self.apt = FakeApt()
        self.state = State()
        self.detector = Detector(self.state, self.apt)
        self.inst = Installer(self.state, self.detector, self.apt)
        self.log: list[str] = []
        self.asked: list[str] = []

    def tearDown(self):
        shutil.rmtree(self.src, ignore_errors=True)
        super().tearDown()

    def _confirm(self, answer=True):
        def confirm(title, steps, notes):
            self.asked.append(title)
            return answer
        return confirm

    def _git_plan(self, tool: Tool, url: str) -> InstallPlan:
        return Resolver(self.apt)._git_plan(InstallPlan(tool=tool), url)

    def test_python_script_tool(self):
        url = make_repo(self.src / "hello", {"hello.py": "import sys\nprint('forged', *sys.argv[1:])\n",
                                              "README.md": "# hello"})
        tool = Tool("hello", "Misc", desc="fixture", url=url, itype="git_python")
        res = self.inst.execute(self._git_plan(tool, url), self.log.append, self._confirm(), interactive_tty=False)
        self.assertTrue(res.ok, "\n".join(self.log))
        wrapper = paths.bin_dir() / "hello"
        self.assertTrue(wrapper.exists())
        out = subprocess.run([str(wrapper), "anvil"], capture_output=True, text=True).stdout
        self.assertEqual(out.strip(), "forged anvil")
        st = self.detector.status(tool)
        self.assertTrue(st.installed)
        self.assertEqual(st.how, "brokkr")
        self.assertEqual(self.asked, [])  # no build step -> no second question

        rm = Resolver(self.apt).plan_remove(tool, self.state.install_record("hello"))
        res = self.inst.execute(rm, self.log.append, self._confirm(), interactive_tty=False)
        self.assertTrue(res.ok)
        self.assertFalse(wrapper.exists())
        self.assertFalse((paths.tools_dir() / "hello").exists())
        self.assertIsNone(self.state.install_record("hello"))

        audit = (paths.logs_dir() / "install-hello.log").read_text()
        self.assertIn("install hello via git", audit)
        self.assertIn("plan: git clone", audit)
        self.assertEqual(audit.count("=== ok"), 2)     # install + remove, both recorded

    def test_build_needs_second_confirmation(self):
        url = make_repo(self.src / "needsdeps", {"needsdeps.py": "print('ok')\n", "requirements.txt": "\n"})
        tool = Tool("needsdeps", "Misc", url=url, itype="git_python")
        res = self.inst.execute(self._git_plan(tool, url), self.log.append, self._confirm(False),
                                interactive_tty=False)
        self.assertEqual(self.asked, ["Build needsdeps?"])
        self.assertTrue(res.ok)
        self.assertTrue(res.partial)  # declined build -> partial, clone kept
        self.assertTrue((paths.tools_dir() / "needsdeps" / "needsdeps.py").exists())

    @unittest.skipUnless(shutil.which("go"), "go not installed")
    def test_go_tool_builds_into_tool_folder(self):
        url = make_repo(self.src / "gotool", {
            "go.mod": "module example.com/gotool\n\ngo 1.18\n",
            "main.go": 'package main\nimport "fmt"\nfunc main() { fmt.Println("go-forged") }\n'})
        tool = Tool("gotool", "Misc", url=url, itype="git_go")
        os.environ.setdefault("GOFLAGS", "-mod=mod")
        res = self.inst.execute(self._git_plan(tool, url), self.log.append, self._confirm(), interactive_tty=False)
        self.assertTrue(res.ok, "\n".join(self.log))
        self.assertEqual(self.asked, ["Build gotool?"])
        out = subprocess.run([str(paths.bin_dir() / "gotool")], capture_output=True, text=True).stdout
        self.assertEqual(out.strip(), "go-forged")

    def test_dead_repo_fails_cleanly(self):
        tool = Tool("ghost", "Misc", url="file:///nonexistent/ghost.git")
        res = self.inst.execute(self._git_plan(tool, tool.url), self.log.append, self._confirm(),
                                interactive_tty=False)
        self.assertFalse(res.ok)
        self.assertIn("exited with code", res.message)
        self.assertIsNone(self.state.install_record("ghost"))

    def test_remove_refuses_outside_paths(self):
        outside = self.src / "precious"
        outside.mkdir()
        plan = InstallPlan(tool=Tool("x", "Misc"), method="git",
                           steps=[Step([str(outside)], "evil", kind=REMOVE)])
        self.inst.execute(plan, self.log.append, self._confirm(), interactive_tty=False)
        self.assertTrue(outside.exists())
        self.assertTrue(any("refusing" in line for line in self.log))

    def test_one_install_at_a_time(self):
        from brokkr import installer as mod
        self.assertTrue(mod._busy.acquire(blocking=False))
        try:
            plan = InstallPlan(tool=Tool("x", "Misc"), method="git", steps=[Step(["true"], "noop")])
            res = self.inst.execute(plan, self.log.append, self._confirm(), interactive_tty=False)
            self.assertFalse(res.ok)
            self.assertIn("one tool at a time", res.message)
        finally:
            mod._busy.release()


class BuilderTests(TempHome):
    def _repo(self, files):
        root = self.home / "repo"
        root.mkdir()
        for name, body in files.items():
            (root / name).write_text(body)
        return root

    def test_detects_python_requirements(self):
        repo = self._repo({"tool.py": "", "requirements.txt": "requests\n"})
        steps, _ = detect_build(repo, Tool("tool", "Misc", itype="git_python"))
        self.assertEqual(steps[0].argv[:3], ["python3", "-m", "venv"])
        self.assertIn("-r", steps[1].argv)
        self.assertFalse(any(s.root for s in steps if "pip" in s.argv[0]))

    def test_never_runs_install_sh(self):
        repo = self._repo({"install.sh": "sudo rm -rf /", "tool.sh": "echo hi"})
        steps, notes = detect_build(repo, Tool("tool", "Misc", itype="git_generic"))
        self.assertFalse(any("install.sh" in " ".join(s.argv) for s in steps))
        self.assertTrue(any("install.sh" in n for n in notes))

    def test_makefile(self):
        repo = self._repo({"Makefile": "all:\n\ttrue\n", "main.c": ""})
        steps, _ = detect_build(repo, Tool("tool", "Misc", itype="git_generic"))
        self.assertTrue(any(s.argv[0] == "make" for s in steps))

    def test_find_entry_prefers_name_match(self):
        repo = self._repo({"main.py": "", "AutoNSE.sh": "", "helper.py": ""})
        self.assertEqual(find_entry(repo, Tool("autonse", "Misc")).name, "AutoNSE.sh")
        repo2 = self.home / "r2"
        repo2.mkdir()
        (repo2 / "only.py").write_text("")
        self.assertEqual(find_entry(repo2, Tool("different", "Misc")).name, "only.py")

    def test_wrapper_never_clobbers_foreign_file(self):
        repo = self._repo({"nmap.py": "print(1)"})
        foreign = paths.bin_dir() / "nmap"
        foreign.write_text("#!/bin/sh\necho mine\n")
        w = write_wrapper(Tool("nmap", "Misc"), repo / "nmap.py", repo)
        self.assertEqual(foreign.read_text(), "#!/bin/sh\necho mine\n")
        self.assertEqual(w.name, "nmap-brokkr")
