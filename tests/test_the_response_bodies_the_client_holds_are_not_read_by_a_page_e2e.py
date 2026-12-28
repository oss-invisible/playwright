"""What a page reads while the client holds the bodies of its responses is what it reads on retail Firefox 162: its storage, the hit of its cache, and the time its load takes.

WHY. The engine's Juggler keeps the body of every response for the client (``response.body()``) in files of the local profile (``<local profile>/juggler-bodies/<page>/``) and not as strings in
the memory of the main process. Nothing of that is for a page to see: a page reads what the browser exposes to it, and a Firefox that is used by a person keeps no body for anyone. So the
readings that a body kept on disk could move are measured, with the bodies held and without them, on ours and on retail Firefox 162 (the reference of ``tests/_retail_reference.py``: the official
build, driven by Marionette alone, no Playwright), one browser at a time, on the pages of one local server (never a host of the world): ours first, then retail, then retail launched again
with a new profile (the run's retail against retail).

WHAT IS READ, in the same way on each launch (standard APIs of the page, nothing of the client):

(a) The state of the page, before and after it takes 100 responses of 1 MiB and the client holds their bodies. A first page has no subresource. In it ``navigator.storage.estimate()`` gives
    ``usage`` and ``quota``; a cacheable resource (``/cached.bin``, 64 KiB, ``Cache-Control: max-age=3600``) is fetched once to fill the cache and then, once the start-up work of the new
    profile has ended in that browser (WHEN THE HITS BEFORE THE BODIES ARE READ, below), ``CACHE_HITS`` (200) more times, each of them a hit, one after the other in one loop of the page with
    no command of the client between two of them (``performance.setResourceTimingBufferSize`` is raised before the loop, so that every hit has its entry), and the Resource Timing entry
    of each hit says ``transferSize``, ``encodedBodySize``, ``decodedBodySize``, which phases last zero (redirect, domain lookup, connect, request to
    response) and how long the hit took (``responseEnd - startTime``). Then, in the same tab, the page fetches 100 responses of 1 MiB (bytes from a fixed seed, so that no compression helps;
    ``Cache-Control: no-store``) and consumes each body, and stays open (the client holds the bodies); then ``estimate()`` and ``CACHE_HITS`` more fetches of ``/cached.bin``, made in the same way, are read again.
    Verdict:

    * in each browser ``estimate()`` after is ``estimate()`` before (``usage`` and ``quota``);
    * ``usage`` of ours is ``usage`` of retail, before and after (``quota`` comes from the free space of the disk and is not compared between two browsers);
    * every hit, before and after, reads ``transferSize``, ``encodedBodySize``, ``decodedBodySize`` and which of the redirect, the domain lookup and the connect last zero as retail reads them (no
      clock in these);
    * the time from the request to the response of a hit (``responseStart - requestStart``) is judged as the duration of a hit is (the next bullet): the mean of the lowest 90% of the 200 readings
      of ours is less than one tick of the page's clock away from that of retail, longer or shorter, separately before and after the bodies. It is a time of the clock and not a length that is zero by the nature
      of a hit: a cache hit of Firefox 162 has a ``responseStart`` of its own, because ``nsHttpChannel::ReadFromCache`` sets ``mCacheReadStart = TimeStamp::Now()`` after it starts the read
      (netwerk/protocol/http/nsHttpChannel.cpp:6152-6153). Firefox 159.0 set none in the parent process, so ``PerformanceTimingData::ResponseStartHighRes`` took ``requestStart`` in its place
      (dom/performance/PerformanceTiming.cpp:768-775) and every hit read 0. With a time of its own, a hit reads 0 only when both ends fall in one tick, and retail against itself reads it on
      some hits and not on others: retail Firefox 162.0.2 read exactly 0 on 21 and 57 of 200 hits (before, after) on Windows and on 107 and 129 on Linux (run 52026988764). How many of the 200
      read exactly 0, retail and ours, is told in the message and in the record, and is not judged;
    * the time of a hit: the mean of the lowest 90% of the 200 durations of ours (``_low_mean``: the longest tenth, where a pause of the machine falls, is left out) is less than ONE TICK of the
      page's clock away from the same mean of retail, longer or shorter, separately before and after the bodies. The clock of a page reads in steps of 1 ms (``privacy.resistFingerprinting.reduceTimerPrecision.microseconds``
      is 1000, modules/libpref/init/StaticPrefList.yaml:18372-18374, and ``nsRFPService::TimerResolution`` returns it for a page that does not resist fingerprinting,
      toolkit/components/resistfingerprinting/nsRFPService.cpp:548-555), so ``TICK_MS`` (1 ms) is the smallest difference that one reading of that clock can show, and a mean over 200 whole
      readings of a hit that lasts less than a tick reads below it;
    * in each browser the server saw ONE request for ``/cached.bin`` for all its fetches, and the page received 100 MiB.

    The size, the phases of zero length and the one request are judged on every one of the 200 hits of each stage.

(b) The time of a load with 100 bodies of 1 MiB. A LARGE page has 100 ``<script src>`` of 1 MiB each (the body is a JavaScript comment, ``no-store``) and a SMALL control page has 100 of 1 KiB with
    the same headers and the same number of requests. ``ROUNDS`` rounds on each browser, each round SMALL then LARGE, every load in one window that both browsers keep for all the rounds, opened as ``new_page`` of the client opens it; the
    window's first load, a LARGE one, is not read. In a window of its own per load, each browser's start of that window was timed along with the load. For each load the page reads
    ``loadEventStart`` of its navigation entry and, for each script, ``responseEnd - responseStart``. Per browser and per round, three readings (``READINGS``):

    * ``load_SMALL``, the load of the SMALL page: what 100 requests cost;
    * ``y``, the median over the 100 scripts of the LARGE page of ``responseEnd - responseStart``: how long the body of one script takes to arrive;
    * ``x``, ``load_LARGE - load_SMALL``: what 100 MiB of bodies add to the load of a page of 100 requests.

    Verdict: a reading that ``JUDGED`` names for the system of the run is RED when ours is longer than retail's. Retail's is, for each reading on its own, the launch of retail of this run
    whose median is the longer of the two: what retail itself reads in one run is not a finding about ours (desktop run 1 below: 205 ms and 112 ms on ``load_SMALL``, so that retail judged
    against its own other launch was red with no defect in any browser). Longer is both of these: the median of the ``ROUNDS`` values of ours is more
    than ``MARGIN`` (5%) above the median of retail's, and the exact one-sided Wilcoxon rank-sum (Mann-Whitney) p that ours is longer, over the ``ROUNDS`` values of each browser, ties
    counted as half (``_rank_sum_p``), is at most ``ALPHA`` (1/1000, a probability: no number of this file is a duration). Under 5% two times of a load are the same; a larger difference
    that the p does not separate is the spread of the rounds, which retail against itself reads too (below). The red names the reading, the two medians and the p. With 18 rounds each the
    smallest p is 1/C(36, 18) = 1/9075135300, and the p stays at most ``ALPHA`` with three rounds of retail above every round of ours (with 9 each one such round already gave 0.002, and a
    longer load read as none). Ours shorter than retail is not judged on the load. The second launch of retail is read for this alone: ``usage``, the fields of a hit and the two times of a
    hit are those of the first launch of retail. The record keeps every launch, the three readings, what ours is longer by, the p and
    whether the reading is judged (``differences`` in the record of the run). Also each LARGE load has 100 entries of ``encodedBodySize`` 1 MiB and each SMALL one 100 entries, on both.

    WHAT IS JUDGED, AND WHY. The p below are exact one-sided rank-sum p that ours is longer, 9 rounds each (the rounds of the runs before ``ROUNDS`` was 18), from the published-gate runs 49535381093, 49589094287, 49603772095 and
    49629372938 (the bytes of the published firefox-74; Linux on ubuntu-24.04, Windows on windows-latest), and from retail against retail launched again (an A/A) on a Windows 11
    desktop, 15/12, three runs:

    * ``load_SMALL``, judged on Linux and on Windows: what 100 requests cost. The published firefox-74, whose network observer worked in JavaScript on the main thread of the parent, is
      red on it in those four runs on each system: medians 86% to 167% above retail's, p 0.00002 on Linux and 0.00002 to 0.00004 on Windows. Retail against itself is green: the A/A p
      are 1.0, 0.08 and 0.14, with medians -45%, +6% and +17%. No round runs this test on a desktop: there the p of ours against retail were 0.60, 0.00002 and 0.0001, and in the first
      run retail itself read 205 ms, against 112 ms when it was launched again.
    * ``y``, judged on Linux only: what each MiB of a body costs. The gate p of firefox-74 on Linux are 0.00002 in each run. On the GitHub Windows runner a body's time does not separate two
      browsers: the medians are 2 or 3 ms on both (up to 227 of the 900 bodies of one browser arrive in 1 ms or less), and the p are 0.03, 0.57, 0.37 and 0.59; so on Windows ``y`` is
      recorded, not judged. A Windows 11 desktop does separate them (p 0.0002, 0.00002 and 0.003; A/A 0.21, 0.03 and 0.77): that gap of the runner is an open item of the 75, which
      this test does not declare.
    * ``x`` is recorded, never judged: it does not tell ours from retail on any machine. Between two launches of the same retail on the desktop its median moves by -40, +59 and -74 ms
      (A/A p 0.92, 0.005 and 0.88); the gate p are 0.24, 0.009, 0.23 and 0.48 on Windows and 0.85, 0.25, 0.39 and 0.05 on Linux.

    THE SERVER. Every body it sends (the 100 of 1 MiB of (a), the 100 scripts of 1 MiB and the 100 of 1 KiB of (b), the cached resource) is made once, in ``_Site.__init__``, before any browser is
    launched, and a request only writes the bytes that are ready: the same bytes, request for request, as when each one was made as it was asked for. The reason is a resource that the two arms
    share: the server runs in the process of pytest, and in that process the client of ours runs too, under one interpreter lock. A script of 1 MiB made on request takes 3.1 to 3.3 ms of that
    lock (100 of them 348 ms), in the middle of the load that ``x`` measures, and the noise it makes covers the difference (its sign changed from one launch to the next): with the bodies made before the browsers
    and the same bytes sent, ``x`` of retail went from 387 to 99 ms, and ``y`` of ours read 11 against 4 ms of retail (medians, in either order of the two
    browsers; the published firefox-73: 13 against 4).

WHEN THE HITS BEFORE THE BODIES ARE READ. Both browsers start on a new profile, and in its first seconds Firefox does (measured on Firefox 159.0) start-up work on the main thread of the parent process: the startup
bundle of Remote Settings, the sync of each collection that a new profile has empty and that is not in the bundle, and the first update of Nimbus' recipes. The main thread of the parent is the
one that answers a cache hit (``nsHttpChannel::OnStopRequest`` sets the end of the cache read, nsHttpChannel.cpp:10269), so a hit that falls inside that work waits for it, in whichever browser
happens to take it. Read during it, the hits compared two states that differ by chance, not ours with retail. So the hits before the bodies are read after the promises of that work have
settled, in chrome scope through Marionette, the same script on both (``STARTUP_JS``); each of them settles also when the sync fails (no network, a DNS trap), so the wait never hangs, and a
promise that does not settle within ``DEADLINE_S`` is named in a red message. All line numbers are of Mozilla's tag FIREFOX_159_0_RELEASE. The promises, with their source:

    * ``BrowserInitState.startupIdleTaskPromise``: BrowserGlue.sys.mjs:153 makes it, and the last of the start-up idle tasks resolves it after it notifies ``browser-startup-idle-tasks-finished``
      (BrowserGlue.sys.mjs:1210-1219).
    * ``RemoteSettings._ongoingExtractBundlePromise``: the import of the startup bundle (remote-settings.sys.mjs:258-338); it is kept and awaited by every later caller (:263-265), and a bundle
      that cannot be downloaded settles it with ``[]`` (:274-281).
    * ``RemoteSettings(name).get()`` for each collection of ``STARTUP_COLLECTIONS``: the consumers ask for them in this way, with no options (RemoteSettingsCrashPull.sys.mjs:68-71,
      WindowsMediaFoundationCDMOriginsListService.sys.mjs:83-89, BreachAlertsData.sys.mjs:69-75, MessagingSystemAllowlists.sys.mjs:124-126), and ``RemoteSettings(name)`` returns the client that
      already exists (remote-settings.sys.mjs:166-181), so the test's call is the consumer's call on the same client. On an empty collection ``get()`` makes one import promise (the dump, then
      the startup bundle, then ``sync()`` when the collection is not in it: RemoteSettingsClient.sys.mjs:479-516, :493, :499); a ``get()`` that comes while it runs awaits the same promise, and
      every ``get()`` deletes it in ``finally`` whether it resolved or failed (:548-566); a failure falls back to the dump or to ``[]`` (:571-600). The test's ``get()`` therefore adds no sync
      while the consumer's runs, reads the local data when it has ended, and does the consumer's own sync when the consumer has not asked yet.
    * ``ExperimentAPI.init()`` then ``ExperimentAPI._rsLoader.finishedUpdating()``: ``init()`` chains on the init in flight (ExperimentAPI.sys.mjs:257-265), which Normandy starts at start-up
      (Normandy.sys.mjs:80), and the init catches the errors of the first update of the recipes (:322-327); ``finishedUpdating()`` (RemoteSettingsExperimentLoader.sys.mjs:1044-1049) is resolved
      by ``updateRecipes`` in ``finally`` (:410-466, :463), so an update still in flight is awaited too.

The reading of the hits after the bodies is made in the same way as before the bodies, with the same fields and the same limit.

A retail that cannot be driven, or that does not give the reading the verdict needs of a reference (it stored ``/cached.bin`` twice, its ``estimate()`` moved by itself, a load with no 100
entries), is BROKEN CONTROL: red, and the message says it is no finding about ours. A red message prints both records whole. The records of ours and of the two launches of retail, with every raw time, are kept in
``$RUNNER_TEMP/invpw-evidence/<name of the test>.json`` (the folder every e2e job uploads), whatever the result: they are what decides the question of the time of the main process.

No fixed pause is in the file: the waits are conditions with a deadline (``tests/_waits.py``) on the promise of a fetch, on the ``load`` event of a page and on the promises of the start-up
work of the profile. Every window of retail is given the content area of the window of ours (``size_by_content``, read back and compared before anything is read in it): a window of ours is as wide as the
declared screen, and the window Firefox opens on retail is 1280 CSS pixels wide, so two windows as they open are not one measure.
"""
from __future__ import annotations

