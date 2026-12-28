"""The times of a long page in another language, read on ours, on our engine without the client, on the published package and on retail Firefox 159, for the judge of the two looks.

The page and the gesture are those of ``tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py``, which judges what is not a time. This file judges nothing: it reads and
writes ``times-<system>-<arm of the page>-<look>-<machine>.json`` into ``INVPW_TWO_LOOKS_OUT``, and ``scripts/ci_two_looks.py`` judges what several machines wrote
(``.github/workflows/two-looks.yml``). One duration of one machine says nothing: a difference under the noise of the machines is no difference.

THE BROWSERS, their loads in turn in one job, one load each in a round: retail Firefox 159; the bare, the engine of this round without the client (``tests/_bare_engine.py``): started and
driven as retail is, on the ``user.js`` and the environment that the client of the candidate gave its engine; the published package, from an environment of its own with its own engine
(``PUBLISHED_PYTHON``); the candidate, the package of this tree on the engine of this round; and on the second look the published package once more, the identical copy, which says how far two
equal browsers stand on this machine. The order of the rounds is a Williams square of the browsers, so in it each one takes each place of a round, and follows each other one, as often as any other; the rounds are the
number the judge asks, rounded up to a whole number of squares. The browsers of ours start in an order that turns with the machine.

DECLARED DIFFERENCE (F372), what is left of it: ours is longer than retail from ``responseEnd`` to ``domContentLoadedEventEnd`` and to ``loadEventEnd``, and in the longest gap of the timer chain (on
a new page under Windows and Linux, on the same page under Windows). Juggler's modules are imported at the birth of a content process, not at its first document; without that, ours is later still.
The declaration is what ours is expected to read beside retail for each reading, in ``ci/two-looks.json`` (a share of retail, with a fixed part where one does not grow with the machine), with
the noise and the margin it was measured with: the judge is red when ours grows past it and when it disappears. What the published package stands, on the same machine, from what was declared of
it when it was published is taken away first (``scripts/ci_two_looks.py``, AGAINST RETAIL). On Linux retail is read and does not judge: the reference of ours is the bare, from the engine that
``ci/two-looks.json`` names, so that what the client and Juggler cost a page is held to the same margin (``scripts/ci_two_looks.py``, AGAINST ITS OWN ENGINE).
stock-test: tests/test_the_times_of_a_long_page_e2e.py::test_the_times_of_a_long_page_are_read_on_the_three_browsers

THE FAULT (``INVPW_TWO_LOOKS_FAULT``, a number of ms; empty but in a proof of the judge): the page of the candidate, and no other, waits that long in its head, before the script that reads it, so
``domContentLoadedEventEnd`` and ``loadEventEnd`` are later by it and the gap of the timers is not. A page reads its clock in steps of 1 ms (``privacy.reduceTimerPrecision``), so the wait counts
changes of that clock, their number drawn at random so that the mean of the wait is the number asked.
"""
from __future__ import annotations

import configparser
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest
from _bare_engine import BareSession, client_engine, without_client
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _stock_twin import RETAIL_FOCUS_PREFS, BrokenControl
from _two_looks_arm import Arm
from _window_origin import CASES
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, PREF, PREF_JS, _Site, _load, _reference

pytestmark = pytest.mark.e2e

TESTS = Path(__file__).resolve().parent
CONFIG = TESTS.parent / "ci" / "two-looks.json"
#: The wait of the fault, for the head of the page of the candidate (module docstring): under 0.5 ms one change of the clock with probability twice the number, above it
#: ``floor(ms + 0.5 + a uniform random)`` changes; a first change comes after half a step on average.
FAULT = ("<script>(() => { const want = %r; const n = want <= 0.5 ? (Math.random() < 2 * want ? 1 : 0) : Math.floor(want + 0.5 + Math.random()); "
         "let last = performance.now(), seen = 0; while (seen < n) { const now = performance.now(); if (now !== last) { seen++; last = now; } } })();</script>")


