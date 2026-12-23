"""A user's first download of the engine while GitHub or the disk misbehaves.

The wheel of this tree is installed with pip into a clean virtual environment, and ``python -m invisible_playwright fetch`` runs there with an empty cache against
a server that plays GitHub (``tests/_install_lab.py``). Each test is one way a real first install went wrong, named in its docstring.

Run by the ``install-lab`` job of ``.github/workflows/tests.yml`` on Linux and Windows, never by the other e2e runs: it edits the runner's hosts file.

    INVPW_E2E_WHEEL=dist/<wheel> pytest tests/test_install_lab_download_e2e.py -m e2e -o addopts=""
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import _install_lab as lab

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(900)]

ENGINE_REPO = "oss-invisible/firefox_antidetect_patch"
GEOIP_REPO = "daijro/geoip-all-in-one"
#: Variables that would take the product off the road a user is on.
_NOT_A_USERS = ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "GITHUB_TOKEN", "GH_TOKEN", "STEALTHFOX_GITHUB_TOKEN", "INVISIBLE_SEAL_FILE",
                "INVISIBLE_PLAYWRIGHT_ENGINE_DIR", "INVISIBLE_PLAYWRIGHT_CACHE_DIR", "INVISIBLE_DOWNLOAD_DEADLINE", "STEALTHFOX_GEOIP_MMDB",
                "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "SSL_CERT_FILE")


def _env(**extra: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in _NOT_A_USERS}
    env.update(extra)
    return env


@pytest.fixture(scope="module")
def venv_python(tmp_path_factory) -> str:
    """A clean environment with the wheel of this tree, installed by pip; the core from the index, or from the wheel of the branch when the round has one."""
    wheel = os.environ["INVPW_E2E_WHEEL"]
    home = tmp_path_factory.mktemp("venv")
    subprocess.run([sys.executable, "-m", "venv", str(home)], check=True, timeout=300, env=_env())
    python = str(home / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    command = [python, "-m", "pip", "install", "--quiet", str(Path(wheel).resolve())]
    cores = Path(os.environ.get("RUNNER_TEMP", "")) / "core-wheel"
    command += [str(core) for core in cores.glob("invisible_core-*.whl")]
    subprocess.run(command, check=True, timeout=600, env=_env())
    return python


def _ask(python: str, code: str, env: dict) -> str:
    done = subprocess.run([python, "-c", code], capture_output=True, text=True, timeout=120, env=env)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.strip().splitlines()[-1]


@pytest.fixture(scope="module")
def github(venv_python, tmp_path_factory):
    """The server with the real engine of the installed core's seal and the real GeoIP database, and the names redirected to it."""
    supply = tmp_path_factory.mktemp("supply")
    tag, asset = _ask(venv_python, "import platform, sys\nfrom invisible_core.seal import active_seal\ns = active_seal()\n"
                      "print(s.tag, s.asset_for(sys.platform, platform.machine()).name)", _env()).split()
    geoip_asset = _ask(venv_python, "from invisible_core.constants import GEOIP_ASSET as a; print(a)", _env())
    releases = [lab.gh_release(ENGINE_REPO, asset, supply / "engine", tag), lab.gh_release(GEOIP_REPO, geoip_asset, supply / "geoip")]
    root, cert, key = lab.make_root(supply / "tls")
    with lab.serving(releases, cert, key) as server, lab.redirected():
        server.engine, server.root = asset, root
        yield server


class Install:
    """One user's machine: an empty cache and the environment the product runs in."""

    def __init__(self, python: str, github, cache: Path) -> None:
        self.python, self.cache = python, cache
        self.env = _env(SSL_CERT_FILE=str(github.root), INVISIBLE_PLAYWRIGHT_CACHE_DIR=str(cache))

    def fetch(self, within: float = 600, **extra: str) -> "tuple[int, str]":
        try:
            done = subprocess.run([self.python, "-m", "invisible_playwright", "fetch"], capture_output=True, text=True, timeout=within,
                                  env=dict(self.env, **extra))
        except subprocess.TimeoutExpired as hung:
            raise AssertionError("fetch was still running after %.0f s: it never gave up\n%s" % (within, (hung.stderr or b"")[-2000:]))
        return done.returncode, done.stdout + done.stderr

    def engine_root(self) -> Path:
        return Path(_ask(self.python, "from invisible_core.download import engine_root; print(engine_root())", self.env))

    def leftovers(self) -> list:
        root = self.engine_root()
        return sorted(p.name for p in root.glob(".tmp-*")) if root.is_dir() else []

    def installed(self, code: int, said: str) -> None:
        assert code == 0, said[-3000:]
        path = _ask(self.python, "from invisible_core.download import ensure_binary; print(ensure_binary())", self.env)
        assert Path(path).is_file(), path
        assert self.leftovers() == []


