"""E2E: behind a proxy the lookup of a name holds the new connection that needs it, not the request, and is that connection's DNS phase, as on retail connected directly.

What a page reads in Resource Timing. A request that opens a connection has ``domainLookupStart`` to ``domainLookupEnd`` followed at once by ``connectStart``: on retail
Firefox 159 the socket asks for the name when the connection is made, and a connection opened late (the request waited for one of the six of its host) finds the answer
in the cache. A browser that resolves the name when the request starts leaves, for the request that waited, a gap between ``domainLookupEnd`` and ``connectStart`` that
a user at home never shows. A request that finds an open connection to its host waits for no lookup at all, even when the record of the name has expired.

The stimulus. The FakeDoh holds every answer for the names of the zone ``DELAY_S`` and the site keeps each request on the closing path ``HOLD_S`` before it answers and
closes: two named delays, so where a wait falls is read by any machine with a margin of half of ``HOLD_S``. Loopback only, as the rest of the lab.

The arms: retail Firefox 159 connected directly with DNS over HTTPS to the same FakeDoh (the control), and ours behind an HTTP proxy, a SOCKS5 proxy whose exit the core
measured (the address road) and a SOCKS5 proxy whose road is not measured (the name road).
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

from _stock_twin import BrokenControl

import _doh_servers
import _proxy_lab as lab_of
from _proxy_lab import Lab, ours_page, retail_page, visit
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

DELAY_S = 0.5
HOLD_S = 0.3
#: A wait a page reads as one: half of the time the site holds a request, which is what a queued request waits for a free connection.
WAIT_MS = HOLD_S * 1000 / 2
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


def _not_all_new(readings: List[Dict[str, Any]]) -> bool:
    return any("error" in r or not r["opened"] for r in readings)


def _waiting(readings: List[Dict[str, Any]]) -> List[int]:
    return [n for n, r in enumerate(readings) if r["wait"] >= WAIT_MS]


@pytest.fixture(scope="module")
def retail_readings(lab):
    with retail_page(lab) as (evaluate, pause):
        return _together(lab, evaluate, pause)


@pytest.mark.parametrize("arm", sorted(ARMS))
def test_a_connection_starts_when_the_lookup_of_its_name_ends(arm, lab, retail_readings, trust_model, engine_reaches, tmp_path):
    """Every one of ``REQUESTS`` requests to a site that closes each connection reads ``connectStart`` right after ``domainLookupEnd``, those that waited for a free connection too."""
    fixed = engine_reaches(FIXED_IN)
    if _not_all_new(retail_readings) or _waiting(retail_readings):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 connected directly does not open %d connections with no wait between domainLookupEnd and connectStart:%s"
                            % (REQUESTS, _lines(retail_readings)))
    kind, options = ARMS[arm]
    with ours_page(lab, kind, trust_model, tmp_path, **options) as (evaluate, pause, _proxy):
        ours = _together(lab, evaluate, pause)
    assert not _not_all_new(ours), "LAB FAILURE, no finding about ours: a request of the closing path failed or came on a connection already open:%s" % _lines(ours)
    print("ours behind the %s proxy:%s\n retail:%s" % (arm, _lines(ours), _lines(retail_readings)))
    assert not (fixed and _waiting(ours)), ("requests %s wait %d ms or more between domainLookupEnd and connectStart behind the %s proxy, which retail connected directly never does; ours:%s\n retail:%s"
                                % (_waiting(ours), WAIT_MS, arm, _lines(ours), _lines(retail_readings)))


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
