"""E2E: when the exit of a proxy changes while a session is open, the zone and the position that every surface of a page reads follow the new exit, and the language does not; retail Firefox behind the same gateway goes on and reads what it read before.

The decision is wrapper-08: a launch decides the zone, the position and the language from the exit it measured; at most every 120 s the call that opens a context or a page measures the exit again, and when it
changed, the zone and the position are what the core decides for the new exit, for every context that took them from the session. This test is the proof from a page, with the retail browser behind the same double as the reference.

What a site can read, and where. ``Intl.DateTimeFormat().resolvedOptions().timeZone``, ``getTimezoneOffset`` of a January and of a July instant, ``Date.prototype.toString`` of a fixed instant, ``navigator.language`` and
``navigator.languages`` in: the document of the top page, a dedicated worker the page made, the document of a frame of ANOTHER site (another content process) and the worker that frame made, a service worker registered by the page, and
the ``about:blank`` of a popup the page opens, read by the opener in the same task. And the position, ``navigator.geolocation.getCurrentPosition``, with the permission granted. Each surface is a place the value must be born
for, not translated at: a surface that reads the zone of the launch after the exit changed is two truths in one page.

The double. A SOCKS5 gateway of ``_socks_servers`` (``coherent``) whose exit is ``EXIT`` (192.0.2.7, America/New_York in the geoip of the lab, ``scripts/ci_lab_geoip.py``); the change is ``declare_exit(gateway.server, SECOND_EXIT)``
(192.0.2.8, Europe/London). The exit is asked THROUGH the gateway by the core, as in a launch: the lab answers with the exit the gateway declares (``_lab_egress.DeclaredExit``), nothing is stubbed. The rotating exits of the
dual-stack lab are not used: they stay in one /24 with one zone and the launch already sees the rotation (``Exit.stable`` False), so there would never be a drift to follow.

The arms (one launch each, read by the tests below):

* ours, behind the gateway, reads every surface (``before``); then the gateway declares the second exit, the instance makes the check due (``_ultimo_controllo_uscita = time.monotonic() - _INTERVALLO_CONTROLLO_USCITA_S - 1``: the 120 s between two checks are the cost limit of the
  product and not the behaviour under proof: that limit is proven where the product is tested alone, ``tests/test_the_zone_follows_the_exit.py::test_until_the_interval_has_gone_by_a_new_context_keeps_the_zone_of_the_old_exit_and_then_takes_the_new_one``, and it is the known limit of the CHANGELOG
  ("until then a page sees the address of the new exit with the zone of the old one"); the time of the last check is set back from the monotonic clock because 0.0 is due only once the clock has run for more than 120 s) and ``context.new_page()`` in the same context starts the check; then every surface is read again (``after``), the same page, the same workers, the same service worker (it was held alive by
  an event it waits on, and its identity is read: a restarted worker would have been born in London and proves nothing), and a popup opened now, and a page opened after the change.
* ours with ``timezone_id="Asia/Tokyo"`` in a New York session: first with no change of exit, the popup read at once and the service worker say Asia/Tokyo; then the exit changes to London (the same way, the check made due and a new context starts it),
  a second context with no zone of its own says Europe/London (the control: the session did follow), and every surface of the first, the same page, the same workers, the same service worker and a popup opened now, still says Asia/Tokyo.
* retail Firefox 159 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip), directly the browser of a user but with the SOCKS5 proxy of the gateway given by its prefs (loopback goes through it, so the gateway carries
  the pages), reads the surfaces it has without a user (document, worker, frame of another site), the gateway declares the second exit, it reads them again on the same page, and loads a new page after the change.

The declared difference from retail: the zone and the position of ours follow the exit of the proxy, those of retail do not (retail has no exit: the zone is that of the system of the machine, whatever the proxy does).
It is the decision wrapper-08. The test is red if the difference disappears (ours no longer follows) and red where it is not declared (the language of ours changes, or retail moves).
It measures the difference from retail: stock-test: tests/test_the_zone_follows_the_exit_against_retail_e2e.py::test_the_zone_of_ours_follows_the_exit_and_the_one_of_retail_does_not

A wait that reaches its guard is not an outcome. Every wait of the arms (a reading that has not answered, a surface that does not say the zone or the position the product promises) records a block when ``DEADLINE_S`` expires: the surface, the phase, what it waited for, the limit and what it read at each look;
it returns the last reading, which the record keeps and the message shows. Each test looks at the blocks of the surfaces it reads, in the phases it reads, BEFORE it compares anything, and a block is the red ``BLOCKED, no finding about the product`` with the name of every blocked surface; a test never fails for the block of a surface it does not read.
The comparison itself, on the surfaces that are not blocked, is the one of the assertions below.

Red on the published firefox-76 engine, which has no zone per container: the popup read at once, the dedicated worker and the worker of the frame already say the zone of the new exit, and the one surface that never says it is the service worker kept
alive across the change, which reads America/New_York (``getTimezoneOffset`` 300 in January and 240 in July, ``toString`` GMT-0400) while the documents of the same context read Europe/London: its wait reaches the limit, and the red is a BLOCKED of the service worker with the trail America/New_York; the test that turns red is
``test_after_the_change_every_surface_says_the_zone_of_the_new_exit``.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail).
"""
from __future__ import annotations

import itertools
import json
import math
import subprocess
import sys
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

import pytest