@pytest.fixture
def machine(venv_python, github, tmp_path):
    github.reset()
    return Install(venv_python, github, tmp_path / "cache")


def _engine(github, how: str, routes=("api", "direct"), times: int = 10 ** 9):
    """A fault of the engine archive alone, on ``routes``, the first ``times`` requests of each."""
    return lambda release, asset, route, hit: how if asset == github.engine and route in routes and hit <= times else None


def test_an_install_succeeds_while_every_direct_link_answers_504(machine, github):
    """The direct release links answered 504 for every file while the API answered; an install that knew only the link failed (changelog 0.46.4)."""
    github.reset(lambda release, asset, route, hit: lab.GATEWAY if route == "direct" else None)
    machine.installed(*machine.fetch())
    assert ("api", github.engine, "ok") in github.log, github.log


def test_an_install_succeeds_while_the_api_answers_504(machine, github):
    """The mirror case of the one above: the API route down, the direct link good."""
    github.reset(lambda release, asset, route, hit: lab.GATEWAY if route in ("index", "api") else None)
    machine.installed(*machine.fetch())
    assert ("direct", github.engine, "ok") in github.log, github.log


def test_one_504_on_the_engine_is_asked_again(machine, github):
    """A single gateway time-out on the engine download ended the install at the first try (changelog 0.25.3)."""
    github.reset(_engine(github, lab.GATEWAY, times=1))
    code, said = machine.fetch()
    machine.installed(code, said)
    assert (("api", github.engine, lab.GATEWAY) in github.log) and ("asking again" in said), said[-2000:]


def test_a_connection_that_closes_halfway_is_asked_again(machine, github):
    github.reset(_engine(github, lab.CUT, times=1))
    machine.installed(*machine.fetch())
    assert ("api", github.engine, lab.CUT) in github.log, github.log


def test_a_download_of_one_byte_at_a_time_is_given_up_with_the_way_out(machine, github):
    """A link delivering one byte at a time never trips a per-read timeout, and the download never ended (changelog 0.6.1). The product's own deadline,
    set short here, must end it and name the variable that raises it; the limit of the subprocess only keeps a hang from holding the runner."""
    github.reset(_engine(github, lab.TRICKLE))
    code, said = machine.fetch(within=180, INVISIBLE_DOWNLOAD_DEADLINE="20")
    assert code != 0 and "deadline" in said and "INVISIBLE_DOWNLOAD_DEADLINE" in said, said[-3000:]
    assert machine.leftovers() == [], said[-2000:]


def test_github_that_cannot_be_reached_ends_in_an_error_and_leaves_nothing(machine):
    with lab.redirected("127.0.0.2"):           # nothing listens there
        code, said = machine.fetch()
    assert code != 0 and "failed 3 times" in said, said[-3000:]
    assert machine.leftovers() == [], said[-2000:]


_KILLED_WHILE_EXTRACTING = """
import os, threading
from invisible_core.download import ensure_binary, engine_root

def die_once_a_file_is_out():
    pause = threading.Event()
    while not any(p.is_file() and p.name != '.owner.lock' for p in engine_root().glob('.tmp-*/**/*')):
        pause.wait(0.02)
    os._exit(9)

def status(phase):
    if phase == 'extracting':
        threading.Thread(target=die_once_a_file_is_out).start()

ensure_binary(status=status)
os._exit(3)
"""


def test_the_tree_of_a_download_killed_while_extracting_is_swept_by_the_next(machine):
    """A process killed while verifying or extracting left its .tmp-<tag>-<pid> tree in the cache for ever (changelog 0.12.3)."""
    killed = subprocess.run([machine.python, "-c", _KILLED_WHILE_EXTRACTING], capture_output=True, text=True, timeout=600, env=machine.env)
    assert killed.returncode == 9, "the download was not killed in the middle of the extraction: %s %s" % (killed.returncode, killed.stderr[-2000:])
    assert machine.leftovers() != [], "the killed download left no tree to sweep"
    machine.installed(*machine.fetch())
