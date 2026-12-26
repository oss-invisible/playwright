"""E2E: a page of an http origin that has an HTTPS record is loaded over https behind a SOCKS5 proxy, as retail Firefox 159 in TRR mode 3 loads it.

What it proves. Our channel behind a proxy runs the same TRR mechanism as Mozilla's TRR channel for the upgrade by the HTTPS record (``nsHttpChannel::MaybeUseHTTPSRRForUpgrade`` and ``OnHTTPSRRAvailable``): given the record, the navigation to the http origin is made over https. Why the reference is retail in TRR mode 3 and not default retail: default retail has no DoH in its profile and resolves through the system or the proxy, so mode 3 with the lab's DoH provider is the only way to make retail use the same resolver as ours.
It is NOT the parity of a page with the user at home. That parity is given by the dual-stack matrix, ``tests/_dualstack_matrix.py``: the column ``https_rr.<dest>`` (``https_rr.h3hint``, the one destination of the standard workload, :373, whose name has an HTTPS record, :130) reads whether the browser asks the HTTPS record of the name (``https_rr_readings``, :1560) in the proxy cells (``_proxy_cells``, :514-531) against the user at home on the road of the proxy (``road_references``, :405; ``ref_family``, :216). No cell of the matrix compares the upgrade itself (``location.protocol`` of the page after the navigation) with the user at home yet.

What a site can read. ``location.protocol`` of the page it was loaded as, and the scheme and the port of the connection its own servers saw. A browser that navigates to ``http://<name>:<port>/`` and finds an HTTPS
record for ``_<port>._https.<name>`` upgrades the navigation to ``https`` (``nsHttpChannel::MaybeUseHTTPSRRForUpgrade`` and ``OnHTTPSRRAvailable``, netwerk/protocol/http/nsHttpChannel.cpp:1071-1164 and :11715, under ``network.dns.upgrade_with_https_rr``, true) and
connects to the port the record names; one that does not loads the page over ``http``. The page reads ``https:`` from one and ``http:`` from the other, and the origin's servers see a TLS connection or a plain one.
The channel waits for the record and upgrades only when it is allowed to ask it: ``shouldSkipUpgradeWithHTTPSRR`` (:1089-1125) skips the lookup when the channel does not use TRR (``trrEnabled``, the mode of the
channel), when the network checker says HTTPS lookups are blocked (``canUseHTTPSRRonNetwork``), or when the DNS strategy of the channel is not the origin's (``ComputeProxyDNSStrategy`` != ``PROXY_DNS_STRATEGY_ORIGIN``: a
channel with a proxy).

The arms. One lab (``_proxy_lab.Lab``: a FakeDoh, the CA, the plain page, the TLS site, the lab proxies; loopback only), one fresh browser per arm and a new name of the zone for each, because a browser caches the HTTPS record after its first lookup:

* ``retail, record``: retail Firefox 159 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip), directly connected, resolving by DoH to the FakeDoh (``network.trr.mode`` 3, ``_proxy_lab.RETAIL_PREFS`` plus the
  provider of the lab), on a profile that already trusts the lab CA; the name has an HTTPS record;
* ``retail, no record``: the same browser and the same name of the zone, with no HTTPS record under ``_<port>._https.<name>`` (the name exists, NOERROR with no data);
* ``ours, record``: ours behind the SOCKS5 lab proxy, launched as the product launches it (the proxy goes to the core, the provider is the FakeDoh's), the name with the same record.

The prefs of retail and why: ``_proxy_lab.RETAIL_PREFS`` (``network.proxy.type`` 0 so it is directly connected, the first-run pages, the updater, telemetry, remote settings, OCSP off) with the two checks of the
network restored to the value of a retail user's Firefox (``_trr_columns.RETAIL_USER_PREFS``): the connectivity check decides whether a channel asks the HTTPS record of its origin (``canUseHTTPSRRonNetwork``).
HTTPS-First does not decide this test, and no pref of ``RETAIL_PREFS`` changes the upgrade: ``RETAIL_PREFS`` sets ``dom.security.https_first`` false, while the default of the source (modules/libpref/init/
StaticPrefList.yaml:5148) is true, but HTTPS-First upgrades only the default port unless ``dom.security.https_first_for_custom_ports`` (false, :5155) is set, and the navigation here is to the port of the plain page of the lab
(dom/security/nsHTTPSOnlyUtils.cpp:396-410), so it would not upgrade it with the pref on either; the ``retail, no record`` arm is the control, and it must stay ``http:``. The other prefs of ``RETAIL_PREFS``
(``network.lna.enabled``, the services of the browser) do not take part in the upgrade; ``security.OCSP.enabled`` 0 only means the TLS connection the upgrade makes does not ask an OCSP responder.

The record. ``1 . alpn=http/1.1 port=<port of the TLS site of the lab>``: the TLS site of the lab (``Lab`` ``site_port``, made with ``site_alpn`` so that it selects ``http/1.1``: a browser told to use an ALPN abandons a connection whose server selects none) answers HTTP/1.1 and its certificate is ``*.<zone>`` (``Lab.site_certificate``, signed by the lab CA),
so it covers every new name of the zone (the test checks the name is in the zone and the certificate's names). The origin of the navigation is the PLAIN page of the lab (``Lab.page_port``), so the upgrade makes the browser
load the page over TLS, at the port of the record (the TLS site) or at the port of the origin, and ``location.port`` stays the port of the plain page.
The port that served is not asserted, the attempt at the port of the record is (the proxy of our arm records it, whichever attempt wins): Happy Eyeballs tries the endpoints of the record first and the plain origin after them (third_party/rust/happy-eyeballs/src/lib.rs:1630-1643), and starts the next attempt in parallel when the
first one is not through after ``network.http.happy_eyeballs_connection_attempt_delay`` (50 ms, modules/libpref/init/StaticPrefList.yaml:17361-17363), so on a slow handshake the port of the origin is reached too.
A real https origin speaks TLS at that port, and so does the port of the plain page of this lab
(``Lab`` ``page_speaks_tls``): the page is then served over TLS by it.

The stimulus: the top-level navigation to ``http://<name>:<port of the plain page>/``, waited to its load.

The reading, per arm: ``location.protocol`` of the loaded page, and the ``(scheme, port)`` of every request the plain page and the TLS site of the lab answered for the page (``Lab.requests``). A navigation that fails
is the reading ``error: <the browser's message>``.

The control. ``retail, record`` reads ``https:`` and was served over TLS, once, by the TLS site or by the port of the plain page, and ``retail, no record`` reads ``http:`` and was served by the plain page only; otherwise ``_stock_twin.BrokenControl`` is raised with
every reading in the message: the lab or the reference is broken, and that says nothing about ours.

The verdict. Ours reads what retail read with the record: ``https:``, served over TLS once (the port is not compared, for the race above). The message of a failure lists every reading.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail), on the engine under test of the series' gate.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

import pytest

import _proxy_lab as lab_of
import _trr_columns as shared
from _doh_servers import QTYPE_HTTPS
from _dualstack_dns import encode_https
from _lab_timeline import timeline
from _proxy_lab import Lab, ours_tab, retail_tab
from _stock_twin import BrokenControl

pytestmark = pytest.mark.e2e

#: The ALPN the TLS site of the lab selects, and the one the HTTPS record names: a browser told to connect with an ALPN fails a connection whose server selects none and falls back to the origin's own port.
ALPN = "http/1.1"


def _read(lab: Lab, goto: Any, evaluate: Any, name: str, record: bool) -> Dict[str, Any]:
    """One arm: the navigation to the plain page of the lab under ``name`` with or without the HTTPS record of its origin, and what the page and the servers say of it."""
    question = shared.https_question(lab.page_port, name)
    if record:
        lab.doh.records[(question, QTYPE_HTTPS)] = encode_https("1 . alpn=%s port=%d" % (ALPN, lab.site_port))
    else:
        shared.name_without_https_record(lab, lab.page_port, name)
    mark = len(lab.requests)
    try:
        goto("http://%s:%d/" % (name, lab.page_port))
    except Exception as exc:  # noqa: BLE001 - the reading of a failed navigation is its message
        return {"protocol": "error: %s" % str(exc).splitlines()[0][:200], "served": []}
    served = [(r["scheme"], r["port"]) for r in lab.requests[mark:] if r["path"] == "/"]
    return {"protocol": evaluate("location.protocol"), "served": served}


def _secured(reading: Dict[str, Any]) -> Tuple[str, List[str]]:
    """What a reading says without the port: the protocol of the page and the schemes of the servers that answered (``https``: served over TLS). The port is a race of Mozilla's (see the docstring of the module)."""
    return reading["protocol"], [scheme for scheme, _port in reading["served"]]