import _dualstack_cells as cells
import _retail_reference as retail
from _fission_frames import Sites, launch, wait_frame
from _proxy_lab import RETAIL_PREFS
from _socks_servers import EXIT, SECOND_EXIT, coherent, declare_exit
from _udp_line import measure_servers
from _waits import open_by_key, wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: The guard against a hang of a wait for a condition, never a measure: a healthy run is far inside it. At the deadline ``wait_until`` stops and returns False, and the waits of the test (``settle``, ``answer``) record a block (``Arm.block``) and return
#: the last reading: the red is the BLOCKED that each test raises before it compares, never an outcome of the comparison.
DEADLINE_S = 60.0
#: The two kinds of block: nothing answered at all (``ANSWER``: the surface has no reading), or the surface answered and never said what the product promises (``CONDITION``: its last reading is real, and is the one the record keeps).
ANSWER, CONDITION = "answer", "condition"

#: What each zone reads, from the tz database: the zone, the offset of 15 January and of 15 July 2024 at 12:00 UTC (``getTimezoneOffset``, minutes west) and the start of ``toString`` of the July instant.
NEW_YORK = {"zone": "America/New_York", "jan": 300, "jul": 240, "string": "Mon Jul 15 2024 08:00:00 GMT-0400 ("}
LONDON = {"zone": "Europe/London", "jan": 0, "jul": -60, "string": "Mon Jul 15 2024 13:00:00 GMT+0100 ("}
TOKYO = {"zone": "Asia/Tokyo", "jan": -540, "jul": -540, "string": "Mon Jul 15 2024 21:00:00 GMT+0900 ("}
#: The cities of the lab's exits (``scripts/ci_lab_geoip.py``): where the declared position must be, within the accuracy it declares.
NEW_YORK_POINT = (40.7128, -74.0060)
LONDON_POINT = (51.5074, -0.1278)
#: What ``read`` returns, and the fields that must agree across the surfaces.
ZONE_FIELDS = ("zone", "jan", "jul", "string")
LANGUAGE_FIELDS = ("language", "languages")
#: The surfaces a page reads the zone from, in the order they are named in a message.
SURFACES = ("top window", "top worker", "frame window", "frame worker", "service worker", "popup")

#: THE DECLARED DIFFERENCE (decision wrapper-08): what the zone does when the exit of the proxy changes, ours and retail's. Ours follows, retail has no exit and stays.
#: stock-test: tests/test_the_zone_follows_the_exit_against_retail_e2e.py::test_the_zone_of_ours_follows_the_exit_and_the_one_of_retail_does_not
FOLLOWS, STAYS = "follows the exit", "stays"
DECLARED = {"ours": FOLLOWS, "retail": STAYS}

#: What a surface reads, as the page of a window and the source of a worker write it.
READ_JS = """(g) => {
  const jan = new g.Date(Date.UTC(2024, 0, 15, 12)), jul = new g.Date(Date.UTC(2024, 6, 15, 12));
  return {zone: new g.Intl.DateTimeFormat().resolvedOptions().timeZone, jan: jan.getTimezoneOffset(), jul: jul.getTimezoneOffset(), string: jul.toString(),
          language: g.navigator.language, languages: g.navigator.languages.join('|')};
}"""
#: The dedicated worker: it answers each message with what it reads and the identity of this instance (a restarted worker has another).
WORKER_JS = "const read = %s; const id = Math.random().toString(36).slice(2); onmessage = (e) => postMessage({tag: e.data, id: id, read: read(self)});" % READ_JS
#: The service worker: the same, and ``hold`` keeps it alive (the message waits on an event until ``release``), so that the instance read after the change is the one read before.
SERVICE_WORKER_JS = """const read = %s; const id = Math.random().toString(36).slice(2); let release = null;
self.addEventListener('install', (e) => { self.skipWaiting(); });
self.addEventListener('activate', (e) => { e.waitUntil(self.clients.claim()); });
self.addEventListener('message', (e) => {
  if (e.data === 'release') { if (release) release(); return; }
  if (e.data === 'hold') { e.waitUntil(new Promise((resolve) => { release = resolve; })); }
  e.source.postMessage({tag: e.data, id: id, read: read(self)});
});""" % READ_JS

