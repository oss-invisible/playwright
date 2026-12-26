"""E2E: behind a proxy the lookup of a name holds the new connection that needs it, not the request, and is that connection's DNS phase, as on retail connected directly.

What a page reads in Resource Timing. Retail Firefox 159 connected directly looks the name up when the request starts (the prefetch of the channel), and when that lookup
ended before ``connectStart`` its times replace the ones of the connection (netwerk/protocol/http/nsHttpChannel.cpp:10430). So a request that waited for one of the six
connections of its host reads the lookup, then a wait, then ``connectStart``. Of 12 requests of one new name started together, the pairs (requests with a DNS phase of a
lookup, requests with a wait before ``connectStart``) that retail gave: on Linux (12, 6) 90 times of 90; on Windows (12, 6) 239 times of 240 and (6, 0) once
(``_dns_wait_rule.STUDIED``). A request that finds an open connection to its host waits for no lookup at all, even when the record of the name has expired.

The stimulus. The FakeDoh holds every answer for the names of the zone ``DELAY_S`` and the site keeps each request on the closing path ``HOLD_S`` before it answers and
closes: two named delays, each judged at its half: a DNS phase of a lookup from half of ``DELAY_S``, a wait for a connection from half of ``HOLD_S``. Loopback only, as the rest of the lab.

The arms: retail Firefox 159 connected directly with DNS over HTTPS to the same FakeDoh (the control), and ours behind an HTTP proxy, a SOCKS5 proxy whose exit the core
measured (the address road) and a SOCKS5 proxy whose road is not measured (the name road).
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List

import pytest

from _stock_twin import BrokenControl

import _dns_wait_rule
import _doh_servers
import _proxy_lab as lab_of
from _proxy_lab import Lab, ours_page, retail_page, stock_page, visit
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

DELAY_S = 0.5
#: Long beside a stall of the machine. The wait a queued request reads is this hold less the time by which the end of its lookup is written late: 200 ms with the main thread busy
#: (run 51876814581, job 160386732642: a lookup of 515 ms read as 705-714, so a hold of 0.3 s left 122-125 ms of wait).
HOLD_S = 1.0
#: A wait a page reads as one: half of the time the site holds a request, which is what a queued request waits for a free connection.
WAIT_MS = HOLD_S * 1000 / 2
#: A DNS phase a page reads as a lookup: half of the time the FakeDoh holds its answer, a cached name costs nothing.
LOOKUP_MS = DELAY_S * 1000 / 2
REQUESTS = 12
#: The first engine whose lookup holds the new connection and not the request. On an older engine the arms run and print what they read, and only the lab is judged.
FIXED_IN = "firefox-78"
ARMS = {"http": ("http", {}), "socks5": ("socks5", {}), "socks5-name": ("socks5", {"exit_ip": None})}

_START = "(() => { const urls = %s; urls.forEach((u) => window.__visit(u)); return true; })()"
_READ = """(() => {
  const urls = %s;
  if (!urls.every((u) => window.__failed[u] || (window.__done[u] && performance.getEntriesByName(u)[0]))) return null;
  return urls.map((u) => {
    if (window.__failed[u]) return {error: window.__failed[u]};
    const e = performance.getEntriesByName(u)[0];
    return {opened: e.connectEnd > e.connectStart, wait: e.connectStart - e.domainLookupEnd, dns: e.domainLookupEnd - e.domainLookupStart,
            connect: e.connectEnd - e.connectStart, held: e.requestStart - e.startTime};
  });
})()"""


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("dns-wait"), DELAY_S)
    made.closing_hold_s = HOLD_S
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    return lab.trust_model()


def _together(lab: Lab, evaluate: Any, pause: Any) -> List[Dict[str, Any]]:
    """What the page read of ``REQUESTS`` requests of one new name, started in one task, to the path that closes its connection."""
    base = lab.new_url().rsplit("/", 1)[0]
    urls = ["%s%s?%d" % (base, lab_of.CLOSING_PATH, n) for n in range(REQUESTS)]
    evaluate(_START % json.dumps(urls))
    seen: List[Any] = []

    def done() -> bool:
        seen[:] = [evaluate(_READ % json.dumps(urls))]
        return seen[0] is not None

    if not wait_until(done, lab_of.FETCH_DEADLINE_S, pause):
        pytest.fail("LAB FAILURE, no finding: the %d requests of %s did not end within %s s" % (REQUESTS, base, lab_of.FETCH_DEADLINE_S), pytrace=False)
    return seen[0]


def _lines(readings: List[Dict[str, Any]]) -> str:
    return "\n  " + "\n  ".join(json.dumps(r, sort_keys=True) for r in readings)


def _failed(readings: List[Dict[str, Any]]) -> bool:
    return any("error" in r for r in readings)


def _opened(readings: List[Dict[str, Any]]) -> List[int]:
    return [n for n, r in enumerate(readings) if r.get("opened")]


def _waiting(readings: List[Dict[str, Any]]) -> List[int]:
    return [n for n, r in enumerate(readings) if r.get("wait", 0) >= WAIT_MS]


def _looked_up(readings: List[Dict[str, Any]]) -> List[int]:
    """The requests whose DNS phase is one a page reads as a lookup: the FakeDoh holds its answer for ``DELAY_S``, a cached name costs nothing."""
    return [n for n, r in enumerate(readings) if r.get("dns", 0) >= LOOKUP_MS]


def _several(lab: Lab, evaluate: Any, pause: Any) -> List[List[Dict[str, Any]]]:
    """``_dns_wait_rule.READINGS`` readings of ``_together``, each of a new name."""
    return [_together(lab, evaluate, pause) for _ in range(_dns_wait_rule.READINGS)]


def _outcome(readings: List[Dict[str, Any]]) -> "_dns_wait_rule.Outcome":
    return len(_looked_up(readings)), len(_waiting(readings))


@pytest.fixture(scope="module")
def retail_readings(lab):
    with retail_page(lab) as (evaluate, pause):
        return _several(lab, evaluate, pause)


@pytest.mark.parametrize("arm", sorted(ARMS))
def test_a_connection_starts_when_the_lookup_of_its_name_ends(arm, lab, retail_readings, trust_model, engine_reaches, tmp_path):
    """``READINGS`` readings of ``REQUESTS`` requests of a new name to a site that closes each connection: ours has the most frequent outcome of retail, and no outcome retail never gave."""
    fixed = engine_reaches(FIXED_IN)
    for reading in retail_readings:
        if _failed(reading) or not _opened(reading):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 connected directly does not end the %d requests with a new connection among them:%s"
                                % (REQUESTS, _lines(reading)))
    kind, options = ARMS[arm]
    with ours_page(lab, kind, trust_model, tmp_path, **options) as (evaluate, pause, _proxy):
        ours = _several(lab, evaluate, pause)
    for reading in ours:
        assert not _failed(reading) and _opened(reading), "LAB FAILURE, no finding about ours: a request of the closing path failed, or none opened a connection:%s" % _lines(reading)
    mine = [_outcome(reading) for reading in ours]
    theirs = [_outcome(reading) for reading in retail_readings]
    print("behind the %s proxy, (looked up, waiting) of %d: ours %s retail %s" % (arm, REQUESTS, mine, theirs))
    found = _dns_wait_rule.problems(mine, theirs, _dns_wait_rule.STUDIED[sys.platform])
    assert not fixed or not found, (
        "behind the %s proxy: %s; (looked up, waiting) of %d requests, ours %s, retail %s; ours:%s\n retail:%s"
        % (arm, "; ".join(found), REQUESTS, mine, theirs, "".join(map(_lines, ours)), "".join(map(_lines, retail_readings))))


def test_a_request_on_an_open_connection_does_not_wait_for_the_lookup_of_an_expired_name(lab, trust_model, engine_reaches, tmp_path, monkeypatch):
    """The records of the zone expire as they arrive (TTL 0, no grace), so a second request of a name starts with no record; it goes on the connection that is open, with no wait."""
    fixed = engine_reaches(FIXED_IN)
    monkeypatch.setattr(_doh_servers, "DOH_TTL", 0)
    prefs = {"network.dnsCacheExpirationGracePeriod": 0}
    url = lab.new_url()

    def twice(evaluate: Any, pause: Any) -> Dict[str, Any]:
        readings = []
        for n in (1, 2):
            one = "%s?%d" % (url, n)
            evaluate("window.__visit(%s)" % json.dumps(one))
            if not wait_until(lambda one=one: evaluate(_READ % json.dumps([one])) is not None, lab_of.FETCH_DEADLINE_S, pause):
                pytest.fail("LAB FAILURE, no finding: the request of %s did not end within %s s" % (one, lab_of.FETCH_DEADLINE_S), pytrace=False)
            readings.append(evaluate(_READ % json.dumps([one]))[0])
        return readings[1]

    with retail_page(lab, prefs=prefs) as (evaluate, pause):
        retail = twice(evaluate, pause)
    if "error" in retail or retail["opened"] or retail["held"] >= DELAY_S * 500:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the second request of retail Firefox 159 is not one on the open connection with no wait: %s" % retail)
    with ours_page(lab, "http", trust_model, tmp_path, extra_prefs=prefs) as (evaluate, pause, _proxy):
        ours = twice(evaluate, pause)
    assert "error" not in ours and not ours["opened"], "LAB FAILURE, no finding about ours: the second request did not go on the open connection: %s" % ours
    print("second request on the open connection, ours: %s retail: %s" % (ours, retail))
    assert not fixed or ours["held"] < DELAY_S * 500, ("the second request of a name starts after %.0f ms on a connection that was open, so it waited for the lookup (%d ms each answer); retail: %.0f ms"
                                          % (ours["held"], DELAY_S * 1000, retail["held"]))


#: The time every proxy of the lab below holds its answer to a CONNECT to the site, so that a page tells the tunnel apart from the rest of a request. Judged at its half
#: and long beside a stall of the machine, as ``HOLD_S``: a stamp written 200 ms late is more than half of a hold of 0.3 s.
CONNECT_S = 1.0
#: New names per browser, one request each.
NAMES = 8
_STAMPS = """(() => {
  const u = %%s;
  if (window.__failed[u]) return {error: window.__failed[u]};
  const e = performance.getEntriesByName(u)[0];
  if (!window.__done[u] || !e) return null;
  return {opened: e.connectEnd > e.connectStart, dns: e.domainLookupEnd - e.domainLookupStart, before: e.requestStart < e.connectEnd, connect: e.connectEnd - e.connectStart, answer: e.responseStart - e.requestStart, held: e.responseStart - e.requestStart >= %d};
})()""" % (CONNECT_S * 1000 / 2)


def _one_by_one(lab: Lab, evaluate: Any, pause: Any) -> List[Dict[str, Any]]:
    """What the page read of ``NAMES`` requests, each of a new name, one after the other."""
    readings = []
    for _ in range(NAMES):
        url = lab.new_url()
        evaluate("window.__visit(%s)" % json.dumps(url))
        seen: List[Any] = []

        def done(seen: List[Any] = seen, url: str = url) -> bool:
            seen[:] = [evaluate(_STAMPS % json.dumps(url))]
            return seen[0] is not None

        if not wait_until(done, lab_of.FETCH_DEADLINE_S, pause):
            pytest.fail("LAB FAILURE, no finding: the request of %s did not end within %s s" % (url, lab_of.FETCH_DEADLINE_S), pytrace=False)
        readings.append(seen[0])
    return readings


@pytest.fixture(scope="module")
def retail_direct_stamps(lab):
    with retail_page(lab) as (evaluate, pause):
        return _one_by_one(lab, evaluate, pause)


def _as_direct(readings: List[Dict[str, Any]]) -> bool:
    """Whether every request reads a connection phase that ends before ``requestStart`` and none reads the tunnel between ``requestStart`` and ``responseStart``."""
    return all(r.get("opened") and not r.get("before") and not r.get("held") for r in readings)


def _as_direct_on_new_names(readings: List[Dict[str, Any]]) -> bool:
    """The same of the reference, retail connected directly to loopback: a new connection is read by the lookup of its new name, which the FakeDoh holds for ``DELAY_S``, and not by a connection phase longer than
    zero, which there is as long as the clock of the page rounds it (run 51676694055, job 159742608934: one of the eight readings had connectStart == connectEnd, so both roads were red on the reference)."""
    return all(r.get("dns", 0) >= LOOKUP_MS and not r.get("before") and not r.get("held") for r in readings)


def _as_a_proxy(readings: List[Dict[str, Any]]) -> bool:
    """Whether every request reads the tunnel between ``requestStart`` and ``responseStart`` and no connection phase that holds it. Each request is of a new name, so each opens a connection: the proxy's record says so
    (``_tunnels``); whether the page reads a connection phase at all is the rounding of a clock against a connection to the proxy of this host (retail read one on 0, 2 and 5 of 8)."""
    return all(r.get("held") and r.get("connect", 0) < CONNECT_S * 1000 / 2 for r in readings)


def _tunnels(records: List[Dict[str, Any]], port: int) -> int:
    """The tunnels to ``port`` the proxy opened among ``records``: the event that says a request opened a new connection."""
    return sum(1 for r in records if r.get("command") == "CONNECT" and r.get("port") == port and r.get("outcome") == "ok")


@pytest.mark.parametrize("road", ["http", "socks5"])
def test_behind_an_http_proxy_the_request_is_stamped_after_the_tunnel_as_on_a_direct_connection(road, lab, retail_direct_stamps, trust_model, tmp_path):
    """The declared difference with retail behind the same proxy. Retail Firefox 159 behind an HTTP proxy stamps ``requestStart`` when it sends the CONNECT: the page reads the tunnel between ``requestStart`` and
    ``responseStart``, and a connection phase that does not hold the tunnel. Ours behind it reads as retail connected directly: a connection phase on every new name, and the answer right after ``requestStart``. Red if retail
    stops doing it behind the HTTP proxy, if it does it connected directly or behind SOCKS5, or if ours does it on either road. stock-test: tests/test_a_request_waits_for_the_lookup_of_its_name_only_when_it_opens_a_connection_e2e.py::test_behind_an_http_proxy_the_request_is_stamped_after_the_tunnel_as_on_a_direct_connection"""
    with stock_page(lab, road) as (evaluate, pause, proxy):
        proxy.answer_after(lab.site_port, CONNECT_S, 0.0)
        before = len(proxy.records)
        theirs = _one_by_one(lab, evaluate, pause)
        opened = _tunnels(proxy.records[before:], lab.site_port)
    with ours_page(lab, road, trust_model, tmp_path) as (evaluate, pause, proxy):
        proxy.answer_after(lab.site_port, CONNECT_S, 0.0)
        ours = _one_by_one(lab, evaluate, pause)
    print("ours, %s:%s\n retail, %s:%s\n retail, direct:%s" % (road, _lines(ours), road, _lines(theirs), _lines(retail_direct_stamps)))
    for side, readings in (("retail directly connected", retail_direct_stamps), ("retail", theirs), ("ours", ours)):
        assert not _failed(readings), "LAB FAILURE, no finding: a request of %s failed:%s" % (side, _lines(readings))
    if road == "http" and opened < NAMES:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the proxy opened %d tunnel(s) to the site for the %d new names of retail Firefox 159, so not every request opened a new connection:%s" % (opened, NAMES, _lines(theirs)))
    expected = _as_a_proxy if road == "http" else _as_direct
    assert _as_direct_on_new_names(retail_direct_stamps) and expected(theirs), (
        "the declared difference is that retail, behind an HTTP proxy only, has the tunnel between requestStart and responseStart; on the road %s retail read:%s\n retail directly connected:%s\nstock-test: tests/test_a_request_waits_for_the_lookup_of_its_name_only_when_it_opens_a_connection_e2e.py::test_behind_an_http_proxy_the_request_is_stamped_after_the_tunnel_as_on_a_direct_connection"
        % (road, _lines(theirs), _lines(retail_direct_stamps)))
    assert _as_direct(ours), "on the road %s ours does not read as retail connected directly:%s" % (road, _lines(ours))
