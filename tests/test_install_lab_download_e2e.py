"""A user's first download of the engine while GitHub or the disk misbehaves.

The wheel of this tree is installed with pip into a clean virtual environment, and ``python -m invisible_playwright fetch`` runs there with an empty cache against
a server that plays GitHub (``tests/_install_lab.py``). Each test is one way a real first install went wrong, named in its docstring.

Run by the ``install-lab`` job of ``.github/workflows/tests.yml`` on Linux and Windows, never by the other e2e runs: it edits the runner's hosts file.

    INVPW_E2E_WHEEL=dist/<wheel> pytest tests/test_install_lab_download_e2e.py -m e2e -o addopts=""
"""
from __future__ import annotations

import subprocess

import _install_lab as lab
import pytest

pytest_plugins = ["_install_machine"]          # the machine, the server and the venv fixtures
pytestmark = [pytest.mark.e2e, pytest.mark.timeout(900)]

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


_WHERE_THE_NAMES_GO = """
import socket, subprocess, sys
for name in ('api.github.com', 'github.com'):
    print(name, sorted({i[4][0] for i in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)}))
    try:
        print('  connects to', socket.create_connection((name, 443), 5).getpeername())
    except OSError as refused:
        print('  no connection:', refused)
if sys.platform != 'win32':
    print([l for l in open('/etc/nsswitch.conf') if l.startswith('hosts')], open('/etc/hosts').read())
    print(subprocess.run(['sudo', '-n', 'ss', '-ltnp', 'sport = :443'], capture_output=True, text=True).stdout)
"""


@pytest.mark.parametrize("n", range(60))
def test_github_that_cannot_be_reached_ends_in_an_error_and_leaves_nothing(machine, github, n):
    with lab.redirected("127.0.0.2"):           # nothing listens there
        code, said = machine.fetch()
        seen = subprocess.run([machine.python, "-c", _WHERE_THE_NAMES_GO], check=False, capture_output=True, text=True, timeout=120, env=machine.env)
    assert code != 0 and "failed 3 times" in said, (said[-2000:], github.log, seen.stdout, seen.stderr[-1000:])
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
    killed = subprocess.run([machine.python, "-c", _KILLED_WHILE_EXTRACTING], check=False, capture_output=True, text=True, timeout=600, env=machine.env)
    assert killed.returncode == 9, f"the download was not killed in the middle of the extraction: {killed.returncode} {killed.stderr[-2000:]}"
    assert machine.leftovers() != [], "the killed download left no tree to sweep"
    machine.installed(*machine.fetch())
