"""A dedicated worker reads the resource timings of its own loads on ours as on retail Firefox 162 (F409).

Mozilla's web test ``resource-timing/resource_timing.worker.js`` loads an empty script four ways (``fetch``, XHR, synchronous XHR, ``importScripts``) and asserts, after each,
one ``resource`` entry with ``duration > 0``. Firefox reads time in steps of one millisecond, so a load from a local server that takes less than a step has ``duration`` 0,
on retail Firefox too, and the assertion fails. Three of the four loads are checked inside a promise of the worker, where the failure does not reach the page: the web test
then ends as a timeout and not as a failure. How often a load is that short depends on how fast it is, which no single run can compare: the web test bank counts it. What
this file holds is everything else a page reads there, on ours as on the retail Firefox of the same version, on Linux and on Windows:

* the same four loads answered at once: the entries, what they say, and the step of the worker's clock;
* the same four loads held by the server, so that each takes many steps: ``duration`` is above 0 for every one of them.

Each load is read twice. When the ``PerformanceObserver`` of the worker has delivered its entry: one entry, on retail and on ours, and the same words. And at the
end of the load, where the entry is not always there yet, on retail either (on a Linux runner 3 fetches in 25 read none, and the late entry is in the reading of the
next load): how often each reading comes is compared by the rule of the web test bank (``wpt_bank/judge.py``, ``FREQUENCY_P``).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

from _fission_frames import Sites
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _window_origin import CASES, launch_case, wait_for

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wpt_bank"))
import judge  # noqa: E402

pytestmark = pytest.mark.e2e

CASE = sorted(CASES)[0]

#: Only for a page that never ends; every step of the worker is an event and the whole page takes seconds.
DEADLINE_S = 90.0

#: Rounds of four loads: answered at once, and held by the server for HELD_S each.
ROUNDS = {"at once": 25, "held": 3}
HELD_S = 0.03

#: What each way of loading says it is.
INITIATOR = {"fetch": "fetch", "xhr": "xmlhttprequest", "synchronous xhr": "xmlhttprequest", "importScripts": "other"}

PAGE = """<!doctype html><meta charset=utf-8><title>resource timing in a worker</title><script>
const worker = new Worker("/worker.js");
const done = text => document.documentElement.setAttribute("data-result", text);
worker.onmessage = event => done(event.data);
worker.onerror = event => done(JSON.stringify({failed: String(event.message)}));
</script>"""

WORKER = """const ROUNDS = __ROUNDS__;

/* The one entry of the load that just ended, as the web test of Mozilla reads it. */
function read(step) {
  const entries = performance.getEntries(), entry = entries[0];
  return {duration: entry && entry.duration, shape: {
    step, entries: entries.length,
    performanceEntry: entry instanceof PerformanceEntry, resourceTiming: entry instanceof PerformanceResourceTiming,
    entryType: entry && entry.entryType, initiatorType: entry && entry.initiatorType, nextHopProtocol: entry && entry.nextHopProtocol,
    name: entry && new URL(entry.name).pathname, startTimeAboveZero: !!entry && entry.startTime > 0,
    durationNotBelowZero: !!entry && entry.duration >= 0,
    wholeMilliseconds: !!entry && Number.isInteger(entry.startTime) && Number.isInteger(entry.duration)}};
}

/* Resolves when the observer has delivered the entry of a load of `url`: the event after which the entry is in the list. */
function delivered(url) {
  return new Promise(resolve => {
    const observer = new PerformanceObserver(list => {
      if (list.getEntries().some(entry => new URL(entry.name).pathname === url)) { observer.disconnect(); resolve(); }
    });
    observer.observe({type: "resource"});
  });
}

/* One round: the four loads of the web test, each read alone, at the end of the load and once its entry is delivered. */
async function round(url) {
  const out = [];
  async function load(step, start) {
    performance.clearResourceTimings();
    const entry = delivered(url);
    const atEnd = await start();
    await entry;
    out.push({atEnd, delivered: read(step)});
  }
  await load("fetch", () => fetch(url).then(response => response.blob()).then(() => read("fetch")));
  await load("xhr", () => new Promise(resolve => {
    const xhr = new XMLHttpRequest();
    xhr.onload = () => resolve(read("xhr"));
    xhr.open("GET", url);
    xhr.send();
  }));
  await load("synchronous xhr", () => {
    const xhr = new XMLHttpRequest();
    xhr.open("GET", url, false);
    xhr.send();
    return read("synchronous xhr");
  });
  await load("importScripts", () => {
    importScripts(url);
    return read("importScripts");
  });
  return out;
}

/* The smallest step the clock of the worker takes, of fifty: a longer one can come from the machine, the smallest is the clock. */
function clockStep() {
  let smallest = Infinity;
  for (let i = 0; i < 50; i++) {
    const before = performance.now();
    let after;
    do after = performance.now(); while (after === before);
    smallest = Math.min(smallest, after - before);
  }
  return smallest;
}