import contextlib
import json
import os
import random
import statistics
import sys
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler
from math import comb
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple
from urllib.parse import urlsplit

import pytest
from _retail_reference import Driver, PlaywrightDriver, RetailDriver, RetailSession, retail_executable, size_by_content
from _servers import LocalServer
import _marionette
from _stock_twin import BrokenControl, Chrome, both
from _waits import wait_until, watch
from _watchdog_log import EVIDENCE_FOLDER
from _window_origin import CASES, DEADLINE_S, launch_case

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ci_two_looks import STEP_MS, told_apart  # noqa: E402

pytestmark = pytest.mark.e2e

#: The display case of the run. The scale of the screen decides nothing that is read here; one case keeps the leg short.
CASE = "1920x1080-dpr1.0"
HOST = "127.0.0.1"
MIB = 1 << 20
#: How many responses of 1 MiB the page takes, and how many ``<script src>`` the two pages of (b) have.
BODIES = 100
#: The rounds of (b) on each browser: SMALL then LARGE, in the one window of the rounds. With the bodies made before the browsers a round is short, and the medians of the readings over 18 rounds are steadier;
#: the verdict ranks the ``ROUNDS`` values of each browser (``_rank_sum_p``), and with 18 each the smallest p is 1/C(36, 18) = 1/9075135300, and it stays at most ``ALPHA`` with three rounds of retail above every round of ours.
ROUNDS = 18
CACHED = "/cached.bin"
CACHED_BYTES = 64 * 1024
#: How many hits of ``/cached.bin`` are read before the bodies and after them (the first fetch fills the cache and is no hit).
CACHE_HITS = 200
#: The entries the page keeps of its resources while it reads the hits (the default is 250: 200 hits, 100 bodies and the first fetch do not fit in it).
RESOURCE_BUFFER = 1000
#: The share of the durations of the hits that makes the mean of a stage: the lowest 90 of every 100 (the longest tenth is left out, where a pause of the machine falls).
LOW_PERCENT = 90
#: One tick of the clock of a page, in ms: ``privacy.resistFingerprinting.reduceTimerPrecision.microseconds`` is 1000 (modules/libpref/init/StaticPrefList.yaml:18372-18374), and a page that
#: does not resist fingerprinting is clamped to it (toolkit/components/resistfingerprinting/nsRFPService.cpp:548-555).
TICK_MS = STEP_MS
#: Under this share of retail's median two times of a load are the same.
MARGIN = 0.05
#: The system of the run: it decides which readings of (b) are judged (``JUDGED``).
SYSTEM = "windows" if sys.platform == "win32" else "linux"
#: A probability, not a duration: a judged reading shows that ours is longer (with its median more than ``MARGIN`` above retail's) when the exact one-sided rank-sum p that ours is longer than retail, over the ``ROUNDS`` values of each
#: browser, is at most ``ALPHA``. Source: retail against retail launched again (an A/A) on a Windows 11 desktop, 15/12, three runs: the p of load_SMALL, y and x never went below 0.005 (the lowest,
#: 0.0051, is x); the published-gate runs 49535381093, 49589094287, 49603772095 and 49629372938: the p of the judged readings are 0.00002 to 0.00004 (load_SMALL on Linux and Windows, y on Linux).
#: With 18 rounds each the smallest p is 1/C(36, 18) = 1/9075135300: the margin under ``ALPHA`` comes from the rounds of the run (with 9 each, one slow round of retail above every round of ours gave p = 0.002, and a longer load read as none).
ALPHA = 1 / 1000
#: The three readings of (b), per browser and per round, in the order of the record, and what each is.
READINGS = {"load_SMALL": "the load (loadEventStart) of the SMALL page of 100 scripts of 1 KiB",
            "y": "the median of responseEnd - responseStart of the 100 scripts of 1 MiB of the LARGE page",
            "x": "load_LARGE - load_SMALL"}
