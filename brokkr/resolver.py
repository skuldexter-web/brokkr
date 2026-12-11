"""Pick the best way to get a BlackArch-indexed tool onto Kali.

BlackArch is Arch-based, so its packages cannot be installed on Kali. The catalog is
only an index; per tool we try, in order:

  1. apt   - Kali/Debian package (known name from the catalog, or exact name match)
  2. pip   - PyPI package into a private venv (when the catalog names one)
  3. go    - Go module, built into the tool's own folder
  4. git   - clone upstream, then detect the build system (asks again before building)
"""

from __future__ import annotations

import re
import shutil
import urllib.request
from pathlib import Path

from . import paths
from .catalog import Tool
from .plan import BUILD, CMD, FINALIZE, RECORD, REMOVE, InstallPlan, Step
from .system import AptIndex, has_venv_support, which

APT_INSTALL = ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y",
               "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold"]
PKGBUILD_URL = "https://raw.githubusercontent.com/BlackArch/blackarch/master/packages/{name}/PKGBUILD"
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,80}$")


def safe_dirname(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._+-]", "_", name).lstrip(".")
    return cleaned or "tool"


def git_url(url: str) -> str | None:
    """Return a clonable https URL, or None."""
    url = (url or "").strip()
    if not url.startswith("https://"):
        return None
    if url.endswith(".git"):
        return url
    m = re.match(r"^https://(github\.com|gitlab\.com|codeberg\.org|bitbucket\.org)/([^/\s]+)/([^/\s#?]+)", url)
    if m:
        repo = m.group(3)
        return f"https://{m.group(1)}/{m.group(2)}/{repo}" + ("" if repo.endswith(".git") else ".git")
    return None


