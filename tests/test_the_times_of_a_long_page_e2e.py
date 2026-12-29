"""The times of a long page in another language, read on ours, on our engine without the client, on the published package and on retail Firefox 162, for the judge of the two looks.

The page and the gesture are those of ``tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py``, which judges what is not a time. This file judges nothing: it reads and
writes ``times-<system>-<arm of the page>-<look>-<machine>.json`` into ``INVPW_TWO_LOOKS_OUT``, and ``scripts/ci_two_looks.py`` judges what several machines wrote
(``.github/workflows/two-looks.yml``). One duration of one machine says nothing: a difference under the noise of the machines is no difference.

THE WINDOWS. The page of every load has the same size on every browser: retail's new window is sized to the page of ours (``tests/_hundred_scripts.py``, ``size_as_page``), and a load whose page has
another size is red.

A SECOND PAGE, on the new-page arm alone (F460): a page of a hundred small scripts, the first load of a new window whose page has the same size on every browser (``tests/_hundred_scripts.py``).
It is read after the rounds of the long page, in two blocks of the same rounds and orders: first with a client of ours that listens to nothing (``scripts_load``), then with one that listens to the
network (``scripts_load_listening``). Retail is loaded in both blocks, so each reading has its retail loads of the same minutes. Nothing is declared of these two readings: ours reads what retail
reads, within the margin, or the judge is red.

A THIRD PAGE, on the same arm (F516, F517): a page where a script makes a thousand nodes and then asks a layout (``tests/_hundred_scripts.py``), the first load of a new window, one load for
both readings (``nodes_made``, ``nodes_layout``). It is read last, in one block of the same rounds and orders, so that what the two other pages read stays what was calibrated. Nothing is
declared of these two readings either.

A FOURTH PAGE, on the same arm (F518): a page that draws a sentence on a canvas, ``strokeText`` with sizes not drawn before and with one size, the first load of a new window, one load for
the readings (``tests/_stroked_sentence.py``). It is read last, after the page of a thousand nodes. The judge holds ``stroke_new`` and ``stroke_same`` to retail on Windows; ``fill_new``,
``fillText`` with sizes not drawn before, is printed here per browser and judges nothing.

A FIFTH PAGE, on the same arm: the page of a hundred thousand nodes, whose work starts after the page has been still for a while (``tests/_hundred_scripts.py``), the first load of a new window,
one load for the three readings (``still_nodes_made``, ``still_nodes_layout``, ``still_script``). The thousand nodes above take about a millisecond, the step of the clock of a page, so what
they read cannot tell a creation of nodes a half slower; these can. It is read last, after the sentence, so that what the other pages read stays what was calibrated.
Its text is in one web font that the page serves, the same bytes for every browser. After it the same page in the fonts of the system (``still_system_nodes_layout``).

ON THE SAME-PAGE ARM ALONE (F547): the long page whose body begins with a frame of its own site, the second load of a page already open, in the same rounds and orders and on the same browsers,
the bare included, in a block of its own after the long page. Its readings are ``frame_dom_content_loaded`` and ``frame_load``: a page with a frame of its own site asks more of a browser than
one without, so the long page alone does not say what it costs.

THE BROWSERS, their loads in turn in one job, one load each in a round: retail Firefox 162; the bare, the engine of this round without the client (``tests/_bare_engine.py``): started and
driven as retail is, on the ``user.js`` and the environment that the client of the candidate gave its engine; the published package, from an environment of its own with its own engine
(``PUBLISHED_PYTHON``); the candidate, the package of this tree on the engine of this round; and on the second look the published package once more, the identical copy, which says how far two
equal browsers stand on this machine. The order of the rounds is a Williams square of the browsers, so in it each one takes each place of a round, and follows each other one, as often as any
other; the rounds are the number the judge asks, rounded up to a whole number of squares of the long page and of the two other pages. The browsers of ours start in an order that turns with the machine. The bare reads the long page
alone: the two pages below are read on the others.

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
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import _hundred_scripts
import _stroked_sentence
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


#: The times of the long page with a frame of its own site that the arm of the same page reads, each as ``frame_<name>`` (F547).
FRAME_READINGS = ("dom_content_loaded", "load")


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
    page_orders = _orders(["retail"] + ours)         # the pages that the bare does not read
    square = math.lcm(len(orders), len(page_orders))  # the loads of a browser are one list: the rounds are whole squares of both
    rounds = math.ceil(config["rounds"] / square) * square
    loads: Dict[str, List[Dict[str, float]]] = {name: [] for name in ["retail", "bare"] + ours}
    sites = {name: _Site(FAULT % fault if name == "candidate" and fault else "") for name in loads}
    frame_sites = {name: _Site(FAULT % fault if name == "candidate" and fault else "", frame=True) for name in loads} if same_page else {}
    scripts_sites = {name: _hundred_scripts.Site({_stroked_sentence.PATH: _stroked_sentence.PAGE}) for name in loads}
    arms: Dict[str, Arm] = {}
    started = time.monotonic()
    for site in (*sites.values(), *frame_sites.values(), *scripts_sites.values()):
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
                # the page of a load has the same size on every browser: the one of ours, which retail's new windows are sized to
                size = arms["candidate"].ready["inner"]
                if any(arm.ready["inner"] != size for arm in arms.values()):
                    raise BrokenControl("BROKEN CONTROL, no finding about ours: the pages of our browsers differ in size: %r" % {name: arm.ready["inner"] for name, arm in arms.items()})
                # What the bare is started on is read from the engine the candidate has open, which stays open while the bare is read.
                bare_session = without_client(lambda: BareSession(str(firefox_binary), *client_engine(arms["candidate"].process.pid)))
                without_client(bare_session.__enter__)
                try:
                    bare = without_client(lambda: RetailDriver(bare_session))
                    def turn_of(name: str, served: Dict[str, _Site], after_pause: bool) -> Dict[str, Any]:
                        """One load of the page of ``served`` on the browser ``name``."""
                        if name == "retail":
                            got = _reference(lambda: _load(served["retail"], retail, same_page, False, size, after_pause=after_pause))
                            if got["inner"] != size:
                                raise BrokenControl("BROKEN CONTROL, no finding about ours: the page of the retail window had the size %r, not %r" % (got["inner"], size))
                        elif name == "bare":
                            got = without_client(lambda: _load(served["bare"], bare, same_page, False, size, after_pause=after_pause))
                            if got["inner"] != size:
                                raise BrokenControl("BROKEN CONTROL, no finding about ours: the page of the window of the bare had the size %r, not %r" % (got["inner"], size))
                        else:
                            got = arms[name].load(served[name].url("/page"), same_page)
                            assert got["inner"] == size, "%s: the page of the new window has the size %r, not %r" % (name, got["inner"], size)
                        return got["times"]

                    for round_ in range(rounds):
                        for name in orders[round_ % len(orders)]:
                            loads[name].append(turn_of(name, sites, True))
                        print("round %d of %d after %.0f s" % (round_ + 1, rounds, time.monotonic() - started), flush=True)
                    if same_page:
                        for round_ in range(rounds):
                            for name in orders[round_ % len(orders)]:
                                got = turn_of(name, frame_sites, False)
                                for reading in FRAME_READINGS:
                                    loads[name][round_]["frame_" + reading] = got[reading]
                            print("frame round %d of %d after %.0f s" % (round_ + 1, rounds, time.monotonic() - started), flush=True)
                        for reading in FRAME_READINGS:
                            print("frame_%s, median of the loads (ms): %s" % (reading, ", ".join("%s %.2f" % (name, statistics.median(load["frame_" + reading] for load in loads[name]))
                                                                                                 for name in orders[0])), flush=True)
                finally:
                    without_client(lambda: bare_session.__exit__(None, None, None))
                if not same_page:
                    # every load of a client that listens to nothing before the first of one that listens: a client that listened once is not one that never did
                    for reading in _hundred_scripts.READINGS:
                        listening = reading == "scripts_load_listening"
                        for round_ in range(rounds):
                            for name in page_orders[round_ % len(page_orders)]:
                                url = scripts_sites[name].url("/page")
                                if name == "retail":
                                    got = _reference(lambda url=url: _hundred_scripts.load(retail, url, False, size))
                                else:
                                    got = arms[name].scripts(url, listening)
                                    assert got["inner"] == size, "%s: the page of the new window has the size %r, not %r" % (name, got["inner"], size)
                                    if listening:
                                        assert min(got["heard"].values()) >= _hundred_scripts.BODIES, "%s: the client listens and was told of %r scripts" % (name, got["heard"])
                                loads[name][round_][reading] = got["load"]
                            print("%s round %d of %d after %.0f s" % (reading, round_ + 1, rounds, time.monotonic() - started), flush=True)
                    for round_ in range(rounds):
                        for name in page_orders[round_ % len(page_orders)]:
                            url = scripts_sites[name].url("/nodes")
                            if name == "retail":
                                got = _reference(lambda url=url: _hundred_scripts.load_nodes(retail, url, size))
                            else:
                                got = arms[name].nodes(url)
                                assert got["inner"] == size, "%s: the page of the new window has the size %r, not %r" % (name, got["inner"], size)
                            for reading in _hundred_scripts.NODES_READINGS:
                                loads[name][round_][reading] = got[reading]
                        print("nodes round %d of %d after %.0f s" % (round_ + 1, rounds, time.monotonic() - started), flush=True)
                    for round_ in range(rounds):
                        for name in page_orders[round_ % len(page_orders)]:
                            url = scripts_sites[name].url("%s?turn=%d" % (_stroked_sentence.PATH, round_))
                            if name == "retail":
                                got = _reference(lambda url=url: _stroked_sentence.load(retail, url, size))
                            else:
                                got = arms[name].stroke(url)
                                assert got["inner"] == size, "%s: the page of the new window has the size %r, not %r" % (name, got["inner"], size)
                            for reading in _stroked_sentence.READINGS:
                                loads[name][round_][reading] = got[reading]
                        print("stroke round %d of %d after %.0f s" % (round_ + 1, rounds, time.monotonic() - started), flush=True)
                    for reading in _stroked_sentence.READINGS:
                        print("%s, median of the loads (ms): %s" % (reading, ", ".join("%s %.2f" % (name, statistics.median(load[reading] for load in loads[name]))
                                                                                  for name in page_orders[0])), flush=True)
                    for round_ in range(rounds):
                        for name in page_orders[round_ % len(page_orders)]:
                            url = scripts_sites[name].url(_hundred_scripts.STILL_PATH)
                            if name == "retail":
                                got = _reference(lambda url=url: _hundred_scripts.load_still(retail, url, size))
                            else:
                                got = arms[name].still(url)
                                assert got["inner"] == size, "%s: the page of the new window has the size %r, not %r" % (name, got["inner"], size)
                            for reading in _hundred_scripts.STILL_READINGS:
                                loads[name][round_][reading] = got[reading]
                        print("still round %d of %d after %.0f s" % (round_ + 1, rounds, time.monotonic() - started), flush=True)
                    for reading in _hundred_scripts.STILL_READINGS:
                        print("%s, median of the loads (ms): %s" % (reading, ", ".join("%s %.2f" % (name, statistics.median(load[reading] for load in loads[name]))
                                                                                  for name in page_orders[0])), flush=True)
                    for round_ in range(rounds):
                        for name in page_orders[round_ % len(page_orders)]:
                            url = scripts_sites[name].url(_hundred_scripts.STILL_SYSTEM_PATH)
                            if name == "retail":
                                got = _reference(lambda url=url: _hundred_scripts.load_still(retail, url, size))
                            else:
                                got = arms[name].still(url)
                                assert got["inner"] == size, "%s: the page of the new window has the size %r, not %r" % (name, got["inner"], size)
                            loads[name][round_]["still_system_nodes_layout"] = got["still_nodes_layout"]
                        print("still system round %d of %d after %.0f s" % (round_ + 1, rounds, time.monotonic() - started), flush=True)
                    for reading in _hundred_scripts.STILL_SYSTEM_READINGS:
                        print("%s, median of the loads (ms): %s" % (reading, ", ".join("%s %.2f" % (name, statistics.median(load[reading] for load in loads[name]))
                                                                                  for name in page_orders[0])), flush=True)
                for arm in arms.values():
                    arm.close()
        finally:
            _reference(lambda: session.__exit__(None, None, None))
    finally:
        for arm in arms.values():
            arm.close()
        for site in (*sites.values(), *frame_sites.values(), *scripts_sites.values()):
            site.__exit__(None, None, None)
    system, page = "windows" if sys.platform == "win32" else "linux", "same-page" if same_page else "new-page"
    record: Dict[str, Any] = {"system": system, "case": page, "look": look, "machine": machine, "rounds": rounds, "fault": fault,
                              "versions": {name: arm.ready for name, arm in arms.items()}, "binary": binary, "seconds": time.monotonic() - started, "arms": loads}
    out.mkdir(parents=True, exist_ok=True)
    (out / ("times-%s-%s-%s-%d.json" % (system, page, look, machine))).write_text(json.dumps(record), encoding="utf-8")
    # Printed and not judged: ci/two-looks.json declares no such reading. The clock of the frames of a runner is not that of a screen (retail Firefox on it waits up to two periods), so it is no
    # reference for this one; the third frame is judged by its distribution, tests/test_the_third_frame_after_a_pause_waits_for_the_clock_of_the_frames_e2e.py.
    print("third frame after a pause, ms of a screen of 60 Hz, median of the loads: %s"
          % ", ".join("%s %.2f" % (name, statistics.median(load["frames_after_pause"] for load in read)) for name, read in loads.items() if read), flush=True)
    assert all(len(read) == rounds for read in loads.values()), {name: len(read) for name, read in loads.items()}