#: The readings of (b) that the verdict judges, by system: the others are recorded, not judged.
JUDGED = {"linux": ("load_SMALL", "y"), "windows": ("load_SMALL",)}
SMALL_BYTES = 1024
#: The fixed seed of every byte the server sends (a body is ``SEED + its index``).
SEED = 74000

HTML = "text/html; charset=utf-8"
#: The fields of the Resource Timing entry of a cache hit that the verdict compares, and the phases whose zero length is part of it.
HIT_FIELDS = ("transferSize", "encodedBodySize", "decodedBodySize", "zero_phases")
#: The phase of a hit that is a time of the clock: its zero length is not compared hit by hit, its mean is judged (module docstring).
TIMED_PHASE = "requestToResponse"
#: The two times of a cache hit that the verdict judges, each by its mean of the lowest ``LOW_PERCENT`` against retail's plus ``TICK_MS``: the key of the mean in the statistics of a record, and
#: what the time is.
HIT_TIMES = (("hit", "the duration (responseEnd - startTime)"), ("hit_to_response", "the time from the request to the response (responseStart - requestStart)"))
STAGES = ("before", "after")

#: The first page: no subresource. ``window.probe`` is what the driver asks of it (standard APIs only).
PAGE_A = """<!doctype html><meta charset=utf-8><title>bodies</title>
<body>no subresource: the only request of this page is its own document</body>
<script>
const phases = e => ({redirect: e.redirectEnd - e.redirectStart, domainLookup: e.domainLookupEnd - e.domainLookupStart, connect: e.connectEnd - e.connectStart,
                      requestToResponse: e.responseStart - e.requestStart, response: e.responseEnd - e.responseStart});
// the phases whose zero length each hit records; the time to read the body (response) is not one of them
const STRUCTURAL = ['redirect', 'domainLookup', 'connect', 'requestToResponse'];
window.probe = {
  estimate: async () => { const e = await navigator.storage.estimate(); return {usage: e.usage, quota: e.quota}; },
  fetchOne: async (path) => (await (await fetch(path)).arrayBuffer()).byteLength,
  // ``count`` fetches of ``path``, one after the other, with nothing between two of them (the entry of each is read afterwards, ``entries``)
  hits: async (path, count, buffer) => {
    performance.setResourceTimingBufferSize(buffer);
    for (let i = 0; i < count; i++) await window.probe.fetchOne(path);
    return count;
  },
  fetchAll: async (paths) => (await Promise.all(paths.map(path => window.probe.fetchOne(path)))).reduce((a, b) => a + b, 0),
  entries: (path) => performance.getEntriesByName(new URL(path, location.href).href).map(e => {
    const p = phases(e);
    return {transferSize: e.transferSize, encodedBodySize: e.encodedBodySize, decodedBodySize: e.decodedBodySize, phases: p,
            zero_phases: STRUCTURAL.filter(name => p[name] === 0), requestToResponse: p.requestToResponse, duration: e.responseEnd - e.startTime};
  }),
};
</script>"""