def _orders(names: List[str]) -> List[Tuple[str, ...]]:
    """A Williams square: the rows 0, 1, n-1, 2, n-2, ... shifted by each number, and for an odd number of browsers the same rows reversed."""
    n = len(names)
    first = [0] + [(i + 1) // 2 if i % 2 else n - i // 2 for i in range(1, n)]
    rows = [[(place + shift) % n for place in first] for shift in range(n)]
    if n % 2:
        rows += [row[::-1] for row in rows]
    return [tuple(names[i] for i in row) for row in rows]


def _env(published: bool) -> Dict[str, str]:
    """The environment of an arm: the job's, and for the published package without what points at the engine and the core of this round."""
    env = dict(os.environ)
    if published:
        for name in ("INVPW_BINARY_PATH", "INVISIBLE_SEAL_FILE", "PIP_FIND_LINKS", "UV_FIND_LINKS"):
            env.pop(name, None)
    env["PYTHONPATH"] = str(TESTS)
    return env


def _named(name: str) -> str:
    value = os.environ.get(name, "")
    assert value, "%s is not set: this test is run by .github/workflows/two-looks.yml, which sets it" % name
    return value


def binary_of(executable: Any) -> Dict[str, str]:
    """The version and the build of the Firefox of ``executable``, from the ``application.ini`` beside it: the record carries it and the judge holds the engine the core says to it."""
    ini = configparser.ConfigParser(interpolation=None)
    with open(Path(executable).resolve().parent / "application.ini", encoding="utf-8") as handle:
        ini.read_file(handle)
    return {"version": ini["App"]["Version"], "build_id": ini["App"]["BuildID"]}


@pytest.mark.wall_clock       # it reads durations of loads: the machine is the job's alone
@pytest.mark.parametrize("same_page", [False, True], ids=["new-page", "same-page"])
def test_the_times_of_a_long_page_are_read_on_the_three_browsers(same_page, firefox_binary, monkeypatch):
    out = Path(_named("INVPW_TWO_LOOKS_OUT"))
    published_python = _named("PUBLISHED_PYTHON")
    look, machine = _named("INVPW_TWO_LOOKS_LOOK"), int(_named("INVPW_TWO_LOOKS_MACHINE"))
    assert look in ("first", "second"), look
    config = json.loads(Path(os.environ.get("INVPW_TWO_LOOKS_CONFIG") or CONFIG).read_text(encoding="utf-8"))
    fault = float(os.environ.get("INVPW_TWO_LOOKS_FAULT") or 0)
    binary = binary_of(firefox_binary)
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    ours = ["published", "candidate"] + (["published_bis"] if look == "second" else [])
    orders = _orders(["retail", "bare"] + ours)
    rounds = math.ceil(config["rounds"] / len(orders)) * len(orders)
    loads: Dict[str, List[Dict[str, float]]] = {name: [] for name in ["retail", "bare"] + ours}
    sites = {name: _Site(FAULT % fault if name == "candidate" and fault else "") for name in loads}
    arms: Dict[str, Arm] = {}
    started = time.monotonic()
    for site in sites.values():
        site.__enter__()
    session = RetailSession(retail_executable(), CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS)
    try:
        _reference(session.__enter__)
        try:
            retail = _reference(lambda: RetailDriver(session))
            pref = _reference(lambda: retail.chrome.script(PREF_JS)["value"])
            if pref is not True:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail profile has %s = %r" % (PREF, pref))
            with tempfile.TemporaryDirectory(prefix="invpw-two-looks-", ignore_cleanup_errors=True) as away:
                turn = machine % len(ours)
                for name in ours[turn:] + ours[:turn]:
                    published = name != "candidate"
                    arms[name] = Arm(name, published_python if published else sys.executable, None if published else str(firefox_binary), _env(published), Path(away))
                for name, arm in arms.items():
                    print("%s: %r" % (name, arm.ready), flush=True)
                # What the bare is started on is read from the engine the candidate has open, which stays open while the bare is read.
                bare_session = without_client(lambda: BareSession(str(firefox_binary), *client_engine(arms["candidate"].process.pid)))
                without_client(bare_session.__enter__)
                try:
                    bare = without_client(lambda: RetailDriver(bare_session))
                    for round_ in range(rounds):
                        for name in orders[round_ % len(orders)]:
                            if name == "retail":
                                times = _reference(lambda: _load(sites["retail"], retail, same_page, False))["times"]
                            elif name == "bare":
                                times = without_client(lambda: _load(sites["bare"], bare, same_page, False))["times"]
                            else:
                                times = arms[name].load(sites[name].url("/page"), same_page)["times"]
                            loads[name].append(times)
                        print("round %d of %d after %.0f s" % (round_ + 1, rounds, time.monotonic() - started), flush=True)
                finally:
                    without_client(lambda: bare_session.__exit__(None, None, None))
                for arm in arms.values():
                    arm.close()
        finally:
            _reference(lambda: session.__exit__(None, None, None))
    finally:
        for arm in arms.values():
            arm.close()
        for site in sites.values():
            site.__exit__(None, None, None)
    system, page = "windows" if sys.platform == "win32" else "linux", "same-page" if same_page else "new-page"
    record: Dict[str, Any] = {"system": system, "case": page, "look": look, "machine": machine, "rounds": rounds, "fault": fault,
                              "versions": {name: arm.ready for name, arm in arms.items()}, "binary": binary, "seconds": time.monotonic() - started, "arms": loads}
    out.mkdir(parents=True, exist_ok=True)
    (out / ("times-%s-%s-%s-%d.json" % (system, page, look, machine))).write_text(json.dumps(record), encoding="utf-8")
    assert all(len(read) == rounds for read in loads.values()), {name: len(read) for name, read in loads.items()}
