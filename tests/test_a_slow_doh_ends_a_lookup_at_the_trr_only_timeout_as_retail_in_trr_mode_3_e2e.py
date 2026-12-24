"""E2E: when the DoH answers slower than ``network.trr.request_timeout_mode_trronly_ms``, a page behind a SOCKS5 proxy loads as it does on the stock Firefox 159 behind the same proxy, and the browser gave up the DoH request at the timeout of TRR mode 3 (the cell ``doh.slow``).

What it proves. Our channel behind a proxy runs the same TRR mechanism as Mozilla's TRR channel for the timeout of a lookup: a DoH request not answered inside ``network.trr.request_timeout_mode_trronly_ms`` is given up at that timeout, with no fallback to the resolver of the machine, and the page then ends as on the stock browser behind the same proxy. Why the controls are retail in TRR mode 3 and not default retail: default retail has no DoH in its profile and resolves through the system or the proxy, so mode 3 with the lab's DoH provider is the only way to make retail use the same resolver as ours.
The reading of a page behind the proxy against the user at home, with no timeout pref, is the other cell of this file, ``test_a_slow_doh_reads_behind_a_proxy_as_at_home_in_trr_mode_3``: the same slow DoH, the default timeouts, ours against retail connected directly (the outcome of the load, the DNS phase and the time to the first byte).

What a site can read. A fetch of a name whose DNS answer comes late either loads or fails with a network error, and how long the page waited for either. In TRR mode 3 (``network.trr.mode`` 3, DoH only) a TRR request
that is not answered inside the timeout of that mode ends with a failure and there is no fallback to the resolver of the machine; the timeout of mode 3 is ``network.trr.request_timeout_mode_trronly_ms``
(default 30000), the other one, ``network.trr.request_timeout_ms`` (default 1500), is the timeout of the modes that fall back (modules/libpref/init/StaticPrefList.yaml:16240 and :16246). Behind a proxy that takes the
name the lookup of the DoH is not the end of the page: the name goes to the proxy once the DoH request ended, so the outcome of the fetch is the stock browser's behind the same proxy, and the timeout that ended the DoH
request is read from the request itself (below).

The stimulus. One lab (``_proxy_lab.Lab``, loopback only) whose FakeDoh holds every answer for the names of the zone ``DELAY_S`` seconds (``delay_names``, a named delay and never a wait), and one fetch from the
lab's page of a new name of the zone (``_proxy_lab.visit``, the visit of the DNS-time tests). The answer comes long after ``network.trr.request_timeout_mode_trronly_ms`` 1000 (``TIMEOUT_PREFS``, given to the arms that
use DoH, together with ``network.trr.request_timeout_ms`` 60000, which is longer than the delay).

The arms, retail Firefox 159 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip):
* ``retail, timeouts``: directly connected, resolving by DoH to the FakeDoh (``_proxy_lab.RETAIL_PREFS`` plus ``network.trr.mode`` 3 and the provider of the lab), given ``TIMEOUT_PREFS``: the control that mode 3 gives up
  at its own timeout;
* ``retail, defaults``: the same, given no timeout pref: the control that the slow DoH works and the name resolves;
* ``stock, behind the same proxy``: the stock browser with its default prefs and no TRR pref behind a SOCKS5 proxy of the lab of the same kind as ours (``_proxy_lab.stock_page``: ``RETAIL_PREFS`` and the prefs of the
  road, ``_dualstack_cells.retail_road_prefs``), the reference for the outcome;
* ``ours``: behind the SOCKS5 lab proxy, launched as the product launches it (the proxy goes to the core, the provider and the two prefs are its ``extra_prefs``: the core overlays ``extra_prefs`` on its prefs without
  refusing a ``network.trr.*`` one, ``invisible_core/prefs.py`` ``_apply_caller_overlay``).

The reading, per arm: the outcome class of the fetch, ``ok`` or ``error``, the seconds the test waited for it (printed, never judged by a number), and what the FakeDoh did with the type A question of the name: ``answered``
(the answer was sent to the client), ``cancelled`` (the client reset the stream, or closed the connection, before the answer: ``FakeDoh.cancelled_for``), or ``not asked``. The test waits for the FakeDoh to log one of
the two, with a deadline that is a declared guard (``DohOutcomeBlocked``), never an outcome.

The controls (``_stock_twin.BrokenControl`` otherwise, with every reading in the message: the lab or the reference is broken, and that says nothing about ours). ``retail, timeouts`` reads ``error`` and the DoH request
of the A question was cancelled (the failure is the timeout of mode 3, not a lookup that never reached the DoH); ``retail, defaults`` reads ``ok`` and the answer was sent; the stock browser behind the proxy reads ``ok``.
What the stock browser asked the DoH is printed and not judged: it does not use it.

The verdict. Ours reads the outcome class of the stock browser behind the same proxy, and the FakeDoh logged that ours cancelled the DoH request of the A question before the answer: the engine ended the request at
the timeout of mode 3 (1000 ms). On an engine that reads ``network.trr.request_timeout_ms`` for the DoH request of a proxied context, which is 60000 here, the answer is received after ``DELAY_S`` seconds and the test is red.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail), on the engine under test of the series' gate.
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional, Tuple

import pytest

import _dualstack_nimbus as nimbus
import _dualstack_proxies as dsp
import _proxy_lab as lab_of
import _trr_columns as shared
from _doh_servers import QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS
from test_a_new_name_costs_dns_time_behind_a_proxy_e2e import NAME_ROAD_TIMES
from _proxy_lab import Lab, _retail_driver, ours_page, retail_page, stock_page, visit
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: The seconds the FakeDoh holds every answer of the zone: the stimulus, a named delay, far after the timeout of mode 3.
DELAY_S = 5.0
#: The two prefs the DoH arms are given (cell ``doh.slow``): the timeout of the modes that fall back is longer than the delay, the one of mode 3 is shorter than it.
TIMEOUT_PREFS: Dict[str, Any] = {"network.trr.request_timeout_ms": 60000, "network.trr.request_timeout_mode_trronly_ms": 1000}
#: The guard of the wait for the FakeDoh to log what became of the A question, in seconds: an anti-block guard and nothing else (the hold ends by itself after ``DELAY_S``). When it ends the test is red as ``DohOutcomeBlocked``.
DOH_OUTCOME_GUARD_S = lab_of.FETCH_DEADLINE_S


class DohOutcomeBlocked(AssertionError):
    """BLOCKED: the FakeDoh logged neither an answer nor a cancellation of the A question within ``DOH_OUTCOME_GUARD_S``. The test is red under this name and no outcome of the comparison is read from it."""


def _arm(lab: Lab, evaluate: Any, pause: Any) -> Dict[str, Any]:
    """One fetch of a new name of the zone: its outcome class, the seconds the test waited, and what the FakeDoh did with the type A question of the name: ``answered``, ``cancelled`` or ``not asked``."""
    began = time.perf_counter()
    reading = visit(lab, evaluate, pause)
    seconds = time.perf_counter() - began
    name = lab_of.host_of(reading["url"])
    doh = "not asked"
    if lab.doh.queries_for(name, QTYPE_A):
        if not wait_until(lambda: lab.doh.cancelled_for(name, QTYPE_A) or lab.doh.answers_for(name, QTYPE_A), DOH_OUTCOME_GUARD_S, pause):
            raise DohOutcomeBlocked("BLOCKED, no outcome of the comparison: the FakeDoh logged neither an answer nor a cancellation of the A question of %s within the guard of %d s (DOH_OUTCOME_GUARD_S)" % (name, DOH_OUTCOME_GUARD_S))
        doh = "cancelled" if lab.doh.cancelled_for(name, QTYPE_A) else "answered"
    return {"class": "error" if "error" in reading else "ok", "seconds": seconds, "doh": doh, "page": reading.get("error", ""), "url": reading["url"], "began": began}


def _line(label: str, reading: Dict[str, Any]) -> str:
    return "%s: %s after %.2f s, the A question of the DoH: %s%s" % (label, reading["class"], reading["seconds"], reading["doh"], " (%s)" % reading["page"] if reading["page"] else "")


def test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_behind_a_proxy_as_retail_does(tmp_path):
    lab = Lab(tmp_path, DELAY_S)
    try:
        readings: Dict[str, Dict[str, Any]] = {}
        with retail_page(lab, prefs=TIMEOUT_PREFS) as (evaluate, pause):
            readings["retail, timeouts"] = _arm(lab, evaluate, pause)
        with retail_page(lab) as (evaluate, pause):
            readings["retail, defaults"] = _arm(lab, evaluate, pause)
        with stock_page(lab, "socks5") as (evaluate, pause, _stock_proxy):
            readings["stock, behind the same proxy"] = _arm(lab, evaluate, pause)
        labels = ("retail, timeouts", "retail, defaults", "stock, behind the same proxy")
        listing = "; ".join(_line(label, readings[label]) for label in labels)
        if readings["retail, timeouts"]["class"] != "error" or readings["retail, timeouts"]["doh"] != "cancelled" or readings["retail, defaults"]["class"] != "ok" or readings["retail, defaults"]["doh"] != "answered" \
                or readings["stock, behind the same proxy"]["class"] != "ok":
            raise BrokenControl("retail Firefox 159 in TRR mode 3 did not cancel the DoH request that the DoH answers after %.0f s when network.trr.request_timeout_mode_trronly_ms is 1000 (and fail the page), or did not "
                                "load it and receive the answer with the defaults, or the stock browser did not load the page behind the SOCKS5 proxy of the lab, so the lab or the reference is broken and this says nothing about ours. %s"
                                % (DELAY_S, listing))
        trust_model = lab.trust_model()
        # The road of ours is the one of the stock arm: the stock browser sends the NAME to the proxy and asks the DoH for nothing, and the cell is about the TRR channel of the name road ending its request at the timeout of mode 3. ``exit_ip`` None: the
        # proxy declares no exit, the core measures none and the engine takes the name road (``ROADS["name"]`` of the cell below). The default of ``ours_page`` is the exit of the lab, the address road, where the name never reaches the DoH.
        with ours_page(lab, "socks5", trust_model, tmp_path, extra_prefs=TIMEOUT_PREFS, exit_ip=None) as (evaluate, pause, _proxy):
            readings["ours"] = _arm(lab, evaluate, pause)
        stock = readings["stock, behind the same proxy"]
        ours = readings["ours"]
        assert ours["class"] == stock["class"], ("ours behind a SOCKS5 proxy read the outcome %s where the stock browser behind the same proxy reads %s. %s; %s" % (ours["class"], stock["class"], listing, _line("ours", ours)))
        assert ours["doh"] == "cancelled", ("ours behind a SOCKS5 proxy did not cancel the DoH request of the A question before the answer that comes after %.0f s (FakeDoh: %s): the engine read a timeout longer than "
                                            "network.trr.request_timeout_mode_trronly_ms (1000 ms), network.trr.request_timeout_ms (60000 ms) or none, where retail in TRR mode 3 cancels at the first. %s; %s"
                                            % (DELAY_S, ours["doh"], listing, _line("ours", ours)))
    finally:
        lab.close()


# ============================================================================================================ ours against the user at home
#: The prefs both browsers of the cell get besides the provider of the lab: Happy Eyeballs on, as the cells of the matrix give it to both sides (``_dualstack_matrix.HAPPY_EYEBALLS``, ``tests/_dualstack_matrix.py:122``, taken by ``HE_PREFS``
#: of the cells that need it and put on both browsers by ``_dualstack_cells.side_prefs``, ``tests/_dualstack_cells.py:504-506``). It is off in a release build (modules/libpref/init/StaticPrefList.yaml:17339) and Nimbus turns it on for a
#: retail user (``tests/_dualstack_cells.py``, "THE MODEL"), so the user at home is read with it on.
HAPPY_EYEBALLS_PREF = "network.http.happy_eyeballs_enabled"
HAPPY_EYEBALLS = {HAPPY_EYEBALLS_PREF: True}
#: What the browser of home holds before the visit, read from chrome scope: Happy Eyeballs, whether it is a pref of the user, and the mode and the URI of the TRR (the form of ``READ_JS`` of the cell of the DoH questions, ``tests/test_the_doh_questions_of_a_visit_behind_a_proxy_are_the_ones_retail_asks_direct_per_host_and_type_e2e.py``).
READ_JS = """
return JSON.stringify({
  happyEyeballs: Services.prefs.getBoolPref("network.http.happy_eyeballs_enabled"),
  onUserBranch: Services.prefs.prefHasUserValue("network.http.happy_eyeballs_enabled"),
  mode: Services.prefs.getIntPref("network.trr.mode"),
  uri: Services.prefs.getStringPref("network.trr.uri"),
});
"""
#: What the user at home is given: the two checks of the network at the value of a retail user's Firefox (``_trr_columns.RETAIL_USER_PREFS``, ``tests/_trr_columns.py:25-28``: they decide whether a channel asks the HTTPS record of its origin) and Happy Eyeballs.
HOME_PREFS: Dict[str, Any] = dict(shared.RETAIL_USER_PREFS, **HAPPY_EYEBALLS)
DELAY_MS = DELAY_S * 1000.0
#: The tolerance of the cells of the lab that read a time of a lookup, one millisecond: the browser clamps these timings to one millisecond, and a held time reads as ``DELAY_MS - 1`` at the least (``tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py:35``, ``DELAY_MS - 1`` in
#: ``_other_outcome``, :226-231); it is the tick of the clock of a page (``TICK_MS`` of ``tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py:152``: ``privacy.resistFingerprinting.reduceTimerPrecision.microseconds`` 1000,
#: modules/libpref/init/StaticPrefList.yaml:18372-18374, toolkit/components/resistfingerprinting/nsRFPService.cpp:548-555).
CLAMP_MS = 1.0
#: The ceiling of the first byte of ours, as a ratio of the first byte of home read in the same run: ``ours <= home * SERIAL_RATIO``. The reading it is there to catch is a first byte of two waits of the stimulus (``DELAY_S`` each) against the one of home (engine 77,
#: gate-only 50643700903: 10085 ms against 5060 ms, a ratio of 2.00); 1.5 is the middle between one wait (home) and two, and it holds under any load because it scales with home. A bound against a value measured in the same run and scaled is
#: not an absolute limit (``tests/_e2e_clocks.py:14-16``, rule ``bound``).
SERIAL_RATIO = 1.5
#: How many fetches of a new name the user at home is read for: the first one is the reading every other check of the cell is judged by, the others are the sample the window of ``connectStart - domainLookupEnd`` is derived from (``_window``).
HOME_READINGS = 3
#: The three outcomes of a fetch that opens the connection (``_other_outcome`` of the DNS-time cell, the same numbers with ``DELAY_MS`` of this file).
PREFETCH_TIMES, CONNECTION_TIMES, LATE_TIMES = "the prefetch's times", "the connection's times", "the times of a lookup that started late"
#: The cases of the cell: ``{case: (kind of the lab proxy, the exit it declares, the ATYP the CONNECTs to the site must carry or None for a proxy that has none, the road of the engine)}``. ``address``: a SOCKS5 proxy that declares the exit of the lab
#: (``_proxy_lab.EXIT``), answers the exit echoes and tunnels every form, so the core measures the exit and the engine takes the ADDRESS road (the common one in production, the CONNECT carries an address). ``name``: a SOCKS5 proxy that declares no exit (None)
#: and refuses the echoes, so the core measures nothing, every form is ``unmeasured`` and the engine takes the NAME road (the CONNECT carries the name). ``http`` and ``https``: the HTTP and the HTTPS proxy of the lab with the exit of the lab, as the cell of the DNS time
#: gives them (``test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py``, ``ours_page(lab, kind, ...)``): they hold the transaction of every road, their CONNECT has no ATYP, and the only form of the CONNECT the case checks is that the proxy recorded one to the site.
ROADS = {"address": ("socks5", lab_of.EXIT, (dsp.ATYP_V4, dsp.ATYP_V6), "address"), "name": ("socks5", None, (dsp.ATYP_NAME,), "name"),
         "http": ("http", lab_of.EXIT, None, "address"), "https": ("https", lab_of.EXIT, None, "address")}

#: What a page reads of the fetch: its Resource Timing entry (the lab sends ``Timing-Allow-Origin``), ``startTime`` (the fetch begins), the lookup and the first byte of the response.
_ENTRY = "(() => { const e = performance.getEntriesByName(%s)[0]; return e ? {start: e.startTime, ds: e.domainLookupStart, de: e.domainLookupEnd, cs: e.connectStart, rs: e.responseStart} : null; })()"


def _arrivals(lab: Lab, reading: Dict[str, Any]) -> Dict[str, List[float]]:
    """The instants, in ms after the test began the fetch (``began`` of ``_arm``, the clock of the FakeDoh), at which the FakeDoh received each question of the page's name, per type: ``A``, ``AAAA`` and ``HTTPS`` (the question of ``_<port>._https.<name>``), in the order they arrived.
    Only what had arrived when the page ended the fetch: a question that comes after is not in it. Recorded as evidence and never judged."""
    url = reading["url"]
    name, port = lab_of.host_of(url), int(url.rsplit(":", 1)[1].split("/")[0])
    asked = {"A": (name, QTYPE_A), "AAAA": (name, QTYPE_AAAA), "HTTPS": ("_%d._https.%s" % (port, name), QTYPE_HTTPS)}
    return {label: [round((at - reading["began"]) * 1000.0, 1) for at in lab.doh.arrived_at(*key)] for label, key in asked.items()}


def _timed_arm(lab: Lab, evaluate: Any, pause: Any) -> Dict[str, Any]:
    """``_arm`` plus the numbers of the entry of the fetch: ``gap`` (``domainLookupStart - startTime``), ``dns`` (``domainLookupEnd - domainLookupStart``), ``ttfb`` (``responseStart - startTime``) and ``after_dns`` (``connectStart - domainLookupEnd``); None when the fetch failed or has no entry;
    ``https``, whether the FakeDoh received the type 65 question of the name; and ``arrivals`` (``_arrivals``)."""
    reading = _arm(lab, evaluate, pause)
    entry = evaluate(_ENTRY % json.dumps(reading["url"])) if reading["class"] == "ok" else None
    reading.update(gap=entry["ds"] - entry["start"] if entry else None, dns=entry["de"] - entry["ds"] if entry else None, ttfb=entry["rs"] - entry["start"] if entry else None,
                   after_dns=entry["cs"] - entry["de"] if entry else None, https=lab_of.asked_the_https_record(lab, reading["url"]), arrivals=_arrivals(lab, reading))
    return reading


def _window(readings: List[float]) -> Tuple[float, float]:
    """The window ``connectStart - domainLookupEnd`` of ours must fall in, derived from the readings of the user at home in the same run: from the least of them less the clamp of the clock of a page (``CLAMP_MS``) to the most of them plus the spread of
    them plus the clamp. The two sides are not the same on purpose: the defect it is there to catch is ours reading LESS than every reading of home (the lookup ended and the connection started at the same instant), so the floor is as tight as the clock allows; a load on the
    machine only ever ADDS delay between the end of the lookup and the start of the connection, so the ceiling takes the spread that home itself shows. No number written by hand: both ends are made of what home read in this run."""
    low, high = min(readings), max(readings)
    return low - CLAMP_MS, high + (high - low) + CLAMP_MS


def _outcome(reading: Dict[str, Any], road: Optional[str] = None) -> Optional[str]:
    """The outcome of the lookup of a fetch, as ``_other_outcome`` of the DNS-time cell gives it with ``DELAY_MS`` the delay of the FakeDoh: the prefetch's times (``dns >= DELAY_MS - 1`` and ``gap < DELAY_MS``), the connection's times
    (``gap + dns >= DELAY_MS - 1`` and ``dns < DELAY_MS - 1``), the times of a lookup that started late (``dns >= DELAY_MS - 1`` and ``gap >= DELAY_MS``); None when the held time is nowhere (a lookup that took the delay and a page that reads none of it). Which
    of the first two a visit gets is a race between threads of Firefox that retail itself loses in some visits (``nsHttpChannel.cpp:10426-10434``), so a visit is judged by the set of the three, which retail connected directly gives. With ``road`` "name" (and only there, never for home) a fourth outcome is admitted, the one of ``NAME_ROAD_DIFFERENCE`` of the DNS-time cell
    (``tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py:61`` and :132, applied by ``_is_the_name_road_numbers`` at :209): ``dns <= 1`` (``CLAMP_MS``) and ``gap + dns < DELAY_MS - 1``, ``NAME_ROAD_TIMES``; the function of that file reads its own ``DELAY_MS`` (60 ms), so the
    same form is written here with the one of this file. On the address road, and for every other number, the held time that is nowhere is None."""
    if reading["dns"] is None:
        return None
    floor = DELAY_MS - CLAMP_MS
    if reading["dns"] >= floor and reading["gap"] < DELAY_MS:
        return PREFETCH_TIMES
    if reading["gap"] + reading["dns"] >= floor and reading["dns"] < floor:
        return CONNECTION_TIMES
    if reading["dns"] >= floor and reading["gap"] >= DELAY_MS:
        return LATE_TIMES
    if road == "name" and reading["dns"] <= CLAMP_MS and reading["gap"] + reading["dns"] < floor:
        return NAME_ROAD_TIMES
    return None


def _numbers(label: str, reading: Dict[str, Any], road: Optional[str] = None) -> str:
    text = "%s: %s" % (label, _line_of(reading))
    if reading["dns"] is None:
        return text
    return text + "; gap %.1f ms, dns %.1f ms, connectStart - domainLookupEnd %.1f ms, first byte %.1f ms -> %s; the HTTPS record question: %s; the questions reached the FakeDoh at (ms after the fetch began) %s" \
        % (reading["gap"], reading["dns"], reading["after_dns"], reading["ttfb"], _outcome(reading, road) or "the held time is nowhere", "received" if reading["https"] else "never received", json.dumps(reading["arrivals"]))


def _record(record_property: Any, who: str, reading: Dict[str, Any]) -> None:
    """The numbers of an arm in the report of the run, green or red: the outcome, ``gap``, ``dns``, ``connectStart - domainLookupEnd`` and the first byte in ms, whether the FakeDoh had the HTTPS record question of the name, and the instants at which each question of the name reached the FakeDoh (``_arrivals``)."""
    record_property("%s_outcome_of_the_load" % who, reading["class"])
    for key, name in (("gap", "gap_ms"), ("dns", "dns_ms"), ("after_dns", "connect_start_minus_domain_lookup_end_ms"), ("ttfb", "first_byte_ms")):
        record_property("%s_%s" % (who, name), None if reading[key] is None else round(reading[key], 1))
    record_property("%s_the_https_record_question_was_asked" % who, reading["https"])
    record_property("%s_the_questions_reached_the_fakedoh_at_ms" % who, json.dumps(reading["arrivals"]))


def _line_of(reading: Dict[str, Any]) -> str:
    return "%s, the A question of the DoH: %s%s" % (reading["class"], reading["doh"], " (%s)" % reading["page"] if reading["page"] else "")


@pytest.fixture(scope="module")
def slow_lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("slow-home"), DELAY_S)
    yield made
    made.close()


@pytest.fixture(scope="module")
def home(slow_lab):
    """The user at home: retail Firefox 159 connected directly, TRR mode 3 to the slow FakeDoh, the default timeouts, ``HOME_PREFS``. Read once for the cases of the module, with what the browser holds before the visit (``read``, ``READ_JS``): the first fetch is the reading the cell judges by, and ``readings`` holds it and ``HOME_READINGS - 1`` more fetches of new names of the same browser, the sample the window of ``connectStart - domainLookupEnd`` comes from."""
    with _retail_driver(slow_lab, prefs=HOME_PREFS) as (driver, pause):
        driver.goto(slow_lab.page_url())
        read = driver.chrome.script(READ_JS, ())
        first = _timed_arm(slow_lab, driver.eval, pause)
        more = [_timed_arm(slow_lab, driver.eval, pause) for _ in range(HOME_READINGS - 1)]
        return dict(first, read=read, readings=[first] + more)


@pytest.mark.parametrize("road", sorted(ROADS))
def test_a_slow_doh_reads_behind_a_proxy_as_at_home_in_trr_mode_3(road, slow_lab, home, tmp_path, record_property):
    """A fetch of a new name whose DoH answer comes ``DELAY_S`` seconds late, from a page behind a proxy (SOCKS5 on its two roads, HTTP and HTTPS), reads what the same fetch reads at home (the cell ``doh.slow.home``): the page loads, the held time is in the lookup it reads, the first byte comes after it, once, and the connection starts after the lookup ended as it does at home.

    The arms. Home (``home``): retail Firefox 159 connected DIRECTLY, ``network.trr.mode`` 3 and the provider of the lab, the model of a user at the exit (the docstring of ``tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py``: "the model of a user at the exit"), Happy Eyeballs
    on as a pref of the user (``HAPPY_EYEBALLS``, the pref the cells of the matrix give both sides) and NO timeout pref: the defaults are 30000 ms for ``network.trr.request_timeout_mode_trronly_ms`` and 1500 ms for ``network.trr.request_timeout_ms``
    (modules/libpref/init/StaticPrefList.yaml:16240 and :16246), and ``DELAY_S`` (5 s) is under the first, so the DoH request ends with its answer and the page loads. Ours (``_proxy_lab.ours_page``): launched as the product launches it behind the SOCKS5 proxy of the lab (the
    proxy goes to the core, the provider and Happy Eyeballs are its ``extra_prefs``), once in each case of ``ROADS``: the two roads of the engine behind a SOCKS5 proxy, chosen by the exit the core measured (the ADDRESS road, the CONNECT carries an address, and the NAME road, it carries the name),
    and the HTTP and the HTTPS proxy of the lab, which hold the transaction of every road; the lab proxy's record of the CONNECTs to the site must say that the case ran (the ATYP of its road behind SOCKS5, one CONNECT to the site behind the others), else it is a failure of the lab and never a finding about ours. The cell of the timeout, in this file, compares ours with retail behind the same proxy; this one compares ours with the user at home.

    Why TRR mode 3 is the mode of home. The core leaves the global mode at Firefox's default, 0 (``invisible_core/prefs.py:455-463``, the comment of the DoH prefs, and :473-474 for the provider), and the engine decides the mode of each lookup from its context: a context with a
    proxy resolves TRR_ONLY, mode 3, with no fallback to the resolver of the machine (``network/doh/src/netwerk/dns/StealthSessionResolver.h:26-37`` of the engine). So the lookups of ours behind a proxy are mode 3, and the control that does the same lookup without a proxy is
    retail in mode 3 with the same provider; default retail has no DoH and would resolve with the resolver of the machine.

    What the code compares, per arm, of its fetch of a new name (Resource Timing, ``startTime`` the beginning of the fetch):
    * the outcome of the load, ``ok`` or ``error``: ours loads as home does;
    * the first byte (``responseStart - startTime``): at or after the floor ``DELAY_MS - CLAMP_MS`` in ours as at home (``CLAMP_MS`` is the one millisecond clamp of the timings of the page, the ``DELAY_MS - 1`` of the DNS-time cell), and at most ``SERIAL_RATIO`` (1.5) times the first
      byte of home read in the same run, so that a first byte of two waits of the stimulus against the one of home is red whatever the load of the machine;
    * the DNS phase (``dns = domainLookupEnd - domainLookupStart``, with ``gap = domainLookupStart - startTime`` beside it): only whether the pair is one of the three forms that retail connected directly gives (``_outcome``: the prefetch's times, the connection's times, the times of a
      lookup that started late; which of the first two a visit gets is a race of Firefox that retail loses in some visits), where a lookup that took ``DELAY_MS`` and a page that reads none of it is red. On the NAME road only, a fourth form is admitted, the numbers of ``NAME_ROAD_TIMES`` of the
      DNS-time cell (``dns <= CLAMP_MS`` and ``gap + dns < DELAY_MS - CLAMP_MS``: ``NAME_ROAD_DIFFERENCE`` and ``_is_the_name_road_numbers``, ``tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py:61``, :132 and :209); never on the address road and never at home.
    * the start of the connection (``connectStart - domainLookupEnd``, ``after_dns``): at home the connection starts some milliseconds after the lookup ended; ours must read a value inside the window ``_window`` derives from ``HOME_READINGS`` fetches of home read in the same run (the least of
      them less the clamp, up to the most of them plus their spread plus the clamp), so that a connection that starts at the very instant the lookup ended, where home reads a delay, is red, and no number is written by hand.
    On the address road (and behind the HTTP and the HTTPS proxy) a load of ours whose A question the FakeDoh never received is red: ours reached the address without asking the DoH for it. The numbers of both arms, whether the FakeDoh received the HTTPS record question of each, and the
    instants at which each question of the name (A, AAAA, HTTPS) reached the FakeDoh, in ms after the fetch began (``_arrivals``: recorded, never judged), are in the message of every case and in the report of the run (``record_property``), green or red.

    The controls (``BrokenControl`` otherwise: the lab or the reference is broken and that says nothing about ours). Home reads Happy Eyeballs true as a pref of the user, TRR mode 3 and the URI of the lab before the visit (``READ_JS``, from chrome scope); it loads, the FakeDoh answered its A question,
    its outcome is one of the three forms and its first byte is at or after ``DELAY_MS - CLAMP_MS`` and under ``DELAY_MS * SERIAL_RATIO``: one wait of the stimulus, never widened. Ours: the ``user.js`` the core wrote in its profile (``_proxy_lab.py:941``, ``profile-socks5`` in the directory of
    the test) holds Happy Eyeballs true before the visit. LIMIT, as in the cell of the DoH questions: for ours what is read is that file and not the running browser, so the cell does not prove that the browser of ours holds the pref. A load of ours whose A question the FakeDoh did not answer (never asked on the NAME road, or cancelled on either road) is a failure of the lab:
    the case did not run the lookup it is about.

    On engine 76 the cell was green on the two roads of SOCKS5 (first byte of ours over first byte of home 0.99 to 1.0, the HTTPS record question asked in both arms; run 50555919487, part 3 on Linux and Windows). On engine 77 the case ``name`` read a first byte of 10085 ms against 5060 ms of home (a
    ratio of 2.00, gate-only 50643700903, FAILED by assertion on Linux and Windows): the registry row of this regression (ci/regressions.json) is that case. The cases ``http`` and ``https`` were added to read what the other proxies that hold the transaction do on the same engine.

    Where it runs. Part 3 of the jobs ``e2e-network-cells`` (Linux) and ``e2e-network-cells-windows`` of ``.github/workflows/e2e.yml``, on the published engine, and the row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail), on the engine under test of the series' gate.
    """
    arm_home = home
    listing = _numbers("home", arm_home)
    _record(record_property, "home", arm_home)
    read = arm_home["read"]
    if read["happyEyeballs"] is not True or read["onUserBranch"] is not True or read["mode"] != 3 or read["uri"] != slow_lab.provider_prefs()["network.trr.uri"]:
        raise BrokenControl("retail Firefox 159 was given %s true as a pref of the user, TRR mode 3 and the URI %s, and reads %r before the visit, so the reference is broken and this says nothing about ours. %s" % (HAPPY_EYEBALLS_PREF, slow_lab.provider_prefs()["network.trr.uri"], read, listing))
    if arm_home["class"] != "ok" or arm_home["doh"] != "answered" or _outcome(arm_home) is None or arm_home["ttfb"] < DELAY_MS - CLAMP_MS or arm_home["ttfb"] >= DELAY_MS * SERIAL_RATIO:
        raise BrokenControl("retail Firefox 159 connected directly in TRR mode 3 to a FakeDoh that holds every answer %.0f s, with the default timeouts, did not load the page, or the FakeDoh did not send the answer of the A question, or the page read neither the held time in its lookup "
                            "nor a first byte in [%.0f ms, %.0f ms) (one wait of the stimulus), so the lab or the reference is broken and this says nothing about ours. %s" % (DELAY_S, DELAY_MS - CLAMP_MS, DELAY_MS * SERIAL_RATIO, listing))
    if any(reading["class"] != "ok" or reading["after_dns"] is None for reading in arm_home["readings"]):
        raise BrokenControl("retail Firefox 159 connected directly in TRR mode 3 to a FakeDoh that holds every answer %.0f s did not load one of its %d fetches of a new name or gave no entry of Resource Timing for it, so the window of connectStart - domainLookupEnd cannot be derived "
                            "and the reference is broken, and this says nothing about ours. %s" % (DELAY_S, HOME_READINGS, "; ".join(_numbers("home", reading) for reading in arm_home["readings"])))
    kind, exit_ip, atyps, engine_road = ROADS[road]
    window = _window([reading["after_dns"] for reading in arm_home["readings"]])
    with ours_page(slow_lab, kind, slow_lab.trust_model(), tmp_path, extra_prefs=HAPPY_EYEBALLS, exit_ip=exit_ip) as (evaluate, pause, proxy):
        written = nimbus.pref_value_in_prefs_js(tmp_path / ("profile-" + kind) / "user.js", HAPPY_EYEBALLS_PREF)
        if written is not True:
            raise BrokenControl("the user.js the core wrote in the profile of ours holds %s as %r, and the control gives it true, so this says nothing about ours. %s" % (HAPPY_EYEBALLS_PREF, written, listing))
        ours = _timed_arm(slow_lab, evaluate, pause)
        connects = [r for r in proxy.records if r.get("command") == "CONNECT" and r.get("port") == slow_lab.site_port]
    listing += "; " + _numbers("ours, case %s" % road, ours, engine_road)
    _record(record_property, "ours", ours)
    if ours["class"] == "ok" and arm_home["ttfb"]:
        record_property("ours_first_byte_over_home_first_byte", round(ours["ttfb"] / arm_home["ttfb"], 2))
    if not connects or (atyps is not None and any(r.get("atyp") not in atyps for r in connects)):
        pytest.fail("LAB FAILURE, no finding about ours: the case did not run the %s case (the CONNECTs to the site recorded by the proxy carry the ATYP %s). %s" % (road, [r.get("atyp") for r in connects], listing), pytrace=False)
    never_asked = engine_road == "address" and ours["doh"] == "not asked"
    if ours["class"] == "ok" and ours["doh"] != "answered" and not never_asked:
        pytest.fail("LAB FAILURE, no finding about ours: the FakeDoh did not send the answer of the A question of the page's fetch (%s), so ours did not run the lookup by DoH the case is about. %s" % (ours["doh"], listing), pytrace=False)
    problems = []
    if ours["class"] != arm_home["class"]:
        problems.append("the fetch of ours ended %s where it ends ok at home" % ours["class"])
    else:
        if never_asked:
            problems.append("ours loaded the page on the address road with the address and without asking the DoH for it: the FakeDoh never received the A question of the name")
        if _outcome(ours, engine_road) is None:
            problems.append("the lookup of ours took the delay of the DoH (%.0f ms) and the page reads none of it: gap %.1f ms and dns %.1f ms are both under %.0f ms (DELAY_MS - CLAMP_MS), where at home one of the three outcomes holds it" % (DELAY_MS, ours["gap"], ours["dns"], DELAY_MS - CLAMP_MS))
        if ours["ttfb"] > arm_home["ttfb"] * SERIAL_RATIO:
            problems.append("the first byte of ours came %.1f ms after the start of the fetch and that of home %.1f ms, a ratio of %.2f over the ceiling %.2f (SERIAL_RATIO) of the first byte of home read in the same run"
                            % (ours["ttfb"], arm_home["ttfb"], ours["ttfb"] / arm_home["ttfb"], SERIAL_RATIO))
        if ours["ttfb"] < DELAY_MS - CLAMP_MS:
            problems.append("the first byte of ours came %.1f ms after the start of the fetch, before the answer of the DoH (%.0f ms), where at home it comes after it" % (ours["ttfb"], DELAY_MS))
        if ours["after_dns"] is None or not window[0] <= ours["after_dns"] <= window[1]:
            problems.append("the connection of ours started %s ms after the lookup ended (connectStart - domainLookupEnd), outside the window [%.1f ms, %.1f ms] that the %d fetches of home read in the same run give (%s ms)"
                            % ("?" if ours["after_dns"] is None else "%.1f" % ours["after_dns"], window[0], window[1], HOME_READINGS, ", ".join("%.1f" % reading["after_dns"] for reading in arm_home["readings"])))
    assert not problems, "ours behind a proxy in the case %s does not read what the user at home reads on a slow DoH: %s. %s" % (road, "; ".join(problems), listing)