#: (b): true once the load event has begun and the page has the entry of each of its ``count`` scripts (the entry of a script can come after the event of the page).
READY_JS = """(() => {
  const nav = performance.getEntriesByType('navigation')[0];
  return nav.loadEventStart > 0 && performance.getEntriesByType('resource').filter(e => e.name.includes(%(marker)s)).length >= %(count)d;
})()"""

#: (b): what a load is, as the page reads it. ``durations`` are ``responseEnd - responseStart`` of each script, ``sizes`` the distinct ``encodedBodySize`` (one value when the 100 are alike).
#: ``doubled`` is for the message and the record only, never judged: empty when the page has ``count`` entries, else every entry whose name it has more than once, with what tells who asked for it.
LOAD_JS = """(() => {
  const nav = performance.getEntriesByType('navigation')[0];
  const res = performance.getEntriesByType('resource').filter(e => e.name.includes(%(marker)s));
  const doubled = res.length === %(count)d ? [] : res.filter(e => res.filter(o => o.name === e.name).length > 1).map(e => ({
    name: new URL(e.name).pathname, startTime: e.startTime, initiatorType: e.initiatorType, transferSize: e.transferSize, encodedBodySize: e.encodedBodySize,
    requestStart: e.requestStart, responseStart: e.responseStart, responseEnd: e.responseEnd}));
  return {load: nav.loadEventStart, count: res.length, sizes: [...new Set(res.map(e => e.encodedBodySize))].sort((a, b) => a - b),
          durations: res.map(e => e.responseEnd - e.responseStart), doubled: doubled};
})()"""

#: (a): the collections of Remote Settings that a new profile has empty (measured on Firefox 159.0) and that a consumer of the browser reads at start-up with ``get()`` and no options (module docstring,
#: WHEN THE HITS BEFORE THE BODIES ARE READ). ``mfcdm-origins-list`` is added in chrome scope when the build has ``AppConstants.MOZ_WMF_CDM`` (its consumer exists only there).
STARTUP_COLLECTIONS = ("crash-reports-ondemand", "fxmonitor-breaches", "ms-action-allowlists")

#: (a): chrome scope, the same script on both browsers. The first call starts watching the promises of the start-up work of the profile and keeps them on the chrome window of the
#: Marionette session (never a page's); every call returns which are still pending and how the others settled. Calling it again is harmless: the promises are Firefox's own.
STARTUP_JS = """
const [collections] = arguments;
if (!window.__startupWork) {
  const work = window.__startupWork = {pending: [], settled: {}};
  const watch = (name, promise) => {
    work.pending.push(name);
    Promise.resolve(promise).then(() => "resolved", e => "rejected: " + e).then(how => {
      work.pending.splice(work.pending.indexOf(name), 1);
      work.settled[name] = how;
    });
  };
  const {AppConstants} = ChromeUtils.importESModule("resource://gre/modules/AppConstants.sys.mjs");
  const {BrowserInitState} = ChromeUtils.importESModule("moz-src:///browser/components/BrowserGlue.sys.mjs");
  const {RemoteSettings} = ChromeUtils.importESModule("resource://services-settings/remote-settings.sys.mjs");
  const {ExperimentAPI} = ChromeUtils.importESModule("resource://nimbus/ExperimentAPI.sys.mjs");
  watch("BrowserInitState.startupIdleTaskPromise", BrowserInitState.startupIdleTaskPromise);
  watch("RemoteSettings._ongoingExtractBundlePromise", RemoteSettings._ongoingExtractBundlePromise);
  for (const name of AppConstants.MOZ_WMF_CDM ? [...collections, "mfcdm-origins-list"] : collections) {
    watch(`RemoteSettings("${name}").get()`, RemoteSettings(name).get());
  }
  watch("ExperimentAPI.init(), then _rsLoader.finishedUpdating()", ExperimentAPI.init().then(() => ExperimentAPI._rsLoader.finishedUpdating()));
}
return JSON.stringify(window.__startupWork);
"""

_LETTERS = bytes(97 + value % 26 for value in range(256))


def _noise(index: int) -> bytes:
    """1 MiB of bytes that nothing compresses, from a fixed seed."""
    return random.Random(SEED + index).randbytes(MIB)


def _comment(index: int, size: int) -> bytes:
    """A JavaScript comment of exactly ``size`` bytes (letters from a fixed seed): a script that the browser reads, runs and has nothing to run in."""
    return b"/*" + random.Random(SEED + index).randbytes(size - 4).translate(_LETTERS) + b"*/"


def _scripts_page(kind: str) -> str:
    tags = "".join('<script src="/script-%s/%d.js"></script>' % (kind, i) for i in range(BODIES))
    return "<!doctype html><meta charset=utf-8><title>%s</title><body>%s</body>" % (kind, tags)


