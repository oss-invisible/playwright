"""STUDY PROBE (never merged): on the first h2 connection of a new site, does the SETTINGS ACK of the client reach the server before the first HEADERS, and how far apart.
Arms: retail Firefox 159 behind the SOCKS5 lab proxy (its own prefs of a user's proxy), retail direct with DoH, ours behind the same kind of proxy with the road measured and unmeasured."""
from __future__ import annotations

import os
import time

import pytest

import _proxy_lab as lab_of
from _proxy_lab import Lab, cells, ours_tab, retail_tab

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

VISITS = int(os.environ.get("PROBE_VISITS", "20"))


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("h2-ack"), 0.0)
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    return lab.trust_model()


def _walk(lab, goto, arm):
    site = lab.h2_site
    ahead = late = none = twice = 0
    for n in range(VISITS):
        url = lab.new_top_level_url()
        host = url.split("//")[1].split(":")[0]
        goto(url)
        time.sleep(0.3)
        carried = [s["conn"] for s in site.streams if s["host"] == host and s["path"] == "/"]
        assert len(carried) == 1, (arm, carried)
        trace = site.h2_trace[carried[0]]
        first = next(i for i, f in enumerate(trace) if f[0] == "HEADERS")
        acks = [i for i, f in enumerate(trace) if f[0] == "SETTINGS" and "ACK" in f[1]]
        if not acks:
            none += 1
            delta = None
        else:
            twice += len(acks) > 1
            delta = trace[first][2] - trace[acks[0]][2]
            ahead += acks[0] < first
            late += acks[0] > first
        print("PROBE-CONN arm=%s n=%d ack_before=%s headers_minus_ack_ms=%s headers_ms=%.2f frames=%s" % (
            arm, n, None if not acks else acks[0] < first, None if delta is None else "%.3f" % delta, trace[first][2], ",".join(f[0] + ("(ACK)" if "ACK" in f[1] else "") for f in trace[:first + 2])))
    print("PROBE-ARM arm=%s n=%d ack_before=%d ack_after=%d ack_none=%d ack_twice=%d" % (arm, VISITS, ahead, late, none, twice))


def test_retail_behind_socks5(lab):
    proxy = lab_of._start_proxy(lab, "socks5", "stock-socks5")
    try:
        road = cells.retail_road_prefs({"kind": "socks5", "host": "127.0.0.1", "port": proxy.port})
        with lab_of._retail_driver(lab, native=True, prefs=road) as (driver, _pause):
            _walk(lab, driver.goto, "retail-socks5")
    finally:
        proxy.stop()


def test_retail_direct(lab):
    with retail_tab(lab) as (_evaluate, _pause, goto):
        _walk(lab, goto, "retail-direct")


@pytest.mark.parametrize("arm, exit_of", [("ours-socks5", "measured"), ("ours-socks5-name", "unmeasured")])
def test_ours_behind_socks5(lab, trust_model, tmp_path, arm, exit_of):
    given = {} if exit_of == "measured" else {"exit_ip": None}
    with lab_of._ours(lab, "socks5", trust_model, tmp_path, own_context=False, start=False, **given) as (_e, _p, _proxy, _page_proxy, goto):
        _walk(lab, goto, arm)