(async () => {
  const result = {clockStep: clockStep()};
  for (const [kind, url] of [["at once", "/empty.js"], ["held", "/held.js"]]) {
    const seen = {atEnd: {}, delivered: {}};
    let zero = 0, loads = 0;
    for (let i = 0; i < ROUNDS[kind]; i++) {
      for (const one of await round(url)) {
        loads++;
        if (one.delivered.duration === 0) zero++;
        for (const when of ["atEnd", "delivered"]) {
          if (kind === "held") one[when].shape.durationAboveZero = one[when].duration > 0;
          const key = JSON.stringify(one[when].shape);
          seen[when][key] = (seen[when][key] || 0) + 1;
        }
      }
    }
    const counted = of => Object.keys(of).sort().map(key => ({times: of[key], entry: JSON.parse(key)}));
    result[kind] = {loads, zeroDurations: zero, atEnd: counted(seen.atEnd), delivered: counted(seen.delivered)};
  }
  postMessage(JSON.stringify(result));
})().catch(error => postMessage(JSON.stringify({failed: String(error)})));
"""

RESULT_JS = "document.documentElement.getAttribute('data-result')"


def _retail(executable: str, url: str) -> Dict[str, Any]:
    with RetailSession(executable, CASES[CASE][0]) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        wait_for(driver, lambda: driver.eval(RESULT_JS) is not None, DEADLINE_S)
        said = driver.eval(RESULT_JS)
    return json.loads(said) if said is not None else {"failed": "no end before the guard"}


def _ours(firefox_binary: str, url: str) -> Dict[str, Any]:
    with launch_case(firefox_binary, CASE) as browser:
        page = browser.new_page()
        page.goto(url)
        wait_for(page, lambda: page.get_attribute("html", "data-result") is not None, DEADLINE_S)
        said = page.get_attribute("html", "data-result")
    return json.loads(said) if said is not None else {"failed": "no end before the guard"}


def _control(record: Dict[str, Any]) -> None:
    """The retail reference reads what Mozilla's web test asserts, apart from the duration of a load shorter than a step; if not, this run says nothing about ours."""
    assert "failed" not in record, "BROKEN CONTROL, no finding about ours: retail Firefox did not finish the page: %r" % (record,)
    for kind, rounds in ROUNDS.items():
        read = record[kind]["delivered"]
        assert sum(one["times"] for one in read) == len(INITIATOR) * rounds and all(
            entry["entries"] == 1 and entry["entryType"] == "resource" and entry["performanceEntry"] and entry["resourceTiming"]
            and entry["initiatorType"] == INITIATOR[entry["step"]] and entry["startTimeAboveZero"] and entry.get("durationAboveZero", True)
            for entry in (one["entry"] for one in read)), (
            "BROKEN CONTROL, no finding about ours: retail Firefox does not read one resource entry per load (%s): %r" % (kind, read))


def _compared(record: Dict[str, Any]) -> Dict[str, Any]:
    """Everything that is the same every time: not how many loads were shorter than a step of the clock (their speed), nor what a load reads at its very end."""
    return {"clockStep": record.get("clockStep"), "failed": record.get("failed"), **{kind: record.get(kind, {}).get("delivered") for kind in ROUNDS}}


def _not_as_often(ours: Dict[str, Any], retail: Dict[str, Any]) -> List[str]:
    """The readings at the end of a load that ours and retail do not give as often: each load is made once in each round, and the counts of a reading on the two sides
    are judged as the web test bank judges a page read by how often (``judge.two_sided`` under ``judge.FREQUENCY_P``)."""
    out = []
    for kind, rounds in ROUNDS.items():
        sides = [{json.dumps(one["entry"], sort_keys=True): one["times"] for one in record.get(kind, {}).get("atEnd", [])} for record in (ours, retail)]
        for key in sorted(set(sides[0]) | set(sides[1])):
            mine, theirs = (side.get(key, 0) for side in sides)
            if judge.two_sided(mine, rounds, theirs, rounds) < judge.FREQUENCY_P:
                out.append("%s: ours %d of %d, retail %d of %d: %s" % (kind, mine, rounds, theirs, rounds, key))
    return out


def test_the_resource_timings_of_a_worker_read_as_on_retail(firefox_binary):
    executable = retail_executable()
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        sites.route("A", "/worker.js", WORKER.replace("__ROUNDS__", json.dumps(ROUNDS)), ctype="text/javascript")
        sites.route("A", "/empty.js", "", ctype="text/javascript")
        sites.route("A", "/held.js", "", ctype="text/javascript", delay=HELD_S)
        url = sites.url("A", "/page")
        retail = _retail(executable, url)
        _control(retail)
        ours = _ours(firefox_binary, url)
    for side, record in (("retail", retail), ("ours", ours)):
        print("resource timing in a worker, %s: %s" % (side, json.dumps(record, sort_keys=True)))
    assert _compared(ours) == _compared(retail), "a worker does not read its resource timings as on retail Firefox.\n  retail: %r\n  ours:   %r" % (retail, ours)
    often = _not_as_often(ours, retail)
    assert not often, "at the end of a load a worker does not read its resource entry as often as on retail Firefox:\n  " + "\n  ".join(often)
