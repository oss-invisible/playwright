"""E2E: the channel of a request behind a SOCKS5 proxy waits for the HTTPS record of its origin before it connects, as retail Firefox 159 in TRR mode 3 does without Happy Eyeballs (the cell "record lento"); a DECLARED difference from retail with Happy Eyeballs on.
It is measured against retail by this test: stock-test: tests/test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_e2e.py::test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_does

What it proves. Our channel behind a proxy runs the same TRR mechanism as Mozilla's TRR channel for the wait for the HTTPS record: the channel does not connect before the record has come back (``NS_HTTP_FORCE_WAIT_HTTP_RR``, nsHttpChannel.cpp:8347). Why the reference is retail in TRR mode 3 and not default retail: default retail has no DoH in its profile and resolves through the system or the proxy, so mode 3 with the lab's DoH provider is the only way to make retail use the same resolver as ours.
It is NOT the parity of a page with the user at home. No cell of the matrix compares this reading with the user at home yet. The matrix reads whether the HTTPS record is asked (``https_rr.h3hint``, ``tests/_dualstack_matrix.py:1560``), not the order of the connection and of the answer.

What a site can read. The server of ``https://<name>:<port>/`` sees WHEN the browser connects to it, and the authoritative DNS (here the DoH) sees when it asked for the record and when it got the answer. A browser that
connects before the HTTPS record of the origin has come back, and one that waits for it, are told apart by the order of those two moments: the connection is accepted before the record is sent, or after.

The stimulus. One lab (``_proxy_lab.Lab``, loopback only). A new name of the zone with its A record (the FakeDoh answers it at once, as it answers the AAAA) and an HTTPS record (DNS type 65) under
``_<port>._https.<name>`` of the h2 site of the lab, ``1 . alpn=h2 port=<port of the h2 site>``, which the FakeDoh holds ``RECORD_DELAY_S`` seconds (``FakeDoh.delay_types``, a named delay and never a wait).
The page of the lab then makes one fetch of ``https://<name>:<port of the h2 site>/x`` (the h2 site serves every name of the zone with a certificate of its own, signed by the lab CA the profiles trust).

The reading, per arm, on the lab's one monotonic clock (``time.perf_counter``): whether the h2 site accepted the FIRST connection for the name BEFORE the FakeDoh sent the answer of the type 65 question of the name
(``H2SiteServer.first_accepted_after``, ``FakeDoh.sent_at``), ``before``, or after, ``after``.

The arms. Retail Firefox 159 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip), directly connected, resolving by DoH to the FakeDoh (``_proxy_lab.RETAIL_PREFS`` plus ``network.trr.mode`` 3 and the provider
of the lab, and the two checks of the network restored to the value of a retail user's Firefox, ``_trr_columns.RETAIL_USER_PREFS``, because the connectivity check decides whether a channel asks the HTTPS record of its origin),
on a profile that already trusts the lab CA:
* ``retail, HE off``: ``network.http.happy_eyeballs_enabled`` false (the default of a release build, modules/libpref/init/StaticPrefList.yaml:17339);
* ``retail, HE on``: the same pref true;
* ``ours``: behind the SOCKS5 lab proxy, launched as the product launches it (the proxy goes to the core, the provider is the FakeDoh's), and with no Happy Eyeballs pref of its own (the default of its build).

The controls (``_stock_twin.BrokenControl`` otherwise, with every reading in the message: the lab or the reference is broken, and that says nothing about ours). ``retail, HE off`` reads ``after`` and ``retail, HE on`` reads
``before``, and both fetches loaded: with Happy Eyeballs off the channel waits for the record (``NS_HTTP_FORCE_WAIT_HTTP_RR``, netwerk/protocol/http/nsHttpChannel.cpp:8347) and with it on it connects as soon as the
address is known (``NS_HTTP_USE_HAPPY_EYEBALLS``, which clears the wait, :8381-8384) and takes the record when it comes.

The verdict. (1) Ours reads what ``retail, HE off`` reads, ``after``: behind a proxy the channel waits for the record as retail in TRR mode 3 does without Happy Eyeballs. (2) Ours does NOT read what
``retail, HE on`` reads: that is the declared difference, measured against retail by this test: stock-test: tests/test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_e2e.py::test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_does

The declared difference. Retail with Happy Eyeballs on connects before the record; ours does not, because Mozilla turns Happy Eyeballs off for a channel with a proxy (``canUseHappyEyeballs`` of
netwerk/protocol/http/nsHttpChannel.cpp:8351-8379, ``if (mProxyInfo) { return false; }`` at :8360), so behind the proxy the channel waits for the record, which is what retail does with the pref off. This is a difference a page can read,
and it is declared: the arm ``retail, HE on`` is the test that measures it against retail, in the same run, on this lab. The test is red if the difference disappears (ours reads ``before`` as retail with Happy Eyeballs
on does) and red if it appears where it is not declared (ours reads something else than ``after``).
It measures the difference against retail: stock-test: tests/test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_e2e.py::test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_does

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail), on the engine under test of the series' gate.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

import _proxy_lab as lab_of
import _trr_columns as shared
from _doh_servers import QTYPE_HTTPS
from _dualstack_dns import encode_https
from _proxy_lab import FETCH_DEADLINE_S, Lab, ours_page, retail_page
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: The seconds the FakeDoh holds the answer of every HTTPS record (type 65): the stimulus, a named delay. The A and the AAAA are answered at once.
RECORD_DELAY_S = 1.5
HAPPY_EYEBALLS = "network.http.happy_eyeballs_enabled"


def _arm(lab: Lab, evaluate: Any, pause: Any) -> Dict[str, Any]:
    """One fetch of a new name of the h2 site, whose HTTPS record the FakeDoh holds: whether the site accepted the first connection for the name before the record was sent, and what the page and the FakeDoh said."""
    site = lab.h2_site
    url = lab.new_url(site.port)
    name = lab_of.host_of(url)
    question = shared.https_question(site.port, name)
    lab.doh.records[(question, QTYPE_HTTPS)] = encode_https("1 . alpn=h2 port=%d" % site.port)
    lab.doh.delay_types[QTYPE_HTTPS] = RECORD_DELAY_S
    mark = len(site.accepted_at)
    evaluate("window.__visit(%s)" % json.dumps(url))
    seen: List[Any] = []

    def done() -> bool:
        seen[:] = [evaluate("window.__read(%s)" % json.dumps(url))]
        return seen[0] is not None

    try:
        if not wait_until(done, FETCH_DEADLINE_S, pause):
            pytest.fail("the fetch of %s did not end within %s s (the h2 site accepted %d connection(s) since the start)" % (url, FETCH_DEADLINE_S, len(site.accepted_at) - mark), pytrace=False)
    finally:
        lab.doh.delay_types.clear()
    connected, answered = site.first_accepted_after(mark), lab.doh.sent_at(question, QTYPE_HTTPS)
    return {"order": shared.order_of(connected, answered), "asked": bool(lab.doh.queries_for(question, QTYPE_HTTPS)), "page": seen[0].get("error", "loaded")}


def _line(label: str, reading: Dict[str, Any]) -> str:
    return "%s: %s (the page %s, the FakeDoh %s the HTTPS question)" % (label, reading["order"], reading["page"], "received" if reading["asked"] else "never received")


def test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_does(tmp_path):
    lab = Lab(tmp_path)
    try:
        readings: Dict[str, Dict[str, Any]] = {}
        for label, happy in (("retail, HE off", False), ("retail, HE on", True)):
            with retail_page(lab, prefs=dict(shared.RETAIL_USER_PREFS, **{HAPPY_EYEBALLS: happy})) as (evaluate, pause):
                readings[label] = _arm(lab, evaluate, pause)
        listing = "; ".join(_line(label, readings[label]) for label in ("retail, HE off", "retail, HE on"))
        expected = {"retail, HE off": "after", "retail, HE on": "before"}
        if any(readings[label]["order"] != order or not readings[label]["asked"] or readings[label]["page"] != "loaded" for label, order in expected.items()):
            raise BrokenControl("retail Firefox 159 in TRR mode 3 did not connect after the HTTPS record with Happy Eyeballs off and before it with Happy Eyeballs on (both loaded, with the question received), "
                                "so the lab or the reference is broken and this says nothing about ours. %s" % listing)
        with ours_page(lab, "socks5", lab.trust_model(), tmp_path) as (evaluate, pause, _proxy):
            readings["ours"] = _arm(lab, evaluate, pause)
        ours = readings["ours"]
        problems = []
        if ours["order"] != readings["retail, HE off"]["order"] or not ours["asked"]:
            problems.append("ours behind a SOCKS5 proxy does not wait for the HTTPS record of its origin before it connects, as retail in TRR mode 3 without Happy Eyeballs does (retail: after)")
        if ours["order"] == readings["retail, HE on"]["order"]:
            problems.append("ours reads what retail with Happy Eyeballs on reads: the declared difference (a channel with a proxy has no Happy Eyeballs, nsHttpChannel.cpp:8360) is gone or never held")
        assert not problems, "; ".join(problems) + ". %s; %s" % (listing, _line("ours", ours))
    finally:
        lab.close()
