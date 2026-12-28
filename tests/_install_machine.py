"""One user's machine for the install lab: a clean environment with the wheel of this tree, the server that plays GitHub, and an empty cache.

Shared by the ``tests/test_install_lab_*_e2e.py`` files, which import the fixtures by name. ``tests/_install_lab.py`` is the server itself.

The engine is the real one, at the tag of the core's seal. The GeoIP database is the one of the repository (``scripts/ci_lab_geoip.py``), packed as a
release asset: the verdict of the lab is reused, so nothing it reads may change from one day to the next.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import _install_lab as lab
import pytest
from _servers import LocalServer

ENGINE_REPO = "oss-invisible/firefox_antidetect_patch"
GEOIP_REPO = "daijro/geoip-all-in-one"
#: The tag of the release of the GeoIP database the server serves: fixed, and newer than the 2000.01.01 a test gives the copy already in a cache.
GEOIP_TAG = "2001.01.01"
ROOT = Path(__file__).resolve().parents[1]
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
    done = subprocess.run([python, "-c", code], check=False, capture_output=True, text=True, timeout=120, env=env)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.strip().splitlines()[-1]


def _geoip_release(asset: str, name: str, into: Path) -> lab.Release:
    """The release of the GeoIP database: the test database of the repository, under the names the core asks for."""
    spec = importlib.util.spec_from_file_location("ci_lab_geoip_of_the_lab", ROOT / "scripts" / "ci_lab_geoip.py")
    geoip = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(geoip)
    database = geoip.build(geoip.load_pin(ROOT / "ci" / "geoip.json"), into / "database")
    packed = into / asset
    with zipfile.ZipFile(packed, "w") as archive:
        archive.write(database, name)
    return lab.Release(GEOIP_REPO, GEOIP_TAG, [packed])


def releases_of(python: str, supply: Path) -> "tuple[str, list]":
    """(the name of the engine asset, the releases the server serves to the product installed for ``python``)."""
    tag, asset = _ask(python, "import platform, sys\nfrom invisible_core.seal import active_seal\ns = active_seal()\n"
                      "print(s.tag, s.asset_for(sys.platform, platform.machine()).name)", _env()).split()
    geoip_asset, geoip_name = _ask(python, "from invisible_core.constants import GEOIP_ASSET as a, GEOIP_MMDB_NAME as n; print(a, n)", _env()).split()
    # A line round has no release of the engine yet: the archive is the one of the run the pointer names (install-lab.yml).
    archives = os.environ.get("INVPW_E2E_ENGINE_ARCHIVES")
    engine = lab.Release(ENGINE_REPO, tag, [Path(archives) / asset]) if archives else lab.gh_release(ENGINE_REPO, asset, supply / "engine", tag)
    return asset, [engine, _geoip_release(geoip_asset, geoip_name, supply / "geoip")]


@pytest.fixture(scope="module")
def github(venv_python, tmp_path_factory):
    """The server with the real engine of the installed core's seal and the GeoIP database of the repository, and the names redirected to it."""
    supply = tmp_path_factory.mktemp("supply")
    asset, releases = releases_of(venv_python, supply)
    root, cert, key = lab.make_root(supply / "tls")
    with lab.serving(releases, cert, key) as server, lab.redirected():
        server.engine, server.root = asset, root
        yield server


class Install:
    """One user's machine: an empty cache and the environment the product runs in."""

    def __init__(self, python: str, github, cache: Path) -> None:
        self.python, self.cache = python, cache
        self.env = _env(SSL_CERT_FILE=str(github.root), INVISIBLE_PLAYWRIGHT_CACHE_DIR=str(cache))

    def fetch(self, within: float = 600, **extra: str) -> tuple[int, str]:
        try:
            done = subprocess.run([self.python, "-m", "invisible_playwright", "fetch"], check=False, capture_output=True, text=True, timeout=within,
                                  env=dict(self.env, **extra))
        except subprocess.TimeoutExpired as hung:
            raise AssertionError("fetch was still running after {:.0f} s: it never gave up\n{}".format(within, (hung.stderr or b"")[-2000:]))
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


# ── a page for a launch ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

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
    server = LocalServer(("127.0.0.1", 0), _Page)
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


def launch(machine, url: str, env: dict) -> str:
    """One launch of the browser on ``machine`` that opens ``url``: everything it said."""
    done = subprocess.run([machine.python, "-c", _LAUNCH, url], check=False, capture_output=True, text=True, timeout=600, env=env)
    said = done.stdout + done.stderr
    assert done.returncode == 0 and "TITLE the first page" in done.stdout, said[-4000:]
    return said