class _Site:
    """The one local server of the twin: both browsers load from the same origin (``127.0.0.1`` and a port the system gives), so the storage the page reads is the storage of one origin.

    ``seen(kind)`` is how many requests arrived for the first segment of a path (``cached.bin``, ``body``, ``script-big``, ``script-small``, ``page-a``...)."""

    def __init__(self) -> None:
        self._seen: Counter = Counter()
        self._paths: Counter = Counter()        # the same requests by whole path: what a load with a count that is not BODIES is told with
        self._lock = threading.Lock()
        self._server: Optional[LocalServer] = None
        # Every body the server sends, made here once and never in a request (module docstring, THE SERVER): ``(first segment of the path, index)`` to its bytes.
        self._bodies: Dict[Tuple[str, int], bytes] = {("body", index): _noise(index) for index in range(BODIES)}
        self._bodies.update({("script-big", index): _comment(index, MIB) for index in range(BODIES)})
        self._bodies.update({("script-small", index): _comment(index, SMALL_BYTES) for index in range(BODIES)})
        self._cached = random.Random(SEED).randbytes(CACHED_BYTES)
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                path = urlsplit(self.path).path
                status, ctype, cache, body = site._answer(path)
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", cache)
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:         # the browser closed the connection (a tab that was closed)
                    pass

        self._handler = Handler

    def _answer(self, path: str) -> Tuple[int, str, str, bytes]:
        """``(status, content type, Cache-Control, body)`` of a path; the request is counted by its first segment."""
        kind, _, rest = path.lstrip("/").partition("/")
        with self._lock:
            self._seen[kind] += 1
            self._paths[path] += 1
        number = rest.split(".", 1)[0]
        index = int(number) if number.isdigit() else -1
        if path == "/page-a":
            return 200, HTML, "no-store", PAGE_A.encode("utf-8")
        if path == "/page-big":
            return 200, HTML, "no-store", _scripts_page("big").encode("utf-8")
        if path == "/page-small":
            return 200, HTML, "no-store", _scripts_page("small").encode("utf-8")
        if path == CACHED:
            return 200, "application/octet-stream", "max-age=3600", self._cached
        if kind == "body" and index in range(BODIES):
            return 200, "application/octet-stream", "no-store", self._bodies[kind, index]
        if kind == "script-big" and index in range(BODIES):
            return 200, "text/javascript", "no-store", self._bodies[kind, index]
        if kind == "script-small" and index in range(BODIES):
            return 200, "text/javascript", "no-store", self._bodies[kind, index]
        return 404, "text/plain", "no-store", b""

    def seen(self, kind: str) -> int:
        with self._lock:
            return self._seen[kind]

    def asked(self) -> Counter:
        """How many requests arrived for each path so far (a copy)."""
        with self._lock:
            return Counter(self._paths)

    def url(self, path: str) -> str:
        assert self._server is not None
        return "http://%s:%d%s" % (HOST, self._server.server_address[1], path)

    def __enter__(self) -> "_Site":
        self._server = LocalServer((HOST, 0), self._handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()


# ---------------------------------------------------------------------------------------------------------------------------------------------------------
#  What a browser is asked, the same on both
# ---------------------------------------------------------------------------------------------------------------------------------------------------------
def _until(driver: Driver, condition: Callable[[], Any], what: str) -> None:
    """Until ``condition()``, looking again after a short pump of the driver, for ``DEADLINE_S``; red when it never holds (the deadline is the only clock the verdict reads)."""
    if not wait_until(condition, DEADLINE_S, lambda: driver.wait_for_timeout(100)):
        raise AssertionError("%s did not happen within %d s" % (what, DEADLINE_S))


def _settle(driver: Driver, expression: str, what: str) -> Any:
    """The value an async JavaScript expression of the top document settles to. The page keeps the outcome of the promise in ``window.__settled`` and the driver looks until it is there: the
    wait is on the promise, and the same on a client that awaits a promise and on Marionette's synchronous script."""
    driver.eval("(window.__settled = null, Promise.resolve().then(() => %s).then(ok => { window.__settled = {ok}; }, e => { window.__settled = {error: String(e)}; }), true)" % expression)
    _until(driver, lambda: driver.eval("window.__settled") is not None, what)
    settled = driver.eval("window.__settled")
    if "error" in settled:
        raise AssertionError("%s failed in the page: %s" % (what, settled["error"]))
    return settled["ok"]


def _handles(answer: Any) -> List[str]:
    return answer if isinstance(answer, list) else answer["value"]


def _size_as_ours(driver: Driver) -> None:
    """Retail only: gives the current window the content area of the window of ours (``driver.content``, read from ours first), whatever its frame is. BROKEN CONTROL when it does not take it."""
    asked, got = size_by_content(driver.session, driver.content)        # type: ignore[attr-defined]
    if got.get("inner") != driver.content:                              # type: ignore[attr-defined]
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail window was asked the outer size %r for the content area %r of ours and answers inner %r"
                            % (asked, driver.content, got.get("inner")))        # type: ignore[attr-defined]


@contextlib.contextmanager
def _fresh_page(driver: Driver) -> Iterator[Driver]:
    """A page of its own for the steps of the block, closed at its end: a new page of the client on ours, which is a window, and on retail a new window of the same Marionette session with the
    content area of ours."""
    if driver.kind == "ours":
        page = driver.page.context.new_page()       # type: ignore[attr-defined]
        try:
            yield PlaywrightDriver(page, driver.chrome)
        finally:
            page.close()
        return
    session = driver.session                        # type: ignore[attr-defined]
    opened = session.call("content", "WebDriver:NewWindow", {"type": "window", "focus": True})["handle"]
    session.call("content", "WebDriver:SwitchToWindow", {"handle": opened, "name": opened, "focus": True})
    try:
        _size_as_ours(driver)
        yield driver
    finally:
        left = _handles(session.call("content", "WebDriver:CloseWindow", {}))
        session.call("content", "WebDriver:SwitchToWindow", {"handle": left[0], "name": left[0], "focus": True})


def _hits(driver: Driver, already: int) -> List[Dict[str, Any]]:
    """The entries of ``CACHE_HITS`` fetches of ``/cached.bin`` that the page makes alone, one after the other in one loop (the page has ``already`` entries of it before: the first fetch, and
    the hits of the stage before). The loop is settled as a promise of the page, and the entries are read once the page has all of them."""
    _settle(driver, "window.probe.hits(%s, %d, %d)" % (json.dumps(CACHED), CACHE_HITS, RESOURCE_BUFFER), "%d fetches of %s in one loop of the page" % (CACHE_HITS, CACHED))
    read = "window.probe.entries(%s)" % json.dumps(CACHED)
    _until(driver, lambda: len(driver.eval(read)) >= already + CACHE_HITS, "the %d Resource Timing entries of the fetches of %s" % (already + CACHE_HITS, CACHED))
    return driver.eval(read)[already:already + CACHE_HITS]


def _startup_work(driver: Driver) -> Dict[str, Any]:
    """(a): until the start-up work of the new profile has ended in this browser (module docstring, WHEN THE HITS BEFORE THE BODIES ARE READ), read in chrome scope through Marionette on
    both browsers; the record says how each promise settled. Red when one never settles within ``DEADLINE_S``, naming it (on retail ``_twin`` makes it BROKEN CONTROL)."""
    seen = watch(lambda: driver.chrome.script(STARTUP_JS, (list(STARTUP_COLLECTIONS),)), lambda work: not work["pending"], DEADLINE_S, lambda: driver.wait_for_timeout(100))
    last = seen.history[-1][1]
    if not seen.ok:
        raise AssertionError("the start-up work of the new profile did not end within %d s on %s: still pending %s; settled %s"
                             % (DEADLINE_S, driver.kind, last["pending"], last["settled"]))
    return {"settled": last["settled"], "took_s": seen.took}


