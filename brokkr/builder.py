"""After a git clone: work out how to build the tool and how to launch it.

Nothing here runs a command. detect_build() only *proposes* steps; the installer shows
them to the user and asks again. Upstream install.sh / setup.sh scripts are never run
automatically - they often sudo-install system-wide.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
from pathlib import Path

from . import paths
from .catalog import Tool
from .plan import Step
from .resolver import APT_INSTALL

WRAPPER_MARK = "brokkr-managed"
_VENV_BASE = re.compile(r"^(python[0-9.]*|pip[0-9.]*|activate.*|Activate\.ps1|easy_install.*|wheel|"
                        r"normalizer|chardetect|f2py.*|pyserial-.*|distro|markdown-it|pygmentize|"
                        r"httpx|flask|dotenv|tqdm|jsonschema|pybabel|watchmedo|uvicorn)$")
_SCRIPT_EXT = (".py", ".sh", ".pl", ".rb", ".js", "")
_SKIP_PY = {"setup.py", "conftest.py", "__init__.py", "noxfile.py", "fabfile.py", "manage.py"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _has_py_project(repo: Path) -> bool:
    if (repo / "setup.py").is_file():
        return True
    pp = repo / "pyproject.toml"
    if pp.is_file():
        try:
            text = pp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        return "[project]" in text or "[tool.poetry]" in text or "[build-system]" in text
    return False


def _need(binary: str, apt_pkg: str, missing: list[str]) -> None:
    if not shutil.which(binary) and apt_pkg not in missing:
        missing.append(apt_pkg)


def detect_build(repo: Path, tool: Tool, update: bool = False) -> tuple[list[Step], list[str]]:
    """Return (steps, notes). Steps are proposals; the caller confirms them first."""
    steps: list[Step] = []
    notes: list[str] = []
    missing: list[str] = []
    if not repo.is_dir():
        return steps, [f"{repo} does not exist"]

    venv = repo / ".venv"
    pip = str(venv / "bin" / "pip")
    reqs = repo / "requirements.txt"
    py_project = _has_py_project(repo)
    root_py = [p for p in repo.glob("*.py") if p.name not in _SKIP_PY]
    is_python = tool.itype == "git_python" or py_project or reqs.is_file()

    if is_python and (reqs.is_file() or py_project):
        if not venv.exists():
            steps.append(Step(["python3", "-m", "venv", str(venv)], "Create a private virtualenv"))
        if reqs.is_file():
            steps.append(Step([pip, "install", "-r", str(reqs)], "Install Python requirements into the venv",
                              cwd=str(repo)))
        if py_project:
            steps.append(Step([pip, "install", "."], "pip install the project into the venv", cwd=str(repo)))
    elif is_python and root_py:
        notes.append("Python tool without a requirements file - it will run with the system python3.")

    if (repo / "go.mod").is_file():
        _need("go", "golang-go", missing)
        steps.append(Step(["go", "install", "./..."], "Build Go binaries into the tool folder",
                          cwd=str(repo), env={"GOBIN": str(repo / ".brokkr-bin")}))
    elif (repo / "Cargo.toml").is_file():
        _need("cargo", "cargo", missing)
        steps.append(Step(["cargo", "build", "--release"], "Build with cargo", cwd=str(repo)))
    elif not is_python and ((repo / "Makefile").is_file() or (repo / "makefile").is_file()):
        _need("make", "make", missing)
        _need("cc", "build-essential", missing)
        steps.append(Step(["make", f"-j{os.cpu_count() or 2}"], "Build with make", cwd=str(repo)))
    elif not is_python and (repo / "CMakeLists.txt").is_file():
        _need("cmake", "cmake", missing)
        _need("cc", "build-essential", missing)
        steps.append(Step(["cmake", "-S", ".", "-B", "build"], "Configure with CMake", cwd=str(repo)))
        steps.append(Step(["cmake", "--build", "build", "-j", str(os.cpu_count() or 2)], "Build with CMake",
                          cwd=str(repo)))

    if (repo / "Gemfile").is_file() and not is_python:
        _need("bundle", "ruby-bundler", missing)
        steps.append(Step(["bundle", "config", "set", "--local", "path", "vendor/bundle"],
                          "Keep Ruby gems inside the tool folder", cwd=str(repo)))
        steps.append(Step(["bundle", "install"], "Install Ruby gems", cwd=str(repo)))
    if (repo / "package.json").is_file() and not steps and not is_python:
        _need("npm", "npm", missing)
        steps.append(Step(["npm", "install", "--omit=dev"], "Install Node dependencies", cwd=str(repo)))

    for script in ("install.sh", "setup.sh", "install.py", "installer.sh"):
        if (repo / script).is_file():
            notes.append(f"Upstream ships {script} - not run automatically. Review it and run it yourself if needed.")
    if (repo / "configure").is_file() and not steps:
        notes.append("Autotools project: run ./configure && make in the tool folder if you need a build.")

    if missing:
        steps.insert(0, Step(APT_INSTALL + missing, "Install build toolchain: " + ", ".join(missing), root=True))
    if not steps and not notes:
        notes.append("Nothing to build - scripts run straight from the clone.")
    return steps, notes


# --------------------------------------------------------------------- entry point
def _is_exec_file(p: Path) -> bool:
    try:
        return p.is_file() and os.access(p, os.X_OK)
    except OSError:
        return False


def _pick(cands: list[Path], target: str, allow_single: bool) -> Path | None:
    for c in cands:
        if norm(c.stem if c.suffix in _SCRIPT_EXT else c.name) == target or norm(c.name) == target:
            return c
    if allow_single and len(cands) == 1:
        return cands[0]
    return None


def find_entry(repo: Path, tool: Tool) -> Path | None:
    target = norm(tool.name)
    venv_bin = repo / ".venv" / "bin"
    if venv_bin.is_dir():
        scripts = sorted(p for p in venv_bin.iterdir() if p.is_file() and not _VENV_BASE.match(p.name))
        hit = _pick(scripts, target, allow_single=False)
        if hit:
            return hit
    for d, single in ((repo / ".brokkr-bin", True), (repo / "target" / "release", True), (repo / "bin", False),
                      (repo / "build", False)):
        if d.is_dir():
            exes = sorted(p for p in d.iterdir() if _is_exec_file(p) and not p.name.endswith(".d"))
            hit = _pick(exes, target, allow_single=single)
            if hit:
                return hit
    root_files = sorted(p for p in repo.iterdir() if p.is_file() and p.suffix in _SCRIPT_EXT
                        and p.name not in _SKIP_PY and not p.name.startswith("."))
    # exact name match, executables first
    exact = [p for p in root_files if norm(p.stem) == target or norm(p.name) == target]
    exact.sort(key=lambda p: (not _is_exec_file(p), _SCRIPT_EXT.index(p.suffix)))
    if exact:
        return exact[0]
    for stem in ("main", "run", "cli", "app", "start"):
        for p in root_files:
            if p.stem.lower() == stem and p.suffix in (".py", ".sh"):
                return p
    py = [p for p in root_files if p.suffix == ".py" and not p.name.startswith("test")]
    if len(py) == 1:
        return py[0]
    sh = [p for p in root_files if p.suffix == ".sh" and p.stem.lower() not in ("install", "setup", "installer")]
    if len(sh) == 1:
        return sh[0]
    # nested package dir with the tool's name: <repo>/<name>/<name>.py
    sub = repo / tool.name
    if sub.is_dir():
        for p in sorted(sub.glob("*.py")):
            if norm(p.stem) == target:
                return p
    return None


def _interpreter(entry: Path, repo: Path) -> list[str]:
    venv_py = repo / ".venv" / "bin" / "python"
    if entry.parent == repo / ".venv" / "bin":
        return []
    if entry.suffix == ".py":
        return [str(venv_py)] if venv_py.exists() else ["python3"]
    if entry.suffix == ".sh":
        return ["bash"]
    if entry.suffix == ".pl":
        return ["perl"]
    if entry.suffix == ".rb":
        if (repo / "vendor" / "bundle").is_dir():
            return ["env", f"BUNDLE_GEMFILE={repo / 'Gemfile'}", "bundle", "exec", "ruby"]
        return ["ruby"]
    if entry.suffix == ".js":
        return ["node"]
    if _is_exec_file(entry):
        return []
    try:
        first = entry.open("r", encoding="utf-8", errors="replace").readline()
    except OSError:
        first = ""
    if first.startswith("#!"):
        parts = shlex.split(first[2:].strip())
        if parts and "python" in " ".join(parts) and venv_py.exists():
            return [str(venv_py)]
        return parts
    return ["python3"]


def is_managed_wrapper(path: Path) -> bool:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            return WRAPPER_MARK in fh.read(400)
    except OSError:
        return False


def write_wrapper(tool: Tool, entry: Path, repo: Path) -> Path | None:
    """Create ~/.local/bin/<tool> that execs the entry point. Never clobbers foreign files."""
    from .resolver import safe_dirname

    wrapper = paths.bin_dir() / safe_dirname(tool.name)
    if (wrapper.exists() or wrapper.is_symlink()) and not is_managed_wrapper(wrapper):
        wrapper = paths.bin_dir() / (safe_dirname(tool.name) + "-brokkr")
        if (wrapper.exists() or wrapper.is_symlink()) and not is_managed_wrapper(wrapper):
            return None
    argv = _interpreter(entry, repo) + [str(entry)]
    body = (
        "#!/bin/sh\n"
        f"# {WRAPPER_MARK} launcher for {tool.name} - regenerated on update; "
        f"remove with: brokkr remove {shlex.quote(tool.name)}\n"
        f"export BROKKR_TOOL_DIR={shlex.quote(str(repo))}\n"
        f"exec {shlex.join(argv)} \"$@\"\n"
    )
    wrapper.write_text(body, encoding="utf-8")
    wrapper.chmod(0o755)
    return wrapper
