"""The GeoIP database of a user's machine while GitHub or the disk misbehaves.

The same machine and server as ``tests/test_install_lab_download_e2e.py``. Each test is one way a real start went wrong, named in its docstring.

Run by the ``install-lab`` job of ``.github/workflows/install-lab.yml`` on Linux and Windows, never by the other e2e runs: it edits the runner's hosts file.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import _install_lab as lab
import pytest
from _install_machine import GEOIP_REPO, _ask

pytest_plugins = ["_install_machine"]          # the machine, the server and the venv fixtures
pytestmark = [pytest.mark.e2e, pytest.mark.timeout(900)]

#: A public address of the documentation range: no database holds it, which only matters when there is a database to ask.
_EXIT_IP = "203.0.113.7"

_START = """
import sys
from invisible_core import ensure_geoip_mmdb
print("calling", flush=True)
print(ensure_geoip_mmdb(), flush=True)
"""

_LANGUAGE_OF_THE_EXIT = f"""
from invisible_core._geo import GeoTimezoneError
from invisible_core._locale import decide_session_locale
try:
    said = decide_session_locale("auto", egress_ip={_EXIT_IP!r}, proxy=None)
except GeoTimezoneError as refused:
    print("refused", refused.kind)
else:
    print("declared", said.primary)
"""


def _geoip_dir(machine) -> Path:
    return Path(_ask(machine.python, "from invisible_core._geoip_db import _geoip_root; print(_geoip_root())", machine.env))


def _start(machine) -> tuple[int, str]:
    done = subprocess.run([machine.python, "-c", _START], check=False, capture_output=True, text=True, timeout=600, env=machine.env)
    return done.returncode, done.stdout + done.stderr


def _database_of(said: str) -> Path:
    return Path(next(line for line in said.splitlines() if line.strip().endswith(".mmdb")).strip())


def _stale(machine) -> None:
    """The last good check of GitHub was long ago: the next start asks again."""
    state = _geoip_dir(machine) / ".last-check.json"
    state.write_text(json.dumps({"checked_at": 0}), encoding="utf-8")


def test_the_second_start_asks_github_for_nothing(machine, github):
    """GitHub was asked for the database at every start of a session (changelog 0.51.1). After a first install, neither the fetch nor a start asks anything."""
    machine.installed(*machine.fetch())
    github.reset()
    code, said = machine.fetch()
    assert code == 0, said[-3000:]
    code, said = _start(machine)
    assert code == 0, said[-3000:]
    assert github.log == [], github.log


def test_two_starts_together_on_an_empty_cache_download_the_database_once(machine, github):
    """Sessions started together on an empty cache read a database not yet finished (changelog 0.36.1). The server holds the first answer until both
    starts are calling, so they are inside the same download."""
    asset = next(iter(github.releases[GEOIP_REPO].files))
    github.reset(lambda release, name, route, hit: lab.HOLD if name == asset and hit == 1 else None)
    starts = [subprocess.Popen([machine.python, "-c", _START], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=machine.env) for _ in range(2)]
    try:
        for start in starts:
            assert start.stdout.readline().strip() == "calling"
        assert github.held.wait(600), "no start asked for the database"
        github.release.set()
        ended = [start.communicate(timeout=600) for start in starts]
    finally:
        github.release.set()
        for start in starts:
            if start.poll() is None:
                start.kill()
    assert [start.returncode for start in starts] == [0, 0], ended
    paths = [Path(out.strip().splitlines()[-1]) for out, _ in ended]
    assert paths[0] == paths[1] and paths[0].is_file(), paths
    assert len([entry for entry in github.log if entry[1] == asset]) == 1, github.log


def test_a_start_with_a_cached_database_and_github_failing_neither_waits_nor_retries(machine, github):
    """A transient error on the GeoIP update made a start wait up to 10 seconds and print a retry (wrapper 0.25.3). With a copy in the cache a newer release
    that cannot be fetched is asked once and the copy is used, without a retry."""
    code, said = _start(machine)
    assert code == 0, said[-3000:]
    held = _database_of(said)
    older = held.parent.with_name("2000.01.01")
    held.parent.rename(older)
    _stale(machine)
    github.reset(lambda release, name, route, hit: lab.GATEWAY if release.repo == GEOIP_REPO and route in ("api", "direct") else None)
    code, said = _start(machine)
    assert code == 0 and _database_of(said) == older / held.name, said[-3000:]
    assert "asking again" not in said, said[-3000:]
    asset = next(iter(github.releases[GEOIP_REPO].files))
    assert sorted(entry[0] for entry in github.log if entry[1] == asset) == ["api", "direct"], github.log


def test_without_a_database_the_language_of_the_exit_is_refused_and_not_guessed(machine, github):
    """en-US was declared next to a time zone the database did not confirm (registry C145 to C147): with no database the auto language is refused."""
    github.reset(lambda release, name, route, hit: lab.GATEWAY if release.repo == GEOIP_REPO else None)
    assert _ask(machine.python, _LANGUAGE_OF_THE_EXIT, machine.env) == "refused geoip_unavailable", github.log


def test_with_a_database_half_on_the_disk_the_language_of_the_exit_is_refused(machine, github):
    """The same refusal for a database that is there and cannot be read (a truncated file, as a full disk or an interrupted copy leaves it)."""
    code, said = _start(machine)
    assert code == 0, said[-3000:]
    held = _database_of(said)
    with open(held, "r+b") as database:
        database.truncate(held.stat().st_size // 2)
    assert _ask(machine.python, _LANGUAGE_OF_THE_EXIT, machine.env) == "refused geoip_unreadable", github.log