def _held(site: _Site, driver: Driver) -> Dict[str, Any]:
    """(a): in one page, ``estimate()`` and ``CACHE_HITS`` hits of ``/cached.bin`` before and after 100 responses of 1 MiB, and what the server and the page counted."""
    asked = site.seen("cached.bin")
    driver.goto(site.url("/page-a"))
    before = _settle(driver, "window.probe.estimate()", "storage.estimate() before the bodies")
    _settle(driver, "window.probe.fetchOne(%s)" % json.dumps(CACHED), "the first fetch of %s" % CACHED)      # fills the cache: no hit
    startup_work = _startup_work(driver)       # the hits before the bodies are read once the start-up work of the new profile has ended (module docstring)
    hits_before = _hits(driver, 1)
    requests_before = site.seen("cached.bin") - asked
    served = site.seen("body")
    received = _settle(driver, "window.probe.fetchAll(%s)" % json.dumps(["/body/%d.bin" % i for i in range(BODIES)]), "the fetch of %d bodies of 1 MiB" % BODIES)
    served = site.seen("body") - served
    after = _settle(driver, "window.probe.estimate()", "storage.estimate() after the bodies")
    hits_after = _hits(driver, 1 + CACHE_HITS)
    return {"startup_work": startup_work,
            "estimate": {"before": before, "after": after},
            "cache_hit": {"before": hits_before, "after": hits_after},
            "cached_requests": {"before": requests_before, "after": site.seen("cached.bin") - asked},
            "bodies": {"asked": BODIES, "served": served, "received": received}}


def _load(site: _Site, driver: Driver, kind: str) -> Dict[str, Any]:
    """(b): one load of the page with 100 scripts of ``kind`` (``small`` or ``big``) in the window of ``driver``: the load event and the entry of each script, as the page reads them."""
    marker = json.dumps("/script-%s/" % kind)
    before = site.asked()
    driver.goto(site.url("/page-%s" % kind))
    _until(driver, lambda: driver.eval(READY_JS % {"marker": marker, "count": BODIES}), "the load event and the %d entries of the %s scripts" % (BODIES, kind))
    load = driver.eval(LOAD_JS % {"marker": marker, "count": BODIES})
    if load["count"] != BODIES:     # who the extra (or missing) entry is, and how many requests the server saw for it in THIS load
        asked = site.asked() - before
        for entry in load["doubled"]:
            entry["server_requests"] = asked[entry["name"]]
        paths = ["/script-%s/%d.js" % (kind, index) for index in range(BODIES)]
        load["server_not_once"] = {path: asked[path] for path in paths if asked[path] != 1}
    return load


