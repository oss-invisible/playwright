"""E2E: the FIRST visit of a request behind a SOCKS5 proxy to a site that has an HTTP/3 HTTPS record is HTTP/3, as retail Firefox 159 in TRR mode 3 does without Happy Eyeballs (the cells "first visit, https" and "first visit, http");
the first visit of retail with Happy Eyeballs on is HTTP/2, and that is a DECLARED difference from retail.
It is measured against retail by this test: stock-test: tests/test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_h3_as_retail_in_trr_mode_3_e2e.py::test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_h3_as_retail_in_trr_mode_3_does

What a site can read. ``performance.getEntriesByType('navigation')[0].nextHopProtocol`` of the page (``h3``, ``h2``, ``http/1.1``) and ``location.protocol`` (``https:`` or ``http:``), and, at the server of the origin, whether the
request of the page came over QUIC or over TCP (the server sees the connection and its first datagram). The protocol of a FIRST visit is decided before the browser has seen an Alt-Svc from the site, so it is read from the HTTPS record
of the origin: a browser that has the record when it chooses its connection (``alpn=h3,h2``) connects with QUIC, one that connects before the record has come back connects with TCP and gets ``h2``.

Why ours reads what it reads (the reasons of the test, not a thing it asserts). A request of a context with a proxy reads TRR mode 3, so the channel waits for the HTTPS record (``NS_HTTP_FORCE_WAIT_HTTP_RR``,
netwerk/protocol/http/nsHttpChannel.cpp:8336-8352) and its transaction takes the ALPN of the record (``noHttp3`` is ``NS_HTTP_DISALLOW_HTTP3``, netwerk/protocol/http/nsHttpTransaction.cpp:3835); behind a SOCKS5 proxy HTTP/3 is allowed
(``StealthSocksProxyIsHttp3Capable``, netwerk/protocol/http/HttpBaseChannel.cpp:6752-6756, SOCKS5 only), and the proxy here relays UDP (``udp`` ``both``, the default of the lab). The site of the lab is on the loopback, and the engine sends the QUIC datagrams of a loopback destination directly (the proxy
records no UDP ASSOCIATE), a property of this loopback lab and not of a real site: this test reads the protocol of the first visit and the connection the server saw, not the road of the datagrams. An engine that does not wait for the record connects
with TCP at once and reads ``h2`` at the first visit.

The stimulus. One lab (``_proxy_lab.Lab``, loopback only) and an HTTP/3 server of its own (``_h3_server.H3Server``: TCP with HTTP/2 and an Alt-Svc, QUIC with HTTP/3, one port, with the certificate of the lab for ``*.<zone>``, signed by the
lab CA the profiles trust). A new name of the zone with its A record; the FakeDoh answers the A and the AAAA at once and holds the HTTPS record (type 65, ``1 . alpn=h3,h2 port=<port of the server>``, under ``_<port of the origin>._https.<name>``)
``RECORD_DELAY_S`` seconds (``FakeDoh.delay_types``, a named delay and never a wait), so a browser that does not wait for the record connects before it comes, in the same order every time. Two cases, one test each:

* ``https``: the top-level navigation to ``https://<name>:<port of the server>/?arm=<token>``, waited to its load;
* ``http``: the top-level navigation to ``http://<name>:<port of the plain page of the lab>/?arm=<token>``: the record upgrades it to ``https`` (``nsHttpChannel::OnHTTPSRRAvailable``, netwerk/protocol/http/nsHttpChannel.cpp:1071-1164)
  and names the port of the server, and the protocol of the upgraded visit is read (a browser that does not upgrade is served ``http/1.1`` by the plain page of the lab).

The prefs of both browsers: ``network.http.http3.disable_when_third_party_roots_found`` false (``_dualstack_cells.HTTP3_PREFS``: Firefox turns HTTP/3 off when the chain of a connection does not end on a built-in root, and the root of the lab
cannot be one; a user whose site has a certificate of a built-in root has HTTP/3). Retail is also given ``_trr_columns.RETAIL_USER_PREFS`` (the connectivity check decides whether a channel asks the HTTPS record, ``canUseHTTPSRRonNetwork``).

The arms. Retail Firefox 159 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip), directly connected, resolving by DoH to the FakeDoh (``_proxy_lab.RETAIL_PREFS`` plus ``network.trr.mode`` 3 and the provider of the lab),
on a profile that already trusts the lab CA, one new name and one fresh browser for each:
* ``retail, HE off``: ``network.http.happy_eyeballs_enabled`` false (the default of a release build, modules/libpref/init/StaticPrefList.yaml:17339): the reference;
* ``retail, HE on``: the same pref true;
* ``retail, no record`` (the case ``https`` only): HE off, and the name of the origin has no HTTPS record (NOERROR with no data): it reads ``h2`` at the first visit, which proves that ``h3`` comes from the record and not from an Alt-Svc;
* ``ours``: behind the SOCKS5 lab proxy, launched as the product launches it (the proxy goes to the core, the provider is the FakeDoh's), with no Happy Eyeballs pref of its own.

The controls (``_stock_twin.BrokenControl`` otherwise, with every reading in the message: the lab or the reference is broken, and that says nothing about ours). In every retail arm the FakeDoh received the HTTPS question. In the case ``https``:
``retail, HE off`` reads ``h3``, ``https:``, a QUIC request and no TCP one; ``retail, HE on`` reads ``h2``, ``https:``, a TCP request and no QUIC one (it connected before the record: ``NS_HTTP_USE_HAPPY_EYEBALLS`` clears the wait,
nsHttpChannel.cpp:8381-8384); ``retail, no record`` reads ``h2``, ``https:``, a TCP request and no QUIC one. In the case ``http``: both retail arms read ``h3``, ``https:``, a QUIC request and no TCP one.

The verdict, the case ``https``. (1) Ours reads what ``retail, HE off`` reads. (2) Ours does NOT read what
``retail, HE on`` reads: that is the declared difference, measured against retail by this test: stock-test: tests/test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_h3_as_retail_in_trr_mode_3_e2e.py::test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_h3_as_retail_in_trr_mode_3_does
The verdict, the case ``http``. Ours reads what both retail arms read (there is no declared difference in this case).

The declared difference. Retail with Happy Eyeballs on connects with TCP before the record and reads ``h2`` at the first visit; ours reads ``h3``, because Mozilla turns Happy Eyeballs off for a channel with a proxy
(``canUseHappyEyeballs``, nsHttpChannel.cpp:8351-8379, ``if (mProxyInfo) { return false; }`` at :8360), so the channel waits for the record, which is what retail does with the pref off. It is a difference a page can read, and it is declared: the arm
``retail, HE on`` measures it against retail in the same run, on this lab. The test is red if the difference disappears (ours reads what retail with Happy Eyeballs on reads) and red if it appears where it is not declared (ours reads something other
than ``retail, HE off`` reads).
It measures the difference against retail: stock-test: tests/test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_h3_as_retail_in_trr_mode_3_e2e.py::test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_h3_as_retail_in_trr_mode_3_does

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail), on the engine under test of the series' gate.
"""
from __future__ import annotations

