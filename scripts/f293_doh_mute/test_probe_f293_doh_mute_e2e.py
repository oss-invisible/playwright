"""STUDY PROBE (never merged), F293: the DoH of a road answers at birth and then goes mute. New names behind a proxy: time and outcome per navigation, ours (HTTP, SOCKS5 addresses+names, SOCKS5 names only) against retail Firefox 159 behind the same proxy."""
from __future__ import annotations

import json
import os
import time
from unittest import mock

import pytest

import _proxy_lab as lab_of
from _proxy_lab import Lab, cells

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

ENGINE = os.environ.get("PROBE_ENGINE", "?")
FAULTS = ["silence"]
KINDS = ["http", "socks5", "socks5-names"]
MUTE_PAGES = 2
TIMING = ("(() => { const n = performance.getEntriesByType('navigation')[0]; "
          "return JSON.stringify({dls: n.domainLookupStart, dle: n.domainLookupEnd, cs: n.connectStart, ce: n.connectEnd, rs: n.requestStart, res: n.responseStart}); })()")


@pytest.fixture
def lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("f293"), 0.0)
    made.mute = None
    real = made.doh._answer

    made.seen = []

    def answer(*a, **k):
        n = len(made.doh.queries)
        reply = real(*a, **k)
        for q in made.doh.queries[n:]:
            made.seen.append((time.monotonic(), q.name, q.qtype))
        if made.mute == "silence":
            return reply._replace(delay=600.0, record=None)
        if made.mute == "close":
            return reply._replace(status=0, body=b"", delay=0.0, close=True, record=None)
        if made.mute == "http503":
            return reply._replace(status=503, body=b"", content_type="text/plain", delay=0.0, record=None)
        return reply

    made.doh._answer = answer
    yield made
    made.mute = None
    made.close()


def _visit(lab, goto, evaluate, arm, label):
    url = lab.new_top_level_url()
    host = url.split("//")[1].split(":")[0]
    q0, p0 = len(lab.doh.queries), len(lab.proxy_log)
    start = time.monotonic()
    error = timing = None
    try:
        goto(url)
    except Exception as exc:  # the outcome is the measure
        error = " ".join(str(exc).split())[:220]
    took = time.monotonic() - start
    asked = [(round(at - start, 1), name.replace(host, "H"), qtype) for at, name, qtype in lab.seen if at >= start and host in name]
    print("PROBE2 engine=%s arm=%s page=%s ms=%d asked=%s" % (ENGINE, arm, label, took * 1000, asked), flush=True)
    if error is None:
        timing = json.loads(evaluate(TIMING))
    named = [r for r in lab.proxy_log[p0:] if r.get("port") != lab.doh.port]
    print("PROBE engine=%s arm=%s page=%s ms=%d error=%r timing=%s doh=%s proxy=%s" % (
        ENGINE, arm, label, took * 1000, error, json.dumps(timing and {k: round(v, 1) for k, v in timing.items()}),
        [(q.name.replace(host, "H"), q.qtype) for q in lab.doh.queries[q0:]][:12],
        json.dumps(named, default=str).replace(host, "H")[:500]), flush=True)


def _walk(lab, goto, evaluate, arm, fault):
    _visit(lab, goto, evaluate, arm, "born-1")
    _visit(lab, goto, evaluate, arm, "born-2")
    lab.mute = fault
    for n in range(MUTE_PAGES):
        _visit(lab, goto, evaluate, arm, "mute-%d" % (n + 1))
    lab.mute = None
    _visit(lab, goto, evaluate, arm, "back-1")
    time.sleep(70)
    _visit(lab, goto, evaluate, arm, "back-after-70s")


@pytest.mark.skipif(os.environ.get("PROBE_RETAIL") != "1", reason="retail runs in one job")
@pytest.mark.parametrize("kind", ["http", "socks5"])
def test_retail(lab, kind):
    proxy = lab_of._start_proxy(lab, kind, "retail-" + kind)
    try:
        road = cells.retail_road_prefs({"kind": kind, "host": "127.0.0.1", "port": proxy.port})
        with lab_of._retail_driver(lab, native=True, prefs=road) as (driver, _pause):
            _walk(lab, driver.goto, driver.eval, "retail-" + kind, "silence")
    finally:
        proxy.stop()


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("kind", KINDS)
def test_ours(lab, tmp_path, kind, fault):
    real = lab_of._start_proxy
    only = kind == "socks5-names"

    def start(lab_, kind_, name, *a, **k):
        if only:
            k["names_only"] = True
        return real(lab_, kind_, name, *a, **k)

    with mock.patch.object(lab_of, "_start_proxy", start):
        with lab_of._ours(lab, "socks5" if kind.startswith("socks5") else kind, lab.trust_model(), tmp_path, own_context=False, start=False) as (evaluate, _p, _proxy, _pp, goto):
            _walk(lab, goto, evaluate, "ours-%s-%s" % (kind, fault), fault)