def pkgbuild_source(name: str, timeout: float = 8.0) -> dict:
    """Look a tool up in BlackArch's PKGBUILD (network). Returns {'url','git','desc'} or {}."""
    if not _SAFE_NAME.match(name):
        return {}
    req = urllib.request.Request(PKGBUILD_URL.format(name=name), headers={"User-Agent": "brokkr"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read(200_000).decode("utf-8", "replace")
    except Exception:
        return {}
    out: dict[str, str] = {}
    m = re.search(r"^url=['\"]?([^'\"\n]+)", text, re.M)
    if m:
        out["url"] = m.group(1).strip()
    m = re.search(r"^pkgdesc=['\"](.+?)['\"]\s*$", text, re.M)
    if m:
        out["desc"] = m.group(1)
    m = re.search(r"git\+(https://[^'\"#\s)]+)", text)
    if m:
        src = m.group(1).replace("$pkgname", name).replace("${pkgname}", name)
        out["git"] = src if src.endswith(".git") else src + ".git"
    return out


class Resolver:
    def __init__(self, apt: AptIndex) -> None:
        self.apt = apt

    # ------------------------------------------------------------------ install
    def plan_install(self, tool: Tool, allow_network: bool = True) -> InstallPlan:
        plan = InstallPlan(tool=tool, action="install")

        if self.apt.available() and self.apt.lists_empty():
            plan.warnings.append("apt package lists are empty - run `sudo apt update` first for apt installs.")

        pkg, by_name = self._apt_candidate(tool)
        if pkg:
            return self._apt_plan(plan, pkg, by_name)

        if tool.pip:
            return self._pip_plan(plan)

        url = git_url(tool.url)
        if not url and allow_network:
            src = pkgbuild_source(tool.name)
            if src.get("git"):
                url = src["git"]
                plan.notes.append(f"Source found via BlackArch PKGBUILD: {url}")
                if not tool.desc and src.get("desc"):
                    tool.desc = src["desc"]
            elif src.get("url") and not tool.url:
                tool.url = src["url"]
        if url:
            return self._git_plan(plan, url)

        plan.method = "none"
        home = tool.url or f"https://blackarch.org/tools.html#:~:text={tool.name}"
        plan.warnings.append(
            "Not packaged for Kali and no upstream git source is known. "
            f"Check the project page and install it by hand: {home}")
        return plan

    def _apt_candidate(self, tool: Tool) -> tuple[str | None, bool]:
        names = self.apt.names()
        if not names:
            return None, False
        for pkg in tool.apt:
            if pkg in names:
                return pkg, False
        guess = tool.name.lower()
        if guess in names:
            return guess, True
        return None, False

    def _apt_plan(self, plan: InstallPlan, pkg: str, by_name: bool) -> InstallPlan:
        info = self.apt.show(pkg)
        plan.method = "apt"
        plan.apt_info = info
        desc = info.get("Description", "")
        ver = info.get("Version", "")
        plan.notes.append(f"Kali package `{pkg}` {ver}".rstrip() + (f" - {desc}" if desc else ""))
        if by_name:
            plan.warnings.append(
                "Matched by package name only: compare the apt description with the tool's before confirming.")
        plan.steps.append(Step(APT_INSTALL + [pkg], f"Install {pkg} from the Kali repositories", root=True))
        plan.steps.append(Step([], "Record the install", kind=RECORD,
                               data={"method": "apt", "packages": [pkg]}))
        return plan

    def _prereqs(self, plan: InstallPlan, need_git: bool, need_venv: bool, need_go: bool = False) -> None:
        apt_pkgs = []
        if need_git and not which("git"):
            apt_pkgs.append("git")
        if need_venv and not has_venv_support():
            apt_pkgs.append("python3-venv")
        if need_go and not which("go"):
            apt_pkgs.append("golang-go")
        if apt_pkgs:
            plan.steps.append(Step(APT_INSTALL + apt_pkgs, "Install prerequisites: " + ", ".join(apt_pkgs), root=True))

    def _pip_plan(self, plan: InstallPlan) -> InstallPlan:
        tool = plan.tool
        target = paths.tools_dir() / safe_dirname(tool.name)
        plan.method = "pip"
        plan.target_dir = str(target)
        plan.notes.append(f"PyPI package `{tool.pip}` in a private venv: {target}/.venv")
        self._prereqs(plan, need_git=False, need_venv=True)
        plan.steps += [
            Step(["python3", "-m", "venv", str(target / ".venv")], "Create a private virtualenv"),
            Step([str(target / ".venv/bin/pip"), "install", tool.pip], f"pip install {tool.pip}"),
            Step([], "Create launcher", kind=FINALIZE, data={"method": "pip", "path": str(target)}),
        ]
        return plan

    def _git_plan(self, plan: InstallPlan, url: str) -> InstallPlan:
        tool = plan.tool
        target = paths.tools_dir() / safe_dirname(tool.name)
        plan.method = "go" if tool.itype == "git_go" else "git"
        plan.target_dir = str(target)
        plan.notes.append(f"Upstream source: {url}")
        plan.notes.append(f"Cloned into {target} - nothing is written outside your home directory.")
        if tool.itype == "git_python":
            plan.notes.append("Python dependencies go into a private venv inside the tool folder (no system pip).")
        if target.exists():
            plan.warnings.append(f"{target} already exists - it will be replaced by a fresh clone.")
        self._prereqs(plan, need_git=True, need_venv=tool.itype == "git_python",
                      need_go=tool.itype == "git_go")
        if target.exists():
            plan.steps.append(Step([str(target)], "Remove the old copy", kind=REMOVE))
        plan.steps += [
            Step(["git", "clone", "--depth", "1", url, str(target)], f"Clone {tool.name}"),
            Step([], "Detect build system", kind=BUILD, data={"path": str(target)}),
            Step([], "Create launcher", kind=FINALIZE, data={"method": plan.method, "path": str(target), "url": url}),
        ]
        return plan

    # ------------------------------------------------------------------- update
    def plan_update(self, tool: Tool, record: dict | None, apt_pkg: str | None = None) -> InstallPlan:
        plan = InstallPlan(tool=tool, action="update")
        method = (record or {}).get("method") or ("apt" if apt_pkg else "")
        if method == "apt":
            pkgs = (record or {}).get("packages") or [apt_pkg]
            plan.method = "apt"
            plan.steps.append(Step(APT_INSTALL + ["--only-upgrade"] + pkgs, "Upgrade from Kali repositories",
                                   root=True))
            return plan
        if method in ("git", "go") and record:
            path = record.get("path", "")
            if not path or not Path(path, ".git").exists():
                plan.warnings.append(f"{path} is not a git checkout any more - reinstall instead.")
                return plan
            plan.method = method
            plan.target_dir = path
            plan.steps += [
                Step(["git", "-C", path, "pull", "--ff-only"], "Pull the latest upstream changes"),
                Step([], "Re-check build system", kind=BUILD, data={"path": path, "update": True}),
                Step([], "Refresh launcher", kind=FINALIZE, data={"method": method, "path": path,
                                                                  "url": record.get("url", "")}),
            ]
            return plan
        if method == "pip" and record:
            path = record.get("path", "")
            plan.method = "pip"
            plan.target_dir = path
            plan.steps.append(Step([str(Path(path, ".venv/bin/pip")), "install", "--upgrade", tool.pip or tool.name],
                                   "pip upgrade inside the tool's venv"))
            return plan
        plan.warnings.append("Not installed by Brokkr or apt - nothing to update here.")
        return plan

    # ------------------------------------------------------------------- remove
    def plan_remove(self, tool: Tool, record: dict | None, apt_pkg: str | None = None) -> InstallPlan:
        plan = InstallPlan(tool=tool, action="remove")
        method = (record or {}).get("method") or ("apt" if apt_pkg else "")
        if method == "apt":
            pkgs = (record or {}).get("packages") or [apt_pkg]
            plan.method = "apt"
            plan.steps.append(Step(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "remove", "-y"] + pkgs,
                                   "Remove the apt package", root=True))
        elif record and record.get("path"):
            plan.method = method or "git"
            targets = [record["path"]]
            if record.get("wrapper"):
                targets.append(record["wrapper"])
            plan.steps.append(Step(targets, "Delete the tool folder and its launcher", kind=REMOVE))
        else:
            plan.warnings.append("Not installed by Brokkr or apt - remove it the way you installed it.")
            return plan
        plan.steps.append(Step([], "Forget the install", kind=RECORD, data={"forget": True}))
        return plan


def toolchain_hint(binary: str) -> str | None:
    return {"go": "golang-go", "cargo": "cargo", "make": "make", "bundle": "ruby-bundler",
            "npm": "npm", "gcc": "build-essential"}.get(binary) if not shutil.which(binary) else None
