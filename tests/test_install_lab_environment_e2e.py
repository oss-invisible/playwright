"""A user's environment: the installer they used, the core they already had, a broken install, and the first launch of the browser.

The same machine and server as ``tests/test_install_lab_download_e2e.py``. Each test is one way a real environment went wrong, named in its docstring. A message
that names a command is followed: the command it prints is run, and it must fix what the message says is broken.

Run by the ``install-lab`` job of ``.github/workflows/install-lab.yml`` on Linux and Windows, never by the other e2e runs: it edits the runner's hosts file.

    INVPW_E2E_WHEEL=dist/<wheel> pytest tests/test_install_lab_environment_e2e.py -m e2e -o addopts=""
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import _install_machine as um
import _lab_faults
import pytest

pytest_plugins = ["_install_machine"]          # the machine, the server and the venv fixtures
pytestmark = [pytest.mark.e2e, pytest.mark.timeout(900)]

REPO = Path(__file__).resolve().parents[1]
#: A core published long before this wheel: what an old environment still holds.
OLD_CORE = "74.88.0"


def _run(command: list, env: dict, within: float = 600) -> subprocess.CompletedProcess:
    return subprocess.run(command, check=False, capture_output=True, text=True, timeout=within, env=env)


def _ok(command: list, env: dict) -> str:
    done = _run(command, env)
    assert done.returncode == 0, "{}\n{}".format(command, (done.stdout + done.stderr)[-3000:])
    return done.stdout


@pytest.fixture(scope="module")
def links(tmp_path_factory) -> Path:
    """The wheels of this round in one directory, where an installer finds them as it finds the index: a command that reinstalls the package can also reach
    a core that this branch builds and the index does not have yet."""
    into = tmp_path_factory.mktemp("links")
    shutil.copy(os.environ["INVPW_E2E_WHEEL"], into)
    for core in (Path(os.environ.get("RUNNER_TEMP", "")) / "core-wheel").glob("invisible_core-*.whl"):
        shutil.copy(core, into)
    return into


def _env(links: Path, **extra: str) -> dict:
    return um._env(PIP_FIND_LINKS=str(links), UV_FIND_LINKS=str(links), **extra)


def _venv(installer: str, home: Path, links: Path, *packages: str) -> str:
    """A clean environment made and filled by ``installer`` ("pip" or "uv")."""
    env = _env(links)
    python = str(home / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    wheels = [str(w) for w in sorted(links.glob("*.whl"))]
    packages = packages or tuple(wheels)
    if installer == "uv":
        _ok([shutil.which("uv"), "venv", "--quiet", "--python", sys.executable, str(home)], env)
        _ok([shutil.which("uv"), "pip", "install", "--quiet", "--python", python, *packages], env)
    else:
        _ok([sys.executable, "-m", "venv", str(home)], env)
        _ok([python, "-m", "pip", "install", "--quiet", *packages], env)
    _lab_faults.apply(python)
    return python


def _printed_command(said: str, python: str, after: str = r"Run: ") -> list:
    """The command a message hands over, split as the shell of the user's system would, with this environment's tools."""
    found = re.search(after + r"([^\n]+)", said)
    assert found, said[-3000:]
    parts = [p.strip('"') for p in shlex.split(found.group(1).strip(), posix=os.name != "nt")]
    if parts[0] == "python":
        parts[0] = python
    elif parts[0] == "uv":
        parts[0] = shutil.which("uv")
    return parts


def _imports(python: str, env: dict) -> subprocess.CompletedProcess:
    return _run([python, "-c", "import invisible_playwright"], env, within=600)


# ── a broken install, and the command the message gives ──────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("installer", ["pip", "uv"])
def test_the_command_of_a_broken_install_is_the_one_of_the_installer_and_works(installer, links, tmp_path):
    """A warning advised pip in a uv environment, which has no pip (changelog 0.38.0). The core is damaged here, as an interrupted install leaves it."""
    python = _venv(installer, tmp_path / "venv", links)
    env = _env(links)
    seal = _ok([python, "-c", "import invisible_core, pathlib; print(pathlib.Path(invisible_core.__file__).with_name('seal.json'))"], env).strip()
    Path(seal).unlink()
    broken = _imports(python, env)
    assert broken.returncode != 0, "importing with no seal.json succeeded"
    command = _printed_command(broken.stderr, python)
    assert (Path(command[0]).stem == "uv") == (installer == "uv"), command
    _ok(command, env)
    fixed = _imports(python, env)
    assert fixed.returncode == 0, fixed.stderr[-3000:]


# ── an older core already in the environment ─────────────────────────────────────────────────────────────────────────────────────────────

def _old_core(links: Path, home: Path) -> tuple[str, str]:
    """A clean install, then the core of long ago put over it without resolving anything: (python, the version this wheel declares)."""
    python = _venv("pip", home, links)
    env = _env(links)
    want = _ok([python, "-c", "from importlib.metadata import requires\n"
                "print([r.split('==')[1].split(';')[0].strip() for r in requires('invisible-playwright') if r.startswith('invisible-core==')][0])"], env).strip()
    _ok([python, "-m", "pip", "install", "--quiet", "--no-deps", f"invisible-core=={OLD_CORE}"], env)
    return python, want


def test_an_older_core_is_replaced_by_the_one_declared(links, tmp_path):
    """With an older core in the environment the launch failed with an ImportError on a symbol (changelog 0.4.5)."""
    python, want = _old_core(links, tmp_path / "venv")
    done = _imports(python, _env(links))
    assert done.returncode == 0, done.stderr[-3000:]
    have = _ok([python, "-c", "from importlib.metadata import version; print(version('invisible-core'))"], _env(links)).strip()
    assert have == want, (have, want, done.stderr[-2000:])


def test_an_older_core_with_the_repair_off_names_the_version_and_the_command_that_works(links, tmp_path):
    """The same environment with the repair switched off: the message must say which version is needed, and its command must give it."""
    python, want = _old_core(links, tmp_path / "venv")
    off = _env(links, INVISIBLE_CORE_AUTOFIX="0")
    broken = _imports(python, off)
    assert broken.returncode != 0 and want in broken.stderr, broken.stderr[-3000:]
    _ok(_printed_command(broken.stderr, python), off)
    fixed = _imports(python, off)
    assert fixed.returncode == 0, fixed.stderr[-3000:]


# ── pip install -e ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_version_of_an_editable_install_is_the_version_of_the_code(links, tmp_path):
    """``__version__`` said the version that was installed, not the one of the code that ran (0.16.2 against 0.22.1)."""
    env = _env(links)
    tree = tmp_path / "tree"
    for name in subprocess.run(["git", "ls-files", "-z"], cwd=REPO, check=True, capture_output=True, text=True, timeout=120).stdout.split("\0"):
        if name and (REPO / name).is_file():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / name, tree / name)
    cores = [str(w) for w in links.glob("invisible_core-*.whl")]
    python = _venv("pip", tmp_path / "venv", links, "-e", str(tree), *cores)
    ask = [python, "-c", "import invisible_playwright as p; print(p.__version__)"]
    pyproject = tree / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    changed, count = re.subn(r'(?m)^version = "[^"]+"', 'version = "999.0.0"', text, count=1)
    assert count == 1, "pyproject.toml has no version line"
    pyproject.write_text(changed, encoding="utf-8")            # the code moves, nothing is installed again
    said = _ok(ask, env).strip().splitlines()[-1]
    assert said == "999.0.0+editable", said


# ── the first launch ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────

class _Page(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        body = b"<!doctype html><title>the first page</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def page_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()
    server.server_close()


_LAUNCH = """
import sys
import invisible_playwright
with invisible_playwright.InvisiblePlaywright(headless=True) as browser:
    page = browser.new_page()
    page.goto(sys.argv[1])
    print("TITLE", page.title())