import secrets
from typing import Any, Dict, List

import pytest

import _trr_columns as shared
from _doh_servers import QTYPE_HTTPS
from _dualstack_cells import HTTP3_PREFS
from _dualstack_dns import encode_https
from _h3_server import H3Server
from _proxy_lab import Lab, ours_tab, retail_tab
from _stock_twin import BrokenControl

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: The seconds the FakeDoh holds the answer of every HTTPS record (type 65): the stimulus, a named delay. The A and the AAAA are answered at once.
RECORD_DELAY_S = 1.5
HAPPY_EYEBALLS = "network.http.happy_eyeballs_enabled"
#: What the page reads of its own navigation.
PROTOCOL = "performance.getEntriesByType('navigation')[0].nextHopProtocol"
#: The readings of the controls, as ``(nextHopProtocol, location.protocol, a QUIC request of the page at the server, a TCP request of the page at the server)``.
H3_FIRST = ("h3", "https:", True, False)
H2_FIRST = ("h2", "https:", False, True)


@pytest.fixture(autouse=True)
def _hermetic_session(monkeypatch):
    shared.make_hermetic(monkeypatch)


def _arm(lab: Lab, h3: H3Server, goto: Any, evaluate: Any, secure: bool, record: bool) -> Dict[str, Any]:
    """The first visit of a new name, which the FakeDoh holds the HTTPS record of (or has none): what the page read of its navigation and what the server of the origin saw of the request (matched by its query)."""
    name = shared.new_name(lab)
    origin_port = h3.port if secure else lab.page_port
    question = shared.https_question(origin_port, name)
    if record:
        lab.doh.records[(question, QTYPE_HTTPS)] = encode_https("1 . alpn=h3,h2 port=%d" % h3.port)
    else:
        shared.name_without_https_record(lab, origin_port, name)
    lab.doh.delay_types[QTYPE_HTTPS] = RECORD_DELAY_S
    path = "/?arm=%s" % secrets.token_hex(4)
    reading: Dict[str, Any] = {"url": "%s://%s:%d%s" % ("https" if secure else "http", name, origin_port, path)}
    try:
        try:
            goto(reading["url"])
            reading.update(protocol=evaluate(PROTOCOL), scheme=evaluate("location.protocol"))
        except Exception as exc:  # noqa: BLE001 - the reading of a failed navigation is its message
            reading.update(protocol="error: %s" % str(exc).splitlines()[0][:200], scheme="")
    finally:
        lab.doh.delay_types.clear()
    reading["quic"] = any(r["kind"] == "quic_request" and r["path"] == path for r in h3.record)
    reading["tcp"] = any(r["kind"] == "tcp_request" and r["path"] == path for r in h3.record)
    reading["asked"] = bool(lab.doh.queries_for(question, QTYPE_HTTPS))
    reading["key"] = (reading["protocol"], reading["scheme"], reading["quic"], reading["tcp"])
    return reading


