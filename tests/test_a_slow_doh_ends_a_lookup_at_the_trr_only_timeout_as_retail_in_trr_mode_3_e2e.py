"""E2E: when the DoH answers slower than ``network.trr.request_timeout_mode_trronly_ms``, a lookup behind a SOCKS5 proxy fails as it does on retail Firefox 159 in TRR mode 3 (the cell ``doh.slow``).

What a site can read. A fetch of a name whose DNS answer comes late either loads (the answer arrived inside the timeout of the lookup) or fails with a network error (it did not), and how long the page waited for either.
In TRR mode 3 (``network.trr.mode`` 3, DoH only) a TRR request that is not answered inside the timeout of that mode ends the lookup with a failure and there is no fallback; the timeout of mode 3 is
``network.trr.request_timeout_mode_trronly_ms`` (default 30000), the other one, ``network.trr.request_timeout_ms`` (default 1500), is the timeout of the modes that fall back to the resolver of the machine
(modules/libpref/init/StaticPrefList.yaml:16240 and :16246). A browser that read the wrong one would load the page where retail fails it, or fail it where retail loads it.

The stimulus. One lab (``_proxy_lab.Lab``, loopback only) whose FakeDoh holds every answer for the names of the zone ``DELAY_S`` seconds (``delay_names``, a named delay and never a wait), and one fetch from the
lab's page of a new name of the zone (``_proxy_lab.visit``, the visit of the DNS-time tests), as the DNS-time tests make it. Both browsers are given ``network.trr.request_timeout_ms`` 60000 and
``network.trr.request_timeout_mode_trronly_ms`` 1000, so the answer comes after the timeout of mode 3 and inside the other one.

The arms. Retail Firefox 159 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip), directly connected, resolving by DoH to the FakeDoh (``_proxy_lab.RETAIL_PREFS`` plus ``network.trr.mode`` 3 and the
provider of the lab), on a profile that already trusts the lab CA:
* ``retail, timeouts``: given the two prefs above;
* ``retail, defaults``: given neither, the control that the slow DoH works and the name resolves;
* ``ours``: behind the SOCKS5 lab proxy, launched as the product launches it (the proxy goes to the core, the provider and the two prefs are its ``extra_prefs``: the core overlays ``extra_prefs`` on its prefs
  without refusing a ``network.trr.*`` one, ``invisible_core/prefs.py`` ``_apply_caller_overlay``).

The reading, per arm: the outcome class of the fetch, ``ok`` or ``error``, and the seconds the test waited for it (printed, never judged by a number), and whether the FakeDoh received the type A question of the name.

The controls (``_stock_twin.BrokenControl`` otherwise, with every reading in the message: the lab or the reference is broken, and that says nothing about ours). ``retail, timeouts`` reads ``error`` and the FakeDoh
received the question (so the failure is the timeout, not a lookup that never reached the DoH); ``retail, defaults`` reads ``ok``.

The verdict. Ours reads ``error`` as ``retail, timeouts`` does, and the FakeDoh received its question. On an engine that reads ``network.trr.request_timeout_ms`` for the DoH request of a proxied context, which is 60000
here, the answer comes inside the timeout and the page loads after about ``DELAY_S`` seconds: the test is red.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail), on the engine under test of the series' gate.
"""
from __future__ import annotations

import time
from typing import Any, Dict

import pytest

import _proxy_lab as lab_of
import _trr_columns as shared
from _doh_servers import QTYPE_A
from _proxy_lab import Lab, ours_page, retail_page, visit
from _stock_twin import BrokenControl

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: The seconds the FakeDoh holds every answer of the zone: the stimulus, a named delay.
DELAY_S = 2.0
#: The two prefs both browsers are given (cell ``doh.slow``): the timeout of the modes that fall back is long, the one of mode 3 is shorter than the delay.
TIMEOUT_PREFS: Dict[str, Any] = {"network.trr.request_timeout_ms": 60000, "network.trr.request_timeout_mode_trronly_ms": 1000}


@pytest.fixture(autouse=True)
def _hermetic_session(monkeypatch):
    shared.make_hermetic(monkeypatch)


def _arm(lab: Lab, evaluate: Any, pause: Any) -> Dict[str, Any]:
    """One fetch of a new name of the zone: its outcome class, the seconds the test waited, and whether the FakeDoh got the type A question of the name."""
    began = time.perf_counter()
    reading = visit(lab, evaluate, pause)
    seconds = time.perf_counter() - began
    name = lab_of.host_of(reading["url"])
    return {"class": "error" if "error" in reading else "ok", "seconds": seconds, "asked": bool(lab.doh.queries_for(name, QTYPE_A)), "page": reading.get("error", "")}


def _line(label: str, reading: Dict[str, Any]) -> str:
    return "%s: %s after %.2f s, the FakeDoh %s the A question%s" % (label, reading["class"], reading["seconds"], "received" if reading["asked"] else "never received",
                                                                       " (%s)" % reading["page"] if reading["page"] else "")


def test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_behind_a_proxy_as_retail_does(tmp_path):
    lab = Lab(tmp_path, DELAY_S)
    try:
        readings: Dict[str, Dict[str, Any]] = {}
        with retail_page(lab, prefs=TIMEOUT_PREFS) as (evaluate, pause):
            readings["retail, timeouts"] = _arm(lab, evaluate, pause)
        with retail_page(lab) as (evaluate, pause):
            readings["retail, defaults"] = _arm(lab, evaluate, pause)
        listing = "; ".join(_line(label, readings[label]) for label in ("retail, timeouts", "retail, defaults"))
        if readings["retail, timeouts"]["class"] != "error" or not readings["retail, timeouts"]["asked"] or readings["retail, defaults"]["class"] != "ok":
            raise BrokenControl("retail Firefox 159 in TRR mode 3 did not fail the lookup that the DoH answers after %.0f s when network.trr.request_timeout_mode_trronly_ms is 1000 (with the question received), "
                                "or did not load it with the defaults, so the lab or the reference is broken and this says nothing about ours. %s" % (DELAY_S, listing))
        trust_model = lab.trust_model()
        with ours_page(lab, "socks5", trust_model, tmp_path, extra_prefs=TIMEOUT_PREFS) as (evaluate, pause, _proxy):
            readings["ours"] = _arm(lab, evaluate, pause)
        assert readings["ours"]["class"] == "error" and readings["ours"]["asked"], (
            "ours behind a SOCKS5 proxy did not end the lookup of a name the DoH answers after %.0f s at network.trr.request_timeout_mode_trronly_ms (1000 ms), as retail in TRR mode 3 does (retail: error). %s; %s"
            % (DELAY_S, listing, _line("ours", readings["ours"])))
    finally:
        lab.close()