#: The page of every document of the test, the top one and the one of the other site: its functions are what the arms call. Every one returns true or null at once, and the answers arrive in ``__answers``,
#: ``__sw.answers``, ``__geo`` and ``__popups``, so that a test polls and never waits a time.
PAGE = """<!doctype html><meta charset=utf-8><title>zone</title><script>
const READ = @READ@;
window.__read_self = () => READ(window);
window.__answers = {};
const worker = new Worker(URL.createObjectURL(new Blob([@WORKER@], {type: 'text/javascript'})));
worker.onmessage = (e) => { window.__answers[e.data.tag] = e.data; };
window.__ask = (tag) => { window.__answers[tag] = null; worker.postMessage(tag); return true; };
window.__sw = {answers: {}, ready: false, error: null, reg: null};
window.__sw_register = () => {
  navigator.serviceWorker.addEventListener('message', (e) => { window.__sw.answers[e.data.tag] = e.data; });
  navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready).then((reg) => { window.__sw.reg = reg; window.__sw.ready = true; }, (e) => { window.__sw.error = String(e); });
  return true;
};
window.__sw_ask = (tag) => { window.__sw.answers[tag] = null; window.__sw.reg.active.postMessage(tag); return true; };
window.__geo = null;
window.__geo_ask = () => {
  window.__geo = null;
  navigator.geolocation.getCurrentPosition((p) => { window.__geo = {lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy}; },
                                           (e) => { window.__geo = {error: e.code, message: e.message}; });
  return true;
};
window.__popups = [];
window.__refs = [];
window.__ev = [];
window.__entered = [];
const note = (e) => { window.__ev.push([Math.round(performance.now()), Math.round(e.timeStamp), e.type, e.key || '', (e.target && e.target.id) || (e.target === window ? 'window' : e.target === document ? 'document' : '?'), document.visibilityState, document.hasFocus()]); if (window.__ev.length > 40) window.__ev.shift(); };
for (const t of ['keydown', 'keypress', 'keyup', 'mousedown', 'mouseup', 'click', 'focus', 'blur', 'visibilitychange']) addEventListener(t, note, true);
window.__now = () => ({origin: performance.timeOrigin, at: Math.round(performance.now()), visibility: document.visibilityState, focus: document.hasFocus(), active: (document.activeElement || {}).id || (document.activeElement || {}).tagName, popups: window.__popups.length, entered: window.__entered});
window.__state = () => new Promise((done) => {
  let frames = 0, last = null; const start = performance.now();
  const tick = () => { frames++; last = Math.round(performance.now() - start); requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  setTimeout(() => done(Object.assign(window.__now(), {
    raf_frames_in_1s: frames, raf_last_ms: last, window: [screenX, screenY, outerWidth, outerHeight], events: window.__ev,
    open: window.__refs.map((w) => { try { return !w || w.closed ? 'closed' : [w.document.visibilityState, w.document.hasFocus(), w.screenX, w.screenY, w.outerWidth, w.outerHeight]; } catch (e) { return String(e); } })})), 1000);
});
window.__open = () => {
  window.__entered.push(Math.round(performance.now()));
  try { const w = window.open('about:blank'); window.__refs.push(w); window.__popups.push(w ? READ(w) : {error: 'window.open returned ' + w}); }
  catch (e) { window.__popups.push({error: String(e)}); }
};
</script><button id="open" onclick="window.__open()">open</button>@FRAME@"""


def make_the_check_due(session: Any) -> None:
    """The check of the exit is due at the next context or page: the time of the last check is set back by the interval and one second from the monotonic clock (the value 0.0 is due only once the clock has run for more than the interval, which a clock that counts from the start of the machine does not on a fresh one)."""
    session._ultimo_controllo_uscita = time.monotonic() - session._INTERVALLO_CONTROLLO_USCITA_S - 1


def serve(sites: Sites) -> None:
    """The pages of the test: ``/`` on the top site holds a frame of the other site (``127.0.0.2``, another site for the browser as it is another host), ``/plain`` has none, ``/frame`` is the page of the other site, ``/sw.js`` the service worker."""
    page = PAGE.replace("@READ@", READ_JS).replace("@WORKER@", json.dumps(WORKER_JS))
    sites.route("A", "/", page.replace("@FRAME@", "<iframe id=other src=\"%s\" width=300 height=100></iframe>" % sites.url("C", "/frame")))
    sites.route("A", "/plain", page.replace("@FRAME@", ""))
    sites.route("C", "/frame", page.replace("@FRAME@", ""))
    sites.route("A", "/sw.js", SERVICE_WORKER_JS, ctype="text/javascript")