def _line(label: str, reading: Dict[str, Any]) -> str:
    return "%s: nextHopProtocol %s, location.protocol %s, QUIC request %s, TCP request %s, the FakeDoh %s the HTTPS question" % (
        label, reading["protocol"], reading["scheme"] or "none", "yes" if reading["quic"] else "no", "yes" if reading["tcp"] else "no", "received" if reading["asked"] else "never received")


def _readings(tmp_path: Any, secure: bool, retail_arms: List[Any]) -> Dict[str, Dict[str, Any]]:
    """The retail arms (``(label, prefs, record)``) and then ours, each on a fresh browser and a new name of one lab, with the HTTP/3 server of the test."""
    lab = Lab(tmp_path)
    h3 = H3Server("127.0.0.1", certificate=lab.site_certificate)
    try:
        readings: Dict[str, Dict[str, Any]] = {}
        for label, prefs, record in retail_arms:
            with retail_tab(lab, dict(shared.RETAIL_USER_PREFS, **HTTP3_PREFS, **prefs)) as (evaluate, _pause, goto):
                readings[label] = _arm(lab, h3, goto, evaluate, secure, record)
        with ours_tab(lab, "socks5", lab.trust_model(), tmp_path, extra_prefs=HTTP3_PREFS) as (evaluate, _pause, goto, _proxy):
            readings["ours"] = _arm(lab, h3, goto, evaluate, secure, True)
        return readings
    finally:
        h3.close()
        lab.close()


def _listing(readings: Dict[str, Dict[str, Any]], labels: List[str]) -> str:
    return "; ".join(_line(label, readings[label]) for label in labels)


def _control(readings: Dict[str, Dict[str, Any]], expected: Dict[str, Any]) -> None:
    listing = _listing(readings, list(expected))
    if any(readings[label]["key"] != key or not readings[label]["asked"] for label, key in expected.items()):
        raise BrokenControl("retail Firefox 159 in TRR mode 3 did not read the first visit the controls expect (%s; every arm with the HTTPS question received), so the lab or the reference is broken and this says nothing about ours. %s"
                            % ("; ".join("%s: %s" % (label, key) for label, key in expected.items()), listing))


def test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_h3_as_retail_in_trr_mode_3_does(tmp_path):
    readings = _readings(tmp_path, True, [("retail, HE off", {HAPPY_EYEBALLS: False}, True), ("retail, HE on", {HAPPY_EYEBALLS: True}, True), ("retail, no record", {HAPPY_EYEBALLS: False}, False)])
    _control(readings, {"retail, HE off": H3_FIRST, "retail, HE on": H2_FIRST, "retail, no record": H2_FIRST})
    ours, reference = readings["ours"], readings["retail, HE off"]
    problems = []
    if ours["key"] != reference["key"] or not ours["asked"]:
        problems.append("ours behind a SOCKS5 proxy does not read the first visit to an h3 site as retail in TRR mode 3 without Happy Eyeballs does (retail: h3 over QUIC, no TCP request)")
    if ours["key"] == readings["retail, HE on"]["key"]:
        problems.append("ours reads what retail with Happy Eyeballs on reads: the declared difference (a channel with a proxy has no Happy Eyeballs, nsHttpChannel.cpp:8360) is gone or never held")
    assert not problems, "; ".join(problems) + ". " + _listing(readings, ["retail, HE off", "retail, HE on", "retail, no record", "ours"])


def test_the_first_navigation_to_an_http_origin_of_an_h3_site_is_upgraded_and_h3_as_retail_in_trr_mode_3_does(tmp_path):
    readings = _readings(tmp_path, False, [("retail, HE off", {HAPPY_EYEBALLS: False}, True), ("retail, HE on", {HAPPY_EYEBALLS: True}, True)])
    _control(readings, {"retail, HE off": H3_FIRST, "retail, HE on": H3_FIRST})
    ours = readings["ours"]
    problems = []
    if ours["key"] != H3_FIRST or not ours["asked"]:
        problems.append("ours behind a SOCKS5 proxy does not upgrade the navigation to an http origin that has an h3 HTTPS record and read h3, as retail in TRR mode 3 does (retail: https:, h3 over QUIC)")
    assert not problems, "; ".join(problems) + ". " + _listing(readings, ["retail, HE off", "retail, HE on", "ours"])
