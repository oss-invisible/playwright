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


#: How the request comes to the connection. ``goto``: the navigation opens it (the case that happens by itself). ``pre-preface``: <link rel=preconnect> opens it and the request starts when
#: the server has read the preface of the client. ``pre-ack``: the request starts when the server has read the ACK. The delay is of the SETTINGS of the server after the first bytes of the client.
CONDITIONS = [("goto", 0), ("goto", 5), ("goto", 50), ("pre-preface", 0), ("pre-preface", 5), ("pre-preface", 50), ("pre-ack", 0)]


def _until(found, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = found()
        if value:
            return value
        time.sleep(0.001)
    return None


def _one(lab, goto, evaluate, kind):
    site = lab.h2_site
    url = lab.new_top_level_url()
    host = url.split("//")[1].split(":")[0]
    early = None
    if kind == "goto":
        goto(url)
        path = "/"
    else:
        origin = url.rstrip("/")
        before = set(getattr(site, "h2_trace", {}))
        evaluate("(() => { const l = document.createElement('link'); l.rel = 'preconnect'; l.href = '%s'; document.head.appendChild(l); return true; })()" % origin)

        def ready():
            for number in set(getattr(site, "h2_trace", {})) - before:
                trace = site.h2_trace[number]
                if any(f[0] == "SETTINGS" and (kind == "pre-preface" or "ACK" in f[1]) for f in list(trace)):
                    return number
            return None

        early = _until(ready)
        path = "/x"
        evaluate("(() => { const i = new Image(); i.src = '%s/x'; return true; })()" % origin)
    assert _until(lambda: [s for s in site.streams if s["host"] == host and s["path"] == path], 15.0), (kind, url)
    time.sleep(0.3)
    carried = [s["conn"] for s in site.streams if s["host"] == host and s["path"] == path]
    assert len(carried) == 1, (kind, carried)
    return carried[0], early


def _walk(lab, goto, evaluate, arm):
    site = lab.h2_site
    goto(lab.new_top_level_url())
    for kind, delay in CONDITIONS:
        ahead = late = none = twice = other = 0
        site.settings_delay_ms = delay or None
        for n in range(VISITS):
            if kind != "goto" and n == 0:
                goto(lab.new_top_level_url())
            number, early = _one(lab, goto, evaluate, kind)
            trace = list(site.h2_trace[number])
            first = next(i for i, f in enumerate(trace) if f[0] == "HEADERS")
            acks = [i for i, f in enumerate(trace) if f[0] == "SETTINGS" and "ACK" in f[1]]
            if kind != "goto" and early != number:
                other += 1          # the request did not ride the connection the preconnect opened (or none was seen in time): counted apart, in no other column
                delta = None
            elif not acks:
                none += 1
                delta = None
            else:
                twice += len(acks) > 1
                delta = trace[first][2] - trace[acks[0]][2]
                ahead += acks[0] < first
                late += acks[0] > first
            print("PROBE-CONN arm=%s cond=%s-%d n=%d other=%s ack_before=%s headers_minus_ack_ms=%s frames=%s" % (
                arm, kind, delay, n, kind != "goto" and early != number, None if delta is None else acks[0] < first, None if delta is None else "%.3f" % delta,
                ",".join(f[0] + ("(ACK)" if "ACK" in f[1] else "") for f in trace[:first + 2])))
        print("PROBE-ARM arm=%s cond=%s-%d n=%d ack_before=%d ack_after=%d ack_none=%d ack_twice=%d other_connection=%d" % (arm, kind, delay, VISITS, ahead, late, none, twice, other))
        site.settings_delay_ms = None


def test_retail_behind_socks5(lab):
    proxy = lab_of._start_proxy(lab, "socks5", "stock-socks5")
    try:
        road = cells.retail_road_prefs({"kind": "socks5", "host": "127.0.0.1", "port": proxy.port})
        with lab_of._retail_driver(lab, native=True, prefs=road) as (driver, _pause):
            _walk(lab, driver.goto, driver.eval, "retail-socks5")
    finally:
        proxy.stop()


def test_retail_direct(lab):
    with retail_tab(lab) as (evaluate, _pause, goto):
        _walk(lab, goto, evaluate, "retail-direct")


@pytest.mark.parametrize("arm, exit_of", [("ours-socks5", "measured"), ("ours-socks5-name", "unmeasured")])
def test_ours_behind_socks5(lab, trust_model, tmp_path, arm, exit_of):
    given = {} if exit_of == "measured" else {"exit_ip": None}
    with lab_of._ours(lab, "socks5", trust_model, tmp_path, own_context=False, start=False, **given) as (evaluate, _p, _proxy, _page_proxy, goto):
        _walk(lab, goto, evaluate, arm)