class Arm:
    """One browser at one page, as the test reads it: ``top(expression)`` and ``frame(expression)`` evaluate in the top document and in the document of the other site, ``pump()`` lets the browser go on while a test waits
    for a condition, ``click_open()`` is a real click on the button that opens a popup (None where the arm has none). ``who`` names the browser in a block, ``when`` is the phase of the record that is being read (the tag of the read)."""

    def __init__(self, top: Callable[[str], Any], frame: Optional[Callable[[str], Any]], pump: Callable[[], None], click_open: Optional[Callable[[], None]] = None, who: str = "ours") -> None:
        self.top, self.frame, self.pump, self.click_open = top, frame, pump, click_open
        self.who, self.when = who, ""
        self.tabs: Optional[Callable[[], Any]] = None  # hunt: the pages of the context
        #: The waits that reached their guard, in order: a red BLOCKED names each of them (``fail_if_blocked``).
        self.blocked: List[Dict[str, Any]] = []
        #: What each surface read at each look of a wait, in order: what a red says it saw.
        self.trail: Dict[str, List[Any]] = {}
        #: A number for each question put to a worker, so that an answer is never an older one.
        self.asked = itertools.count(1)

    def block(self, surface: str, kind: str, waiting_for: str, looks: List[Any]) -> None:
        """A wait on ``surface`` reached its guard: what it waited for, the limit, and what it read at each look (a repeated reading once)."""
        self.blocked.append({"who": self.who, "when": self.when, "surface": surface, "kind": kind, "waiting_for": waiting_for, "limit_s": DEADLINE_S, "looks": list(looks)})

    def answer(self, evaluate: Callable[[str], Any], expression: str, what: str, surface: str) -> Any:
        """The value of ``expression`` once it is not None, polled while the browser goes on. When the guard expires first the wait is blocked (``ANSWER`` on ``surface``) and ``{"absent": ...}`` is returned: an absence is never an agreement."""
        seen: List[Any] = []
        looks: List[Any] = []

        def done() -> bool:
            seen[:] = [evaluate(expression)]
            if not looks or looks[-1] != seen[0]:
                looks.append(seen[0])
            return seen[0] is not None

        if not wait_until(done, DEADLINE_S, self.pump):
            self.block(surface, ANSWER, "a reading of %s" % what, looks)
        return seen[0] if seen and seen[0] is not None else {"absent": "no answer to %s" % what}

    def ready(self, evaluate: Callable[[str], Any], what: str) -> None:
        if not wait_until(lambda: evaluate("typeof window.__ask") == "function", DEADLINE_S, self.pump):
            pytest.fail("BLOCKED, no finding about the product: the page of %s never defined its functions within the limit of %s s: it did not load" % (what, DEADLINE_S), pytrace=False)

    def settle(self, name: str, attempt: Callable[[], Any], good: Optional[Callable[[Any], bool]], waiting_for: str = "") -> Any:
        """The reading of a surface once it says what the product promises (``good``, said in words by ``waiting_for``): the engine carries a new zone to the content processes by events of its own, so one reading taken at once after the change is a race, and the
        wait is for the condition, never for a time. ``attempt()`` makes one fresh reading. With no ``good`` it is one reading. When the guard expires the wait is blocked (``CONDITION`` on ``name``, with what the surface read at each look) and the last reading is
        returned; ``trail`` keeps what the surface read at each look."""
        seen: List[Any] = []
        trail = self.trail.setdefault(name, [])
        looks: List[Any] = []

        def done() -> bool:
            seen[:] = [attempt()]
            value = values_of({name: seen[0]})[name]
            look = value.get("zone", value.get("lat", "absent")) if isinstance(value, dict) else repr(value)
            trail.append(look)
            if not looks or looks[-1] != look:
                looks.append(look)
            return good is None or good(seen[0])

        if not wait_until(done, DEADLINE_S, self.pump):
            self.block(name, CONDITION, waiting_for, looks)
        return seen[0]

    def window_and_worker(self, evaluate: Callable[[str], Any], tag: str, name: str, expected: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """What the document reads, and what its dedicated worker reads when asked (the worker's answer carries the id of the instance); each until it says ``expected``'s zone."""
        self.when = tag
        good, waiting = says(expected), wants_the_zone(expected)

        def ask() -> Any:
            tag_now = "%s-%d" % (tag, next(self.asked))
            evaluate("window.__ask(%s)" % json.dumps(tag_now))
            return self.answer(evaluate, "window.__answers[%s]" % json.dumps(tag_now), "the worker of the %s" % name, "%s worker" % name)

        return {"%s window" % name: self.settle("%s window" % name, lambda: self.answer(evaluate, "window.__read_self()", "the document of the %s" % name, "%s window" % name), good, waiting),
                "%s worker" % name: self.settle("%s worker" % name, ask, good, waiting)}

    def service_worker(self, tag: str, expected: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.when = tag

        def ask() -> Any:
            tag_now = "%s-%d" % (tag, next(self.asked)) if tag != "hold" else tag
            self.top("window.__sw_ask(%s)" % json.dumps(tag_now))
            return self.answer(self.top, "window.__sw.answers[%s]" % json.dumps(tag_now), "the service worker", "service worker")

        return {"service worker": self.settle("service worker", ask, says(expected), wants_the_zone(expected))}

    def popup(self, expected: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """A popup opened by a click and read by the opener in the same task, as a page that opens a window reads it; while it does not say ``expected``'s zone, another one is opened (each is a new window, born now)."""
        def open_one() -> Any:
            index = self.top("window.__popups.length")
            before = self.top("window.__now()")

            def state(label: str) -> None:
                try:
                    print("F217 %s %s who=%s when=%s before=%s state=%s" % (label, time.strftime("%H:%M:%S"), self.who, self.when, json.dumps(before), json.dumps(self.top("window.__state()"))), flush=True)
                    print("F217 %s tabs=%s" % (label, self.tabs() if self.tabs else None), flush=True)
                except Exception as exc:  # the hunt reports what it can read
                    print("F217 %s state unreadable: %r" % (label, exc), flush=True)

            sent = time.time()
            try:
                self.click_open()
            except Exception as exc:
                print("F217 CLICK-FAILED %r" % (exc,), flush=True)
                state("CLICK-FAILED")
                raise
            seen = self.answer(self.top, "window.__popups[%d]" % index, "the popup", "popup")
            print("F217-T open_ms=%.0f" % ((time.time() - sent) * 1000), flush=True)
            if isinstance(seen, dict) and "absent" in seen:
                print("F217 LOST sent_epoch_ms=%.0f (the page reads origin+timeStamp of its events; entered without a popup = window.open has not returned)" % (sent * 1000), flush=True)
                state("LOST")
                if sys.platform.startswith("linux"):
                    subprocess.run(["bash", "caccia/stacks.sh"], stdout=sys.stdout, check=False)
                    sys.stdout.flush()
                try:
                    self.click_open()
                    self.pump()
                    print("F217 second activation: popups %s -> %s" % (index, self.top("window.__popups.length")), flush=True)
                except Exception as exc:
                    print("F217 second activation failed: %r" % (exc,), flush=True)
                state("AFTER-SECOND")
            return seen

        return {"popup": self.settle("popup", open_one, says(expected), wants_the_zone(expected))}

    def position(self, point=None) -> Dict[str, Any]:
        def ask() -> Any:
            self.top("window.__geo_ask()")
            return self.answer(self.top, "window.__geo", "the position", "position")

        return {"position": self.settle("position", ask, None if point is None else (lambda reading: not problems_of_position(reading, point)),
                                        "" if point is None else "a fix of %s within the accuracy it declares" % (point,))}

    def read(self, tag: str, expected: Optional[Dict[str, Any]] = None, point=None, popup: bool = True, service_worker: bool = True, position: bool = True) -> Dict[str, Any]:
        """Every surface of the page, each read until it says the zone (and the point) the product promises: ``expected`` is the zone of the exit, ``point`` its city."""
        self.when = tag
        readings: Dict[str, Any] = {}
        readings.update(self.window_and_worker(self.top, tag, "top", expected))
        if self.frame is not None:
            readings.update(self.window_and_worker(self.frame, tag, "frame", expected))
        if service_worker:
            readings.update(self.service_worker(tag, expected))
        if popup:
            readings.update(self.popup(expected))
        if position:
            readings.update(self.position(point))
        return readings


def says(expected: Optional[Dict[str, Any]]) -> Optional[Callable[[Any], bool]]:
    """The condition on the reading of a surface: it reads the zone of ``expected`` (None: no condition)."""
    if expected is None:
        return None
    return lambda reading: values_of({"s": reading})["s"].get("zone") == expected["zone"]


def wants_the_zone(expected: Optional[Dict[str, Any]]) -> str:
    """What a wait on ``says(expected)`` waits for, in words."""
    return "" if expected is None else "the zone %s" % expected["zone"]


def blocked_in(blocked: List[Dict[str, Any]], when: str, surfaces: Optional[Iterable[str]] = None, kinds: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """The blocks of the phase ``when`` on the ``surfaces`` a test reads (None: every one) of the given ``kinds`` (None: both): a test that reads only what a surface SAID (its language, the identity of a worker) is stopped by ``ANSWER`` alone, and one that
    judges the zone or the position by both."""
    return [b for b in blocked if b["when"] == when and (surfaces is None or b["surface"] in surfaces) and (kinds is None or b["kind"] in kinds)]


def fail_if_blocked(*groups: List[Dict[str, Any]]) -> None:
    """BEFORE any comparison: a wait that reached its guard is a red ``BLOCKED``, with the name of each surface, what it waited for, the limit and what it read at each look, and never an outcome of the comparison."""
    found = [b for group in groups for b in group]
    if found:
        pytest.fail("BLOCKED, no finding about the product: a wait reached its limit before the surface said what it waited for:\n  " + "\n  ".join(
            "%s, %s, %s: waited for %s, limit %s s; read at each look: %r" % (b["who"], b["when"], b["surface"], b["waiting_for"], b["limit_s"], b["looks"]) for b in found), pytrace=False)



def values_of(readings: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """The reading of each surface, whatever it answered with: a worker answers ``{tag, id, read}``, a window ``read`` itself, the position and an absence as they are."""
    values: Dict[str, Dict[str, Any]] = {}
    for name, reading in readings.items():
        values[name] = reading["read"] if isinstance(reading, dict) and "read" in reading else reading
    return values


def problems_of_zone(readings: Dict[str, Any], expected: Dict[str, Any], surfaces=SURFACES) -> List[str]:
    """Every surface that does not read ``expected`` (the zone, the two offsets, the start of ``toString``), and every one that reads another thing than the document of the top: an absence, an error or a value."""
    problems = []
    values = values_of(readings)
    reference = values.get("top window", {})
    for name in surfaces:
        if name not in values:
            problems.append("%s: no reading at all" % name)
            continue
        value = values[name]
        if "absent" in value or "error" in value or "zone" not in value:
            problems.append("%s: no reading (%r)" % (name, value))
            continue
        for field in ("zone", "jan", "jul"):
            if value[field] != expected[field]:
                problems.append("%s reads %s %r, expected %r" % (name, field, value[field], expected[field]))
        if not str(value["string"]).startswith(expected["string"]):
            problems.append("%s reads toString %r, expected it to start with %r" % (name, value["string"], expected["string"]))
        for field in ZONE_FIELDS:
            if reference.get(field) != value[field]:
                problems.append("%s reads %s %r and the top window reads %r" % (name, field, value[field], reference.get(field)))
    return problems


def distance_m(a, b) -> float:
    """The distance in metres between two points (latitude, longitude) on a sphere of the mean radius of the Earth."""
    (lat1, lon1), (lat2, lon2) = [(math.radians(p[0]), math.radians(p[1])) for p in (a, b)]
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(h))


def problems_of_position(reading: Any, point) -> List[str]:
    """The position must be a fix of the city, within the accuracy it declares."""
    if not isinstance(reading, dict) or "lat" not in reading:
        return ["the position was not read: %r" % (reading,)]
    far = distance_m((reading["lat"], reading["lon"]), point)
    if far > reading["accuracy"]:
        return ["the position (%s, %s) is %.0f m from %s, more than the accuracy it declares (%s m)" % (reading["lat"], reading["lon"], far, point, reading["accuracy"])]
    return []


# ------------------------------------------------------------------------------------------------------------ the arms
@pytest.fixture(scope="module")
def ours(firefox_binary, _the_lab_declares_the_exit):
    """Ours behind the gateway, read before and after the exit changes, with the instances that were alive held, and a page opened after the change. The record is returned after the browser, the gateway and the sites are closed: it holds readings only, and a browser left open to the end of the module would make the next fixture start a second sync browser in the same thread."""
    declared = _the_lab_declares_the_exit
    with Sites() as sites, coherent(exit_ip=EXIT) as gateway:
        serve(sites)
        session = launch(firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway), timezone="auto")
        with session as browser:
            context = browser.new_context()
            context.grant_permissions(["geolocation"])
            page = context.new_page()
            page.goto(sites.url("A", "/"), wait_until="load")
            frame = wait_frame(page, sites.url("C"), "/frame")

            def pump() -> None:
                page.wait_for_timeout(50)

            def click_open() -> None:
                open_by_key(page, "#open")

            arm = Arm(page.evaluate, frame.evaluate, pump, click_open)
            arm.tabs = lambda: [p.url for p in page.context.pages]
            arm.ready(page.evaluate, "the top site")
            arm.ready(frame.evaluate, "the other site")
            page.evaluate("window.__sw_register()")
            arm.when = "registration"
            registered = arm.answer(page.evaluate, "(window.__sw.ready || window.__sw.error) || null", "the registration of the service worker", "service worker registration")
            record: Dict[str, Any] = {"registered": registered}
            # The service worker is held alive by an event that waits for ``release``: the instance read after the change is the one read before.
            record["held"] = arm.service_worker("hold")
            # The reading BEFORE the change is the reference: one reading of each surface, not a wait (nothing moves yet).
            record["before"] = arm.read("before")
            # The change. The exit the gateway declares is the second one; the check is DUE (the 120 s between two checks is the cost limit of the product, not the behaviour under proof); a new page in
            # the same context starts it. That limit is proven alone (tests/test_the_zone_follows_the_exit.py::test_until_the_interval_has_gone_by_a_new_context_keeps_the_zone_of_the_old_exit_and_then_takes_the_new_one)
            # and is the known limit of the CHANGELOG: the zone and the position of a page stay those of the old exit until the next check.
            asked = len(declared.proxied_questions)
            declare_exit(gateway.server, SECOND_EXIT)
            make_the_check_due(session)
            second = context.new_page()
            record["asked_after_change"] = len(declared.proxied_questions) - asked
            record["after"] = arm.read("after", LONDON, LONDON_POINT)
            second.goto(sites.url("A", "/plain"), wait_until="load")

            def pump_second() -> None:
                second.wait_for_timeout(50)

            fresh = Arm(second.evaluate, None, pump_second)
            fresh.ready(second.evaluate, "the page opened after the change")
            record["fresh"] = fresh.window_and_worker(second.evaluate, "fresh", "top", LONDON)
            record["trail"] = dict(arm.trail, **{"fresh " + name: seen for name, seen in fresh.trail.items()})
            record["blocked"] = arm.blocked + fresh.blocked
            page.evaluate("window.__sw.reg.active.postMessage('release')")
            return record


@pytest.fixture(scope="module")
def tokyo(firefox_binary, _the_lab_declares_the_exit):
    """Ours in a session of New York with a context that wrote its zone, ``Asia/Tokyo``: the surfaces are read, then the exit changes to London and they are read again, with a context that wrote nothing as the control that the session followed."""
    declared = _the_lab_declares_the_exit
    with Sites() as sites, coherent(exit_ip=EXIT) as gateway:
        serve(sites)
        session = launch(firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway), timezone="auto")
        with session as browser:
            context = browser.new_context(timezone_id="Asia/Tokyo")
            page = context.new_page()
            page.goto(sites.url("A", "/"), wait_until="load")
            frame = wait_frame(page, sites.url("C"), "/frame")

            def pump() -> None:
                page.wait_for_timeout(50)

            def click_open() -> None:
                open_by_key(page, "#open")

            arm = Arm(page.evaluate, frame.evaluate, pump, click_open)
            arm.tabs = lambda: [p.url for p in page.context.pages]
            arm.ready(page.evaluate, "the top site")
            arm.ready(frame.evaluate, "the other site")
            page.evaluate("window.__sw_register()")
            arm.when = "registration"
            registered = arm.answer(page.evaluate, "(window.__sw.ready || window.__sw.error) || null", "the registration of the service worker", "service worker registration")
            # The service worker is held alive by an event that waits for ``release``: the instance read after the change is the one read before.
            held = arm.service_worker("hold")
            readings = arm.read("tokyo", TOKYO, position=False)
            # The change: the second exit, the check made due, and a new context starts it. That context wrote no zone, so it is the one that must follow (the control); the first one wrote Asia/Tokyo and must not.
            asked = len(declared.proxied_questions)
            declare_exit(gateway.server, SECOND_EXIT)
            make_the_check_due(session)
            follower = browser.new_context()
            follower_page = follower.new_page()
            asked_after_change = len(declared.proxied_questions) - asked
            follower_page.goto(sites.url("A", "/plain"), wait_until="load")

            def pump_follower() -> None:
                follower_page.wait_for_timeout(50)

            fresh = Arm(follower_page.evaluate, None, pump_follower)
            fresh.ready(follower_page.evaluate, "the page of the context that wrote no zone")
            control = fresh.window_and_worker(follower_page.evaluate, "control", "top", LONDON)
            after = arm.read("tokyo after", TOKYO, position=False)
            page.evaluate("window.__sw.reg.active.postMessage('release')")
            return {"registered": registered, "readings": readings, "trail": arm.trail, "held": held, "asked_after_change": asked_after_change, "control": control, "after": after,
                   "control_trail": fresh.trail, "blocked": arm.blocked + fresh.blocked}


@pytest.fixture(scope="module")
def retail_reading():
    """Retail Firefox 159 behind the gateway, read before the exit changes, on the same page after it, and on a page loaded after it."""
    with Sites() as sites, coherent(exit_ip=EXIT) as gateway:
        serve(sites)
        prefs = dict(RETAIL_PREFS)
        prefs.update(cells.retail_road_prefs({"kind": "socks5", "host": "127.0.0.1", "port": gateway.port}))
        # Loopback goes through the proxy too (the pages are on loopback), so the gateway carries them and the test can say so.
        prefs.update({"network.proxy.no_proxies_on": "", "network.proxy.allow_hijacking_localhost": True})
        with cells.CellRetailSession(retail.retail_executable(), prefs, {}, marionette_recommended=True) as session:
            driver = retail.RetailDriver(session)

            def pump() -> None:
                driver.wait_for_timeout(50)

            arm = Arm(driver.eval, driver.eval_in_frame, pump, who="retail")
            driver.goto(sites.url("A", "/"))
            arm.ready(driver.eval, "the top site")
            arm.ready(driver.eval_in_frame, "the other site")
            record: Dict[str, Any] = {"before": arm.read("before", popup=False, service_worker=False, position=False)}
            # Retail has no exit: what it reads after is what it read before, on the same page and on a new one (the condition of the waits below).
            first = values_of(record["before"]).get("top window", {})
            same = {"zone": first["zone"]} if "zone" in first else None
            declare_exit(gateway.server, SECOND_EXIT)
            record["after_same_page"] = arm.read("after", same, popup=False, service_worker=False, position=False)
            driver.goto(sites.url("A", "/plain"))
            arm.ready(driver.eval, "the page loaded after the change")
            record["after_new_page"] = arm.window_and_worker(driver.eval, "new", "top", same)
            record["blocked"] = arm.blocked
            record["carried"] = sorted(port for host, port in gateway.connects if host in ("127.0.0.1", "127.0.0.2"))
            record["ports"] = [int(sites.url(site).rsplit(":", 1)[1]) for site in ("A", "C")]
            return record


# ------------------------------------------------------------------------------------------------------------ ours
def test_before_the_change_every_surface_says_the_zone_and_the_position_of_the_launch(ours):
    """The control: the launch's exit is New York and every surface, the popup and the service worker among them, says so, and the position is a fix of New York."""
    fail_if_blocked(blocked_in(ours["blocked"], "registration"), blocked_in(ours["blocked"], "before"))
    assert ours["registered"] is True, "the service worker was not registered: %r" % (ours["registered"],)
    problems = problems_of_zone(ours["before"], NEW_YORK) + problems_of_position(ours["before"]["position"], NEW_YORK_POINT)
    assert not problems, "before the exit changes, the surfaces do not read New York as one:\n  " + "\n  ".join(problems) + "\nreadings: %r\nwhat each surface read at each look: %r" % (ours["before"], ours["trail"])


def test_after_the_change_every_surface_says_the_zone_of_the_new_exit(ours):
    """Every surface, on the page that was open, on a popup opened now and on a page opened after the change, reads Europe/London with the offsets and the ``toString`` of London, and they agree."""
    fail_if_blocked(blocked_in(ours["blocked"], "after", SURFACES), blocked_in(ours["blocked"], "fresh"))
    assert ours["asked_after_change"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new page did not start it)"
    problems = problems_of_zone(ours["after"], LONDON) + problems_of_zone(ours["fresh"], LONDON, surfaces=("top window", "top worker"))
    assert not problems, "after the exit changed to London, the surfaces do not read London as one:\n  " + "\n  ".join(problems) + "\nreadings: %r\nthe page opened after: %r\nwhat each surface read at each look, in order: %r" % (ours["after"], ours["fresh"], ours["trail"])


def test_after_the_change_the_position_is_that_of_the_new_exit(ours):
    """The position a page is given is a fix of London within the accuracy it declares, and it was one of New York before."""
    fail_if_blocked(blocked_in(ours["blocked"], "before", ("position",)), blocked_in(ours["blocked"], "after", ("position",)))
    assert not problems_of_position(ours["before"]["position"], NEW_YORK_POINT), "the position before the change is not a fix of New York: %r" % (ours["before"]["position"],)
    problems = problems_of_position(ours["after"]["position"], LONDON_POINT)
    assert not problems, "after the exit changed to London the position did not follow:\n  " + "\n  ".join(problems)


def test_the_language_stays_what_it_was_on_every_surface(ours):
    """``navigator.language`` and ``navigator.languages`` are decided at the launch and never move with the exit: every surface reads after what the top window read before, and they agree."""
    fail_if_blocked(blocked_in(ours["blocked"], "before", SURFACES, (ANSWER,)), blocked_in(ours["blocked"], "after", SURFACES, (ANSWER,)))
    before, after = values_of(ours["before"]), values_of(ours["after"])
    reference = before["top window"]
    problems = []
    for name in SURFACES:
        for source, values in (("before", before), ("after", after)):
            value = values.get(name, {})
            for field in LANGUAGE_FIELDS:
                if value.get(field) != reference.get(field):
                    problems.append("%s reads %s %r %s the change, the top window read %r before it" % (name, field, value.get(field), source, reference.get(field)))
    assert not problems, "the language moved or the surfaces disagree:\n  " + "\n  ".join(problems)


def test_the_instances_that_were_alive_answer_after_the_change(ours):
    """The control of the reads above: the dedicated workers and the service worker that answer after the change are the instances that answered before (the identity they draw at their birth is the same), so
    what they read is what a live worker is told and not what a new one is born with."""
    workers = ("top worker", "frame worker", "service worker")
    fail_if_blocked(*[blocked_in(ours["blocked"], when, workers, (ANSWER,)) for when in ("hold", "before", "after")])
    problems = []
    for name in workers:
        before, after = ours["before"].get(name, {}), ours["after"].get(name, {})
        if "id" not in before or "id" not in after:
            problems.append("%s: no answer (before %r, after %r)" % (name, before, after))
        elif before["id"] != after["id"]:
            problems.append("%s was another instance after the change (%s, then %s): it was restarted, and a new instance is born with what the session declares now" % (name, before["id"], after["id"]))
    assert not problems, "BROKEN CONTROL, no finding about the zone:\n  " + "\n  ".join(problems)


def test_a_zone_written_for_the_context_reaches_the_popup_and_the_service_worker(tokyo):
    """No exit changes here: a context made with ``timezone_id="Asia/Tokyo"`` in a session of New York says Asia/Tokyo on every surface, the popup read at once by its opener and the service worker among them."""
    fail_if_blocked(blocked_in(tokyo["blocked"], "registration"), blocked_in(tokyo["blocked"], "tokyo", SURFACES))
    assert tokyo["registered"] is True, "the service worker was not registered: %r" % (tokyo["registered"],)
    problems = problems_of_zone(tokyo["readings"], TOKYO)
    assert not problems, "the zone written for the context is not the one every surface reads:\n  " + "\n  ".join(problems) + "\nreadings: %r\nwhat each surface read at each look: %r" % (tokyo["readings"], tokyo["trail"])


def test_a_zone_written_for_the_context_stays_when_the_exit_changes(tokyo):
    """The exit changes to London and a context with no zone of its own follows it, but the context that wrote ``Asia/Tokyo`` goes on saying it on every surface: the document and the worker of the top page and of the frame of another site, the service worker, and a popup read at once by its opener."""
    workers = ("top worker", "frame worker", "service worker")
    fail_if_blocked(blocked_in(tokyo["blocked"], "control", ("top window",)), blocked_in(tokyo["blocked"], "tokyo after", SURFACES),
                    *[blocked_in(tokyo["blocked"], when, workers, (ANSWER,)) for when in ("hold", "tokyo")])
    assert tokyo["asked_after_change"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new context did not start it)"
    control = values_of(tokyo["control"])["top window"].get("zone")
    assert control == LONDON["zone"], "BROKEN CONTROL, no finding about the zone written for the context: the context with no zone of its own reads %r after the exit changed, expected %r (the session did not follow, so nothing was put to the test)\nwhat it read at each look: %r" % (control, LONDON["zone"], tokyo["control_trail"])
    problems = []
    for name in workers:
        before, after = tokyo["readings"].get(name, {}), tokyo["after"].get(name, {})
        if "id" not in before or "id" not in after:
            problems.append("%s: no answer (before %r, after %r)" % (name, before, after))
        elif before["id"] != after["id"]:
            problems.append("%s was another instance after the change (%s, then %s): it was restarted, and a new instance is born with what its context declares" % (name, before["id"], after["id"]))
    assert not problems, "BROKEN CONTROL, no finding about the zone:\n  " + "\n  ".join(problems)
    problems = problems_of_zone(tokyo["after"], TOKYO)
    assert not problems, "after the exit changed to London, the zone written for the context is not the one every surface reads:\n  " + "\n  ".join(problems) + "\nreadings: %r\nwhat each surface read at each look, in order: %r" % (tokyo["after"], tokyo["trail"])


# ------------------------------------------------------------------------------------------------------------ retail
def test_retail_goes_on_when_the_exit_changes_and_reads_the_same_on_every_surface(retail_reading):
    """Retail behind the gateway: the page loads, and also a new page after ``declare_exit``; every surface it has reads the zone of the machine, the same before, on the same page after, and on the new page, and they agree."""
    fail_if_blocked(*[blocked_in(retail_reading["blocked"], when) for when in ("before", "after", "new")])
    expected = values_of(retail_reading["before"]).get("top window", {})
    assert "zone" in expected, "retail read no zone at all: %r" % (retail_reading["before"],)
    carried = [port for port in retail_reading["carried"] if port in retail_reading["ports"]]
    assert carried, "BROKEN CONTROL, no finding about ours: the gateway carried no connection to the pages of the test (it carried %r, the pages are at %r), so retail was not behind it" % (retail_reading["carried"], retail_reading["ports"])
    problems = []
    for when, readings in (("before", retail_reading["before"]), ("after, same page", retail_reading["after_same_page"]), ("after, new page", retail_reading["after_new_page"])):
        for name, value in values_of(readings).items():
            if "zone" not in value:
                problems.append("%s, %s: no reading (%r)" % (when, name, value))
                continue
            for field in ZONE_FIELDS + LANGUAGE_FIELDS:
                if value[field] != expected[field]:
                    problems.append("%s, %s reads %s %r, the top window read %r before" % (when, name, field, value[field], expected[field]))
    assert not problems, "retail does not read one thing across the surfaces and the change of exit:\n  " + "\n  ".join(problems)


def test_the_zone_of_ours_follows_the_exit_and_the_one_of_retail_does_not(ours, retail_reading):
    """What wrapper-08 declares, measured here: ours reads another zone after the exit changed and retail does not; the language moves in neither."""
    fail_if_blocked(blocked_in(ours["blocked"], "before", ("top window",)), blocked_in(ours["blocked"], "after", ("top window",)),
                    blocked_in(retail_reading["blocked"], "before", ("top window",)), blocked_in(retail_reading["blocked"], "new", ("top window",)))
    ours_before, ours_after = values_of(ours["before"])["top window"], values_of(ours["after"])["top window"]
    retail_before, retail_after = values_of(retail_reading["before"])["top window"], values_of(retail_reading["after_new_page"])["top window"]
    seen = {"ours": FOLLOWS if ours_before["zone"] != ours_after["zone"] else STAYS, "retail": FOLLOWS if retail_before["zone"] != retail_after["zone"] else STAYS}
    problems = ["%s: declared that its zone %s, it %s (zone %r then %r)" % (who, DECLARED[who], seen[who], before["zone"], after["zone"])
                for who, before, after in (("ours", ours_before, ours_after), ("retail", retail_before, retail_after)) if seen[who] != DECLARED[who]]
    for who, before, after in (("ours", ours_before, ours_after), ("retail", retail_before, retail_after)):
        for field in LANGUAGE_FIELDS:
            if before[field] != after[field]:
                problems.append("%s: the %s moved from %r to %r, no difference is declared for it" % (who, field, before[field], after[field]))
    assert not problems, "the arms do not read what wrapper-08 declares for the zone:\n  " + "\n  ".join(problems)
