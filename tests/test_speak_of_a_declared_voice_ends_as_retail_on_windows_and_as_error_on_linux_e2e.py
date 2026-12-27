"""``speak()`` of an utterance under the voices a launch declares ends as retail Firefox 162 does on Windows, and ends with ``error`` on Linux (the declared difference of Linux). stock-test: tests/test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux_e2e.py::test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux

The decision (20/12, "``speak()`` stays as it is today"): the request of the page goes to the speech service of the host, as in retail, and the page reads what that service
answers. The source of the expected sequence is the retail capture ``RetailCaptures`` ``captures/speech-voices/20261220`` (``notes/speech-voices.md``, section "speak()"): ``start``,
``boundary`` of the sentence, one ``boundary`` of a word for each word, ``end``. The test types no sequence: it reads retail, in the same run and on the same runner, from the retail
build that ``INVPW_RETAIL_FIREFOX`` names, and compares ours with it; the Windows series of (b) below is read from the capture files.

What is read, on both sides, is the order of the events of one utterance of two words at ``volume = 0``: ``start``, ``end``, ``error`` and ``boundary`` (with its ``name``). The wait is
the final event (``end`` or ``error``), delivered on the same channel as the others, never a time; the only clock is the deadline of 30 s of ``wait_until``.

WHAT EACH RUNNER MEASURES (``OS_NAME``). The retail read on a runner is the retail of THAT runner's system (``_retail_reference.py``: on Linux Mozilla's own Linux 162 build, not
retail Windows). Two things are measured, and each has its own name in the assertions.
(a) THE SAME OUTCOME AS THE STOCK FIREFOX OF THE SAME RUNNER: on Windows ours == retail Windows (the host has the speech service retail uses, SAPI); on Linux ours == retail Linux (no
speech engine for either browser: speech-dispatcher is not installed). Red when the two differ, on either system.
(b) THE DECLARED DIFFERENCE OF A LINUX HOST FROM A REAL WINDOWS, one statement that can be false: on a Linux host ours does not produce the ``start`` event that the retail capture of
Windows has. The capture is read from the files copied byte for byte from RetailCaptures into ``tests/data/retail_speech_voices_20261220`` (provenance and sha256 in its ``SOURCES.md``; the
sha256 is checked, the three launches must agree); no sequence is typed here. Red when ours speaks on Linux (the difference is gone and the declaration has to go). On Windows nothing is
asserted from the capture: the Windows leg reads the live retail every run. Nothing is asserted about what ours gives on Linux besides that: with no engine it can be ``error`` or no event. stock-test: tests/test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux_e2e.py::test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux

A missing retail build is red (``MissingReference``), never a skip.

Where it runs. Part 4 of the jobs ``e2e-network-cells`` (Linux) and ``e2e-network-cells-windows`` of ``.github/workflows/e2e.yml``, on the published engine, and the row ``wrapper.e2e.doh``
of ci/required-suites.json (Linux and Windows, the legs that install retail), on the engine under test of the series' gate.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from _fission_frames import Sites  # noqa: E402
from _retail_reference import RetailDriver, RetailSession, retail_executable  # noqa: E402
from _session_end import EndingPlaywright  # noqa: E402
from _waits import wait_until  # noqa: E402

pytestmark = pytest.mark.e2e

#: THE ONE PLACE where the runner's system decides what is measured: on Windows ours is compared with retail Windows, on Linux with retail Linux (the retail of the runner, both without an engine).
OS_NAME = "windows" if sys.platform == "win32" else "linux"
#: The retail capture of Windows this difference is measured against: three launches of retail Firefox 159.0.1 (BuildID 20261102144711), copied byte for byte from
#: RetailCaptures ``captures/speech-voices/20261220`` L7, with their provenance in ``SOURCES.md`` of the folder. The sha256 is the one of the capture's own ``SOURCES.md``.
CAPTURE_DIR = Path(__file__).resolve().parent / "data" / "retail_speech_voices_20261220"
CAPTURE_SHA256 = {
    "L7-1.json": "112db631cd8eec78e5930fd6a2b9c8be2fd3852f61783f9106e3046b293bc7d0",
    "L7-2.json": "45596a0a3efd675e34a3faff3370d562d84d6c865fe23e8dcea57dac0ae19abd",
    "L7-3.json": "34a0e4d864cd1666bcfae18f4ab661b54dda3189b26fe088908e45325f41aced",
}


def retail_windows_series():
    """The order of the events of one utterance (``default_voice``) in retail Windows, in the form this test reads on a page (``boundary:<name>``). The three launches must agree."""
    series = []
    for name, sha in CAPTURE_SHA256.items():
        raw = (CAPTURE_DIR / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == sha, "the capture file %s is not the one of RetailCaptures" % name
        events = json.loads(raw)["reports"][0]["speak"]["default_voice"]["events"]
        series.append([e["type"] + (":" + e["name"] if e["type"] == "boundary" else "") for e in events if e["utt"] == 0])
    assert series[0] == series[1] == series[2], ("the three launches of the capture give different orders", series)
    return series[0]


SPEAK_JS = r"""
window.__seq = []; window.__done = false;
const u = new SpeechSynthesisUtterance('hello world'); u.volume = 0;
for (const t of ['start', 'end', 'error']) u.addEventListener(t, () => { window.__seq.push(t); if (t !== 'start') window.__done = true; });
u.addEventListener('boundary', e => window.__seq.push('boundary:' + e.name));
speechSynthesis.speak(u);
"""


def test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux(firefox_binary):
    executable = retail_executable()
    with Sites() as sites:
        sites.route("A", "/speak", "<!doctype html><title>speak</title><script>%s</script>" % SPEAK_JS)
        with EndingPlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/speak"))
            assert wait_until(lambda: page.evaluate("() => window.__done"), 30, lambda: page.wait_for_timeout(100)), \
                "the utterance of ours never ended nor failed: %r" % page.evaluate("() => window.__seq")
            ours = page.evaluate("() => window.__seq")
        with RetailSession(executable, 1.0) as session:
            driver = RetailDriver(session)
            driver.goto(sites.url("A", "/speak"))
            assert wait_until(lambda: driver.eval("window.__done"), 30, lambda: driver.wait_for_timeout(100)), \
                "the utterance of retail never ended nor failed: %r" % driver.eval("window.__seq")
            retail = driver.eval("window.__seq")
    if OS_NAME == "windows":
        assert ours == retail, ("ours and retail differ on Windows", ours, retail)
    else:
        assert ours == retail, ("(a) ours and retail Linux (the retail of this runner, the stock Firefox of the same runner) differ", ours, retail)
        windows = retail_windows_series()
        assert "start" in windows, ("the retail capture of Windows has no start event: the declared difference has no source", windows)
        # stock-test: tests/test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux_e2e.py::test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux
        assert "start" not in ours, ("(b) the declared difference from retail Windows is gone: ours speaks on this Linux host (the capture of Windows has start)", ours, windows)