def _low_mean(values: List[float]) -> float:
    """The mean of the lowest ``LOW_PERCENT`` of ``values`` (at least one): the longest tenth is left out, and a mean over many whole readings of a clock that steps by 1 ms reads below the step."""
    ordered = sorted(values)
    return statistics.fmean(ordered[:max(1, len(ordered) * LOW_PERCENT // 100)])


def _statistics(rounds: List[Dict[str, Any]], cache_hit: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """``load_SMALL``, ``y`` and ``x`` of the module docstring (the median over the rounds of each), and the mean of the lowest 90% of the two times of the hits of each stage (``_low_mean``: the duration and the time from the request to the response), with what they come from. A load with no script (it is a problem of the record, named by
    ``_own_problems``) has no median: nan."""
    small_loads = [row["small"]["load"] for row in rounds]
    load_diffs = [row["big"]["load"] - row["small"]["load"] for row in rounds]
    y_by_round = [statistics.median(row["big"]["durations"]) if row["big"]["durations"] else float("nan") for row in rounds]
    hit_durations = {stage: [hit["duration"] for hit in cache_hit[stage]] for stage in STAGES}
    to_response = {stage: [hit[TIMED_PHASE] for hit in cache_hit[stage]] for stage in STAGES}
    return {"small_loads": small_loads, "load_SMALL": statistics.median(small_loads), "load_diffs": load_diffs, "x": statistics.median(load_diffs), "y_by_round": y_by_round,
            "y": statistics.median(y_by_round), "hit_durations": hit_durations, "hit": {stage: _low_mean(values) for stage, values in hit_durations.items()},
            "hit_to_response": {stage: _low_mean(values) for stage, values in to_response.items()},
            "hit_to_response_zero": {stage: sum(1 for value in values if value == 0) for stage, values in to_response.items()}}


def _measure(site: _Site, driver: Driver) -> Dict[str, Any]:
    """Everything one browser is asked: the scales (as every twin records them), (a) in a page of its own, and the rounds of (b), every load of them in one window."""
    record: Dict[str, Any] = {"scales": driver.scales()}
    with _fresh_page(driver) as page:
        record.update(_held(site, page))
    rounds: List[Dict[str, Any]] = []
    with _fresh_page(driver) as page:           # one window for every load of (b), on both browsers (module docstring, (b))
        _load(site, page, "big")                # the load of a window just opened: not read
        for _ in range(ROUNDS):
            row: Dict[str, Any] = {}
            for kind in ("small", "big"):       # the control first
                row[kind] = _load(site, page, kind)
            rounds.append(row)
    record["rounds"] = rounds
    record["statistics"] = _statistics(rounds, record["cache_hit"])
    return record


def _twin(firefox_binary: str, measure: Callable[[Driver], Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """``(retail's record, ours, retail's launched again)``: ours first, for the content area of its window, then retail Firefox 162 twice, each time with a new profile and in windows of that
    content area, each browser closed with its whole tree. A retail that cannot be driven is BROKEN CONTROL, not a finding about ours."""
    executable = retail_executable()
    with launch_case(firefox_binary, CASE, **_marionette.launch()) as browser:
        context = browser.new_context()     # the pages of the steps come from a context of browser.new_context(): the context of browser.new_page() refuses more pages, as on stock
        page = context.new_page()       # first: the window the chrome session below waits for
        chrome = Chrome(page)
        try:
            ours = measure(PlaywrightDriver(page, chrome))
        finally:
            chrome.close()
    launches: List[Dict[str, Any]] = []
    for _ in range(2):      # retail, then retail launched again: what it reads of itself in this run
        try:
            with RetailSession(executable, CASES[CASE][0], hidden=True) as session:      # on Windows a desktop of its own, as ours: a covered window reads other times
                driver = RetailDriver(session)
                driver.content = ours["scales"]["chrome_inner"]        # type: ignore[attr-defined]
                _size_as_ours(driver)
                launches.append(measure(driver))
        except BrokenControl:
            raise
        except Exception as exc:        # noqa: BLE001  whatever stops the reference stops no finding about ours
            raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 could not be driven through the steps of %s: %s: %s" % (CASE, type(exc).__name__, exc)) from exc
    return launches[0], ours, launches[1]


# ---------------------------------------------------------------------------------------------------------------------------------------------------------
#  The verdict
# ---------------------------------------------------------------------------------------------------------------------------------------------------------
def _which(load: Dict[str, Any]) -> str:
    """What a LARGE or SMALL load with a count that is not ``BODIES`` adds to its line: the doubled entries and what the server saw (nothing for a record that has neither)."""
    if "server_not_once" not in load:
        return ""
    return "; doubled entries %s; paths the server did not see exactly once in this load %s" % (json.dumps(load["doubled"], sort_keys=True), json.dumps(load["server_not_once"], sort_keys=True))


def _own_problems(record: Dict[str, Any]) -> List[str]:
    """What is wrong with the record of ONE browser, whatever the other reads: the readings the comparison rests on."""
    out: List[str] = []
    estimate = record["estimate"]
    if estimate["before"] != estimate["after"]:
        out.append("storage.estimate() moved while the bodies were held: before %r, after %r" % (estimate["before"], estimate["after"]))
    bodies = record["bodies"]
    if bodies["served"] != BODIES or bodies["received"] != BODIES * MIB:
        out.append("the page asked for %d bodies of 1 MiB: the server saw %d requests and the page received %d bytes (%d expected)" % (BODIES, bodies["served"], bodies["received"], BODIES * MIB))
    for stage, requests in record["cached_requests"].items():
        if requests != 1:
            out.append("the server saw %d requests for %s %s the bodies, for fetches that the cache must answer after the first (it must see ONE for all of them)" % (requests, CACHED, stage))
    for stage in STAGES:
        if len(record["cache_hit"][stage]) != CACHE_HITS:
            out.append("the page read %d cache hits of %s %s the bodies (%d expected)" % (len(record["cache_hit"][stage]), CACHED, stage, CACHE_HITS))
    for number, row in enumerate(record["rounds"]):
        if row["big"]["count"] != BODIES or row["big"]["sizes"] != [MIB]:
            out.append("round %d, LARGE page: %d script entries of encodedBodySize %r (%d of %d expected)%s" % (number, row["big"]["count"], row["big"]["sizes"], BODIES, MIB, _which(row["big"])))
        if row["small"]["count"] != BODIES:
            out.append("round %d, SMALL page: %d script entries (%d expected)%s" % (number, row["small"]["count"], BODIES, _which(row["small"])))
    return out


def _hit_difference(retail: Dict[str, Any], ours: Dict[str, Any]) -> Dict[str, Dict[str, float]]:
    """The two means of the durations of the hits of each stage and what ours is longer by: what the record keeps of the hits."""
    return {stage: {"retail_ms": retail["statistics"]["hit"][stage], "ours_ms": ours["statistics"]["hit"][stage],
                    "difference_ms": ours["statistics"]["hit"][stage] - retail["statistics"]["hit"][stage]} for stage in STAGES}


def _to_response_difference(retail: Dict[str, Any], ours: Dict[str, Any]) -> Dict[str, Dict[str, float]]:
    """The two means of the time from the request to the response of the hits of each stage, what ours is longer by, and how many hits of each browser read exactly 0 (not judged)."""
    return {stage: {"retail_ms": retail["statistics"]["hit_to_response"][stage], "ours_ms": ours["statistics"]["hit_to_response"][stage],
                    "difference_ms": ours["statistics"]["hit_to_response"][stage] - retail["statistics"]["hit_to_response"][stage],
                    "retail_zero": retail["statistics"]["hit_to_response_zero"][stage], "ours_zero": ours["statistics"]["hit_to_response_zero"][stage]} for stage in STAGES}


def _zero_hits(retail: Dict[str, Any], ours: Dict[str, Any]) -> str:
    """How many hits of each stage read a time from the request to the response of exactly 0, ours and retail: told, not judged."""
    return "hits whose time from the request to the response reads exactly 0 (not judged): " + "; ".join(
        "%s the bodies ours %d of %d, retail %d of %d" % (stage, ours["statistics"]["hit_to_response_zero"][stage], len(ours["cache_hit"][stage]),
                                                         retail["statistics"]["hit_to_response_zero"][stage], len(retail["cache_hit"][stage])) for stage in STAGES)


def _field(hit: Dict[str, Any], field: str) -> Any:
    """What the verdict compares of a field of a hit: of the phases of zero length, all but ``TIMED_PHASE``."""
    return [name for name in hit[field] if name != TIMED_PHASE] if field == "zero_phases" else hit[field]


def _rank_sum_p(retail: List[float], ours: List[float]) -> float:
    """The exact one-sided p of the Wilcoxon rank-sum (Mann-Whitney) test that ``ours`` is longer than ``retail``: the share of all C(n + m, n) ways to pick n of the pooled values whose sum of
    midranks (a tie counts half) is at least the observed sum of ``ours``. The midranks are doubled to be whole numbers, and a dynamic programme over (values chosen, sum) counts the ways."""
    n, m = len(ours), len(retail)
    pooled = sorted(list(retail) + list(ours))
    # the doubled midrank of a value: twice the mean of the (1-based) ranks that its ties take, that is first + last of those ranks
    doubled = {value: pooled.index(value) + 1 + (len(pooled) - pooled[::-1].index(value)) for value in set(pooled)}
    ranks = [doubled[value] for value in pooled]
    observed = sum(doubled[value] for value in ours)
    ways: List[Dict[int, int]] = [{} for _ in range(n + 1)]
    ways[0][0] = 1
    for rank in ranks:
        for chosen in range(min(n, len(ranks)) - 1, -1, -1):
            for total, count in list(ways[chosen].items()):
                ways[chosen + 1][total + rank] = ways[chosen + 1].get(total + rank, 0) + count
    return sum(count for total, count in ways[n].items() if total >= observed) / comb(n + m, n)


def _rounds_of(record: Dict[str, Any], name: str) -> List[float]:
    """The ``ROUNDS`` values of a reading of (b) in the statistics of a record: ``load_SMALL`` is ``small_loads``, ``y`` is ``y_by_round`` and ``x`` is ``load_diffs``."""
    return record["statistics"][{"load_SMALL": "small_loads", "y": "y_by_round", "x": "load_diffs"}[name]]


def _reference(retail: Dict[str, Any], again: Optional[Dict[str, Any]], name: str) -> Dict[str, Any]:
    """The launch of retail that a reading of (b) is judged against: of the two of the run, the one whose median of the reading is the longer (``again`` is None for a record of one launch)."""
    if again is not None and again["statistics"][name] > retail["statistics"][name]:
        return again
    return retail


def _reading(retail: Dict[str, Any], ours: Dict[str, Any], name: str, again: Optional[Dict[str, Any]] = None) -> str:
    """One reading of (b), ours against retail, in one sentence that starts with its name: the two medians, the p, and whether it is judged on this system."""
    reference = _reference(retail, again, name)
    median_retail, median_ours = reference["statistics"][name], ours["statistics"][name]
    p = _rank_sum_p(_rounds_of(reference, name), _rounds_of(ours, name))
    launches = "" if again is None else " (the longer of its two launches, %.1f and %.1f ms)" % (retail["statistics"][name], again["statistics"][name])
    return ("%s, %s, the median of %d rounds: ours %.1f ms, retail %.1f ms%s, ours less retail %.1f ms; the exact one-sided rank-sum p that ours is longer: %.5f (%s on %s)"
            % (name, READINGS[name], ROUNDS, median_ours, median_retail, launches, median_ours - median_retail, p, "judged" if name in JUDGED[SYSTEM] else "recorded, not judged", SYSTEM))


def _load_readings(retail: Dict[str, Any], ours: Dict[str, Any], again: Optional[Dict[str, Any]] = None) -> str:
    """Every reading of (b), ours against retail, in one text (the line of every red)."""
    return "; ".join(_reading(retail, ours, name, again) for name in READINGS)


def _load_difference(retail: Dict[str, Any], ours: Dict[str, Any], again: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """The median of each reading of (b) for each browser, what ours is longer by, the p and whether the reading is judged on this system: what the record keeps of the load."""
    out: Dict[str, Dict[str, Any]] = {}
    for name in READINGS:
        reference = _reference(retail, again, name)
        out[name] = {"retail_ms": reference["statistics"][name], "ours_ms": ours["statistics"][name], "difference_ms": ours["statistics"][name] - reference["statistics"][name],
                     "p": _rank_sum_p(_rounds_of(reference, name), _rounds_of(ours, name)), "judged": name in JUDGED[SYSTEM]}
        if again is not None:
            out[name]["retail_launches_ms"] = [retail["statistics"][name], again["statistics"][name]]
    return out


def _differences(retail: Dict[str, Any], ours: Dict[str, Any], again: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The ``differences`` of the record of the run: the two times of the hits and the readings of the load, ours against retail, whatever the verdict."""
    return {"cache_hit_mean": _hit_difference(retail, ours), "cache_hit_request_to_response": _to_response_difference(retail, ours), "load_median": _load_difference(retail, ours, again),
            "system": SYSTEM, "alpha": ALPHA, "margin": MARGIN}


def _load_problems(retail: Dict[str, Any], ours: Dict[str, Any], again: Optional[Dict[str, Any]] = None) -> List[str]:
    """A line for each reading of (b) that ``JUDGED`` names for the system of the run (``SYSTEM``) and on which ours is longer than retail: its median more than ``MARGIN`` and a tick above retail's
    and the exact one-sided rank-sum p that ours is longer at most ``ALPHA``, over the ``ROUNDS`` values of each browser. Retail is the longer of its two launches (``_reference``)."""
    out: List[str] = []
    for name in JUDGED[SYSTEM]:
        reference = _reference(retail, again, name)
        longer = reference["statistics"][name] * (1 + MARGIN) < ours["statistics"][name] and told_apart(ours["statistics"][name] - reference["statistics"][name])
        if longer and _rank_sum_p(_rounds_of(reference, name), _rounds_of(ours, name)) <= ALPHA:
            out.append("%s: ours is longer than retail, by more than %d%% of retail's median and with p at most ALPHA (%g), on %s"
                       % (_reading(retail, ours, name, again), round(100 * MARGIN), ALPHA, SYSTEM))
    return out


def _compare(retail: Dict[str, Any], ours: Dict[str, Any], again: Optional[Dict[str, Any]] = None) -> List[str]:
    """Ours against retail: the readings that must be the same, the two times of a hit (each less than one tick of the page's clock away, longer or shorter), then the readings of the load
    (``_load_problems``)."""
    out: List[str] = []
    for stage in STAGES:
        usage_retail, usage_ours = retail["estimate"][stage]["usage"], ours["estimate"][stage]["usage"]
        if usage_ours != usage_retail:
            out.append("storage.estimate().usage %s the bodies: ours %r, retail %r" % (stage, usage_ours, usage_retail))
        for number, (entry_retail, entry_ours) in enumerate(zip(retail["cache_hit"][stage], ours["cache_hit"][stage]), 1):
            for field in HIT_FIELDS:
                if _field(entry_ours, field) != _field(entry_retail, field):
                    out.append("hit %d of %s %s the bodies reads %s %r on ours and %r on retail" % (number, CACHED, stage, field, _field(entry_ours, field), _field(entry_retail, field)))
        for key, what in HIT_TIMES:
            time_retail, time_ours = retail["statistics"][key][stage], ours["statistics"][key][stage]
            if abs(time_ours - time_retail) >= TICK_MS:
                out.append("%s of a cache hit of %s %s the bodies, the mean of the lowest %d%% of %d hits: ours %.3f ms, retail %.3f ms, ours is %.3f ms %s; "
                           "the two means must be less than one tick of the page's clock (%.1f ms) apart"
                           % (what, CACHED, stage, LOW_PERCENT, CACHE_HITS, time_ours, time_retail, abs(time_ours - time_retail), "longer" if time_ours > time_retail else "shorter", TICK_MS))
    out.extend(_load_problems(retail, ours, again))
    return out


def _verdict(case: str, retail: Dict[str, Any], ours: Dict[str, Any], again: Optional[Dict[str, Any]] = None) -> str:
    """The message of a twin that is red, or empty. BrokenControl when the reference itself does not give the readings the comparison needs."""
    control = _own_problems(retail)
    if control:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 does not give what a reference of this twin must give:\n  %s%s"
                            % ("\n  ".join(control), both(case, retail, ours, "retail")))
    control = [] if again is None else _own_problems(again)
    if control:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 launched again does not give what a reference of this twin must give:\n  %s%s"
                            % ("\n  ".join(control), both(case, again, ours, "retail")))
    problems = ["ours: " + problem for problem in _own_problems(ours)] + _compare(retail, ours, again)
    if not problems:
        return ""
    if _load_problems(retail, ours, again):
        problems.append("the load, every reading of (b), ours against retail: " + _load_readings(retail, ours, again))
    else:
        problems.append("the load, ours against retail (not a finding): " + _load_readings(retail, ours, again))
    problems.append(_zero_hits(retail, ours))
    return ("%s: what a page reads while the client holds the bodies of its responses is not what retail Firefox 162 reads:\n  %s%s"
            % (case, "\n  ".join(problems), both(case, retail, ours, "retail")))


def _keep(name: str, record: Dict[str, Any]) -> Optional[Path]:
    """The two records with every raw time, in the folder the e2e jobs upload (``$RUNNER_TEMP/invpw-evidence/<name>.json``); None off a runner. A failed write never replaces the verdict."""
    runner = os.environ.get("RUNNER_TEMP")
    if not runner:
        return None
    path = Path(runner) / EVIDENCE_FOLDER / (name + ".json")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    except OSError:
        return None
    return path


@pytest.mark.wall_clock       # the verdict reads durations of loads: the e2e run gives such a test the machine alone
def test_the_bodies_the_client_holds_leave_what_a_page_reads_as_on_retail(firefox_binary, monkeypatch, request):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads of the twins (the scales)
    with _Site() as site:
        retail, ours, again = _twin(firefox_binary, lambda driver: _measure(site, driver))
    _keep(request.node.name, {"case": CASE, "retail": retail, "ours": ours, "retail_again": again, "differences": _differences(retail, ours, again)})
    print(_zero_hits(retail, ours))
    message = _verdict(CASE, retail, ours, again)
    assert not message, message