def _line(label: str, reading: Dict[str, Any]) -> str:
    return "%s: location.protocol %s, served by %s" % (label, reading["protocol"], reading["served"] or "no server of the lab")


def test_a_navigation_to_an_http_origin_with_an_https_record_is_upgraded_behind_a_proxy_as_retail_does(tmp_path):
    lab = Lab(tmp_path, site_alpn=[ALPN], page_speaks_tls=True)
    try:
        assert shared.certificate_covers(lab.site_certificate[0], shared.new_name(lab)), "the certificate of the TLS site of the lab does not cover a new name of the zone"
        names: List[Tuple[str, str]] = [(label, shared.new_name(lab)) for label in ("retail, record", "retail, no record", "ours, record")]
        assert all(name.endswith("." + lab_of.ZONE) for _label, name in names), "every name is in the zone the certificate of the TLS site covers (*.%s)" % lab_of.ZONE
        readings: Dict[str, Dict[str, Any]] = {}
        with retail_tab(lab, shared.RETAIL_USER_PREFS) as (evaluate, _pause, goto):
            readings["retail, record"] = _read(lab, goto, evaluate, names[0][1], True)
        with retail_tab(lab, shared.RETAIL_USER_PREFS) as (evaluate, _pause, goto):
            readings["retail, no record"] = _read(lab, goto, evaluate, names[1][1], False)
        listing = "; ".join(_line(label, readings[label]) for label in ("retail, record", "retail, no record"))
        with_record, without = readings["retail, record"], readings["retail, no record"]
        if _secured(with_record) != ("https:", ["https"]) or without != {"protocol": "http:", "served": [("http", lab.page_port)]}:
            raise BrokenControl("retail Firefox 159 in TRR mode 3 did not read https: from the page whose origin has the HTTPS record (served over TLS) and http: from the page whose origin has none (served by the plain page), "
                                "so the lab or the reference is broken and this says nothing about ours. %s. TLS handshakes the servers of the lab saw fail: %s; certificate of the TLS site: %s\n  %s"
                                % (listing, lab.tls_errors or "none", lab.site_certificate[0], timeline(lab.doh, [])))
        with ours_tab(lab, "socks5", lab.trust_model(), tmp_path) as (evaluate, _pause, goto, proxy):
            readings["ours, record"] = _read(lab, goto, evaluate, names[2][1], True)
            seen = timeline(lab.doh, [proxy])
            asked_ports = sorted({int(r["port"]) for r in proxy.records if r.get("port") in (lab.page_port, lab.site_port)})
        assert lab.site_port in asked_ports, (
            "ours behind a SOCKS5 proxy never asked the proxy for the port of the HTTPS record (%d), which Happy Eyeballs tries first; ports asked: %s\n  %s" % (lab.site_port, asked_ports, seen))
        assert _secured(readings["ours, record"]) == _secured(with_record), (
            "ours behind a SOCKS5 proxy did not load the page of an http origin with an HTTPS record as retail in TRR mode 3 does (retail: https:, served over TLS). %s; %s\n  %s"
            % (listing, _line("ours, record", readings["ours, record"]), seen))
    finally:
        lab.close()
