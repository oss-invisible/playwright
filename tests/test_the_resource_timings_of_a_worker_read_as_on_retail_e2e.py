"""A dedicated worker reads the resource timings of its own loads on ours as on retail Firefox 162 (F409).

Mozilla's web test ``resource-timing/resource_timing.worker.js`` loads an empty script four ways (``fetch``, XHR, synchronous XHR, ``importScripts``) and asserts, after each,
one ``resource`` entry with ``duration > 0``. Firefox reads time in steps of one millisecond, so a load from a local server that takes less than a step has ``duration`` 0,
on retail Firefox too, and the assertion fails. Three of the four loads are checked inside a promise of the worker, where the failure does not reach the page: the web test
then ends as a timeout and not as a failure. How often a load is that short depends on how fast it is, which no single run can compare: the web test bank counts it. What
this file holds is everything else a page reads there, on ours as on the retail Firefox of the same version, on Linux and on Windows:

* the same four loads answered at once: the entries, what they say, and the step of the worker's clock;
* the same four loads held by the server, so that each takes many steps: ``duration`` is above 0 for every one of them.
"""
from __future__ import annotations

import json
from typing import Any, Dict

import pytest

from _fission_frames import Sites
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _window_origin import CASES, launch_case, wait_for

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

/* One round: the four loads of the web test, each read alone. */
async function round(url) {
  const out = [];
  performance.clearResourceTimings();
  await fetch(url).then(response => response.blob());
  out.push(read("fetch"));
  performance.clearResourceTimings();
  await new Promise(resolve => {
    const xhr = new XMLHttpRequest();
    xhr.onload = () => { out.push(read("xhr")); resolve(); };
    xhr.open("GET", url);
    xhr.send();
  });
  performance.clearResourceTimings();
  const xhr = new XMLHttpRequest();
  xhr.open("GET", url, false);
  xhr.send();
  out.push(read("synchronous xhr"));
  performance.clearResourceTimings();
  importScripts(url);
  out.push(read("importScripts"));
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
    const seen = {};
    let zero = 0, loads = 0;
    for (let i = 0; i < ROUNDS[kind]; i++) {
      for (const one of await round(url)) {
        if (kind === "held") one.shape.durationAboveZero = one.duration > 0;
        loads++;
        if (one.duration === 0) zero++;
        const key = JSON.stringify(one.shape);
        seen[key] = (seen[key] || 0) + 1;
      }
    }
    result[kind] = {loads, zeroDurations: zero, read: Object.keys(seen).sort().map(key => ({times: seen[key], entry: JSON.parse(key)}))};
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
        read = record[kind]["read"]
        assert sum(one["times"] for one in read) == len(INITIATOR) * rounds and all(
            entry["entries"] == 1 and entry["entryType"] == "resource" and entry["performanceEntry"] and entry["resourceTiming"]
            and entry["initiatorType"] == INITIATOR[entry["step"]] and entry["startTimeAboveZero"] and entry.get("durationAboveZero", True)
            for entry in (one["entry"] for one in read)), (
            "BROKEN CONTROL, no finding about ours: retail Firefox does not read one resource entry per load (%s): %r" % (kind, read))


def _compared(record: Dict[str, Any]) -> Dict[str, Any]:
    """Everything but how many loads were shorter than a step of the clock, which is the speed of each load."""
    return {"clockStep": record.get("clockStep"), "failed": record.get("failed"), **{kind: record.get(kind, {}).get("read") for kind in ROUNDS}}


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