print("VERSION", invisible_playwright.__version__)
"""


def _launch(machine, url: str, env: dict) -> str:
    done = _run([machine.python, "-c", _LAUNCH, url], env)
    said = done.stdout + done.stderr
    assert done.returncode == 0 and "TITLE the first page" in done.stdout, said[-4000:]
    return said


def test_the_first_launch_of_a_clean_install_opens_a_page_and_the_second_asks_github_for_nothing(machine, github, page_url):
    """Nothing installed but the wheel, and nothing in the cache: the launch downloads what it needs and opens a page; the next one asks GitHub for nothing."""
    said = _launch(machine, page_url, machine.env)
    assert ("api", github.engine, "ok") in github.log or ("direct", github.engine, "ok") in github.log, github.log
    wheel = Path(os.environ["INVPW_E2E_WHEEL"]).name.split("-")[1]
    assert f"VERSION {wheel}" in said, said[-2000:]
    assert machine.leftovers() == [], said[-2000:]
    github.reset()
    _launch(machine, page_url, machine.env)
    assert github.log == [], github.log


# ── an engine that is not the sealed one ─────────────────────────────────────────────────────────────────────────────────────────────────

_RESOLVE = "import sys\nfrom invisible_playwright._engine import resolve_executable\nprint(resolve_executable(sys.argv[1]))"


def test_the_command_of_the_message_about_a_wrong_engine_exists_and_repairs_it(machine):
    """The message about an engine that does not match the seal suggested a command that had been removed (changelog 0.6.0)."""
    machine.installed(*machine.fetch())
    engine = _ok([machine.python, "-c", "from invisible_core.download import ensure_binary; print(ensure_binary())"], machine.env).strip().splitlines()[-1]
    ini = next(p for p in (Path(engine).parent / "application.ini", Path(engine).parent / "browser" / "application.ini") if p.is_file())
    good = ini.read_text(encoding="utf-8")
    changed, count = re.subn(r"(?m)^BuildID=.*$", "BuildID=19700101000000", good)
    assert count == 1, "application.ini has no BuildID line"
    ini.write_text(changed, encoding="utf-8")
    broken = _run([machine.python, "-c", _RESOLVE, engine], machine.env)
    assert broken.returncode != 0, "an engine with another BuildID was accepted"
    repair = _run(_printed_command(broken.stderr, machine.python, after=r"fix\s*:\s*"), machine.env)
    fixed = _run([machine.python, "-c", _RESOLVE, engine], machine.env)
    assert fixed.returncode == 0, (repair.stdout + repair.stderr + fixed.stderr)[-4000:]


# ── a new engine over old security state ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_launch_of_a_new_engine_over_old_security_state_makes_it_again(machine, page_url):
    """A launch with a new engine and security state of ten days or more ran with empty or old data (registry C113 to C115). This test asks the real feed of
    Mozilla: only GitHub is redirected."""
    env = {k: v for k, v in machine.env.items() if k != "STEALTHFOX_SECURITY_STATE"}
    _launch(machine, page_url, env)
    root = Path(_ok([machine.python, "-c", "from invisible_core._security_state import _root; print(_root())"], env).strip().splitlines()[-1])
    now = datetime.datetime.now(datetime.UTC)
    then = (now - datetime.timedelta(days=11)).strftime("%Y-%m-%dT%H:%M:%SZ")
    other = "generated-19700101000000"           # the generation of an engine that is not this one
    aged = []
    for manifest in root.glob("*/*.json"):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if "collections" not in data or "updated_utc" not in data:
            continue
        data["updated_utc"] = then
        manifest.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        for generation in list(manifest.parent.glob("generated-*")):
            result = generation / "securitystate-result.json"
            made = json.loads(result.read_text(encoding="utf-8"))
            made["generated_utc"] = then
            result.write_text(json.dumps(made), encoding="utf-8")
            generation.rename(manifest.parent / other)
            aged.append(manifest.parent / other)
    assert aged, f"the first launch left no security state in {root}"
    said = _launch(machine, page_url, env)
    fresh = [json.loads((g / "securitystate-result.json").read_text(encoding="utf-8")).get("generated_utc", "")
             for g in root.glob("*/generated-*") if g.name != other]
    assert any(stamp > then for stamp in fresh), (fresh, said[-3000:])
    assert "the security state was generated" not in said, said[-3000:]
