"""E2E: a page of an http origin that has an HTTPS record, loaded behind an HTTP proxy that accepts a CONNECT to the origin's port, reads what retail Firefox 159 of a user at home (directly connected, TRR mode 3) reads for the same origin and record.

The reference. Behind a proxy the browser is the one machine of a user at home with Firefox 159 and the line of home (core decision ``core-19``, "like a machine at home with DoH": behind any proxy the browser behaves as a normal user with Firefox and the connection of home, and "retail behind the proxy" is not the reference).
Inside the tunnel of the session ours resolves the origin with the DoH of the session and asks the HTTPS record as the direct retail does (``StealthChannelAsksForTheRecordInATunnel``), so a page whose origin has the record is upgraded to ``https`` and its TLS goes where the record says, host and port. The reference is therefore ``retail, direct, TRR 3, record``, which reads ``https:`` and is served over TLS; retail behind
the proxy (it does not ask the record through an http proxy, ``nsHttpChannel.cpp:1113``) is a reading of the message, not the expected value. Before this the CONNECT of ours named the port of the origin, the TLS fell on the plain port and the page did not open (``SSL_ERROR_UNKNOWN``, found by this test).

What it proves. Behind an http or https proxy whose road the core measured as one that accepts a CONNECT to port 80 (``forms.port_80`` ``accepted``), ours sends the request of an ``http://`` page in a tunnel, a ``CONNECT <name>:<port>`` with the GET written inside it
(``juggler/SessionRoute.js`` ``tunnelFlagFor``: ``ALWAYS_TUNNEL_VIA_PROXY``, a decision of the project, ``tests/gates/proxy_requests_beyond_stock.json`` ``page-plain-http-connect-to-port-80-where-the-road-accepts-it``); retail Firefox 159 sends it to the proxy in the absolute form
(``GET http://<name>:<port>/``). The two forms are a difference the proxy sees and the site reads in its request lines (declared and measured by the cells of the dual-stack matrix, ``connect-port-80-http-page``). This test is about the OTHER thing the form could change: the
channel of a tunnelled request does not ask the HTTPS record of its origin (``nsHttpChannel.cpp:8334-8344``) and the channel of an absolute request might, and a navigation to ``http://<name>:<port>/`` whose origin has the record is upgraded to ``https`` by the record
(``nsHttpChannel::MaybeUseHTTPSRRForUpgrade`` and ``OnHTTPSRRAvailable``, ``netwerk/protocol/http/nsHttpChannel.cpp:1071-1164`` and ``:11715``, under ``network.dns.upgrade_with_https_rr``, true). For a channel with a proxy of type http the DNS strategy of the channel is the proxy's
(``netwerk/protocol/http/nsHttp.cpp:1169``, ``nsHttpChannel.cpp:1113``: ``shouldSkipUpgradeWithHTTPSRR`` skips the lookup when it is not ``PROXY_DNS_STRATEGY_ORIGIN``), so retail BEHIND THE PROXY does not upgrade, and that is a reading of the proxy, not of the user at home. The measure decides: if ours and the direct retail read
different things the test stays red, and it is never loosened.

What a site can read. ``location.protocol`` of the page it was loaded as, and the scheme and the port of the connection its own servers saw. A page upgraded by the record reads ``https:`` and is served over TLS, by the TLS site of the lab at the port of the record or at the port of the origin; one that is not reads ``http:`` and is served in plain by the plain page.
The port that served is not asserted, the attempt at the port of the record is (the proxy of our arm records it, whichever attempt wins): Happy Eyeballs tries the endpoints of the record first and the plain origin after them (third_party/rust/happy-eyeballs/src/lib.rs:1630-1643), and starts the next attempt in parallel when the
first one is not through after ``network.http.happy_eyeballs_connection_attempt_delay`` (50 ms, modules/libpref/init/StaticPrefList.yaml:17361-17363), so on a slow handshake the port of the origin is reached too.
A real https origin speaks TLS at that port, and so does the port of the plain page of this lab
(``Lab`` ``page_speaks_tls``): the page is then served over TLS by it.

One lab (``_proxy_lab.Lab``: a FakeDoh, the CA, the plain page, the TLS site, the lab proxies; loopback only), one fresh browser per arm and a new name of the zone for each, because a browser caches the HTTPS record after its first lookup. In every arm of the proxy the name has the record
``1 . alpn=http/1.1 port=<port of the TLS site of the lab>`` under ``_<port of the plain page>._https.<name>``, and the stimulus is the top-level navigation to ``http://<name>:<port of the plain page>/``, waited to its load. The arms:

* ``retail, direct, TRR 3, record`` and ``retail, direct, TRR 3, no record``: the control of the lab, as ``test_a_proxied_request_is_upgraded_by_the_https_record_as_retail_in_trr_mode_3_e2e.py`` has it: the first reads ``https:`` served over TLS, the second ``http:`` served by the plain page only;
  otherwise ``_stock_twin.BrokenControl`` is raised, because the lab or the reference is broken and that says nothing about ours;
* ``retail, through the HTTP lab proxy, native resolver, record``: retail Firefox 159 of a user at home behind an http proxy (``_dualstack_cells.retail_road_prefs``: only the proxy and its port; no TRR pref, the lookups are the proxy's), on the retail user's values of the checks of the network
  (``_trr_columns.RETAIL_USER_PREFS``, as the model has them: the connectivity check decides whether a channel may ask the HTTPS record);
* ``retail, through the HTTP lab proxy, TRR 3, record``: the same with ``network.trr.mode`` 3 and the DoH of the lab, the resolver ours has;
* ``ours, through the HTTP lab proxy, record``: ours launched as the product launches it (the proxy goes to the core, which measures the road through it: the twin of its echo probe at port 80 is carried to the plain echo of the lab by ``LabProxy`` after ``declare_exit``
  (``_lab_echo.route``), so the core declares ``forms.port_80`` ``accepted``), with the page the first request it makes to the origin.

The reading, per arm of the proxy: ``location.protocol``, the ``(scheme, port)`` of every request the plain page and the TLS site answered for ``/`` (``Lab.requests``) and the FORM the proxy of that arm saw for the origin: the ``(command, form)`` of its records
at the port of the plain page and at the port of the TLS site (``form`` is ``connect`` for ``CONNECT <target>:<port>`` and ``absolute`` for ``GET http://<name>:<port>/``, ``_dualstack_proxies._serve_http``). The records are kept by port, not by target: ours names the ADDRESS the browser resolved in the CONNECT
(``CONNECT 127.0.0.1:<port>``, where the road accepts addresses, core decision ``core-19``) and retail names the host in the absolute form. The control that ours tunnelled holds when every record at those two ports is a CONNECT and there is one: the tunnel is the one of the page or, if ours upgraded it, the one of the TLS site. One proxy per arm, started and stopped by the arm (as ``stock_page`` does).

The control of the form. The two retail arms must have sent the page to the proxy in the absolute form, and ours in a tunnel: if ours did not tunnel, the lab did not make the core measure that the proxy accepts a CONNECT to port 80 (or the engine did not ask for the tunnel), and what ours reads says nothing about the tunnel;
``BrokenControl`` says it, with the CONNECTs to port 80 the proxy of ours recorded (the probe of the core). If a retail arm did not send the absolute form, ``BrokenControl`` too.

The verdict. Ours reads what the direct retail arm with the record reads (``https:``, served over TLS), in ``location.protocol`` and in the schemes of the servers that answered (the port is not compared, for the race above). The two arms of retail behind the proxy are in the message of a failure with their forms, as readings of the proxy: they are not the expected value. The message lists every reading and the forms.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail), on the engine under test of the series' gate.
"""
from __future__ import annotations

import contextlib
from typing import Any, Dict, Iterator, List, Tuple

import pytest

import _dualstack_cells as cells
import _proxy_lab as lab_of
import _trr_columns as shared
from _doh_servers import QTYPE_HTTPS
from _dualstack_dns import encode_https
from _lab_timeline import timeline
from _proxy_lab import Lab, LabProxy, ours_tab, retail_tab
from _stock_twin import BrokenControl

pytestmark = pytest.mark.e2e

#: The ALPN the TLS site of the lab selects, and the one the HTTPS record names: a browser told to connect with an ALPN fails a connection whose server selects none and falls back to the origin's own port.
ALPN = "http/1.1"
#: The two forms the page can reach the proxy in, as ``_dualstack_proxies`` records them (``form``).
TUNNEL, ABSOLUTE = "connect", "absolute"


def _secured(reading: Dict[str, Any]) -> Tuple[str, List[str]]:
    """What a reading says without the port: the protocol of the page and the schemes of the servers that answered (``https``: served over TLS). The port is a race of Mozilla's (see the docstring of the module)."""
    return reading["protocol"], [scheme for scheme, _port in reading["served"]]


def _line(label: str, reading: Dict[str, Any]) -> str:
    text = "%s: location.protocol %s, served by %s" % (label, reading["protocol"], reading["served"] or "no server of the lab")
    if "forms" in reading:
        text += ", the proxy saw %s" % (reading["forms"] or "nothing for the origin")
    return text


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


def _forms(lab: Lab, proxy: LabProxy, mark: int) -> List[Tuple[str, str, int]]:
    """What the proxy was asked for the origin after ``mark``: ``(command, form, port)`` of its records at the port of the plain page and at the port of the TLS site, without repeats, in the order of the first.
    The records are kept by PORT and not by the target they name: behind a proxy whose road accepts addresses the engine makes the tunnel name the address the browser resolved (``CONNECT 127.0.0.1:<port>``, the first address of the DoH answer;
    core decision ``core-19``, ``StealthConnectTarget.cpp``), while retail sends the name in the absolute form (``GET http://<name>:<port>/``), so a filter on the name would read the tunnel of ours as nothing. The two ports are the lab's own and
    nothing else of the lab uses them (the DoH, the probes of the exit and the echoes are at other ports), and the proxy of an arm is started for that arm alone."""
    seen: List[Tuple[str, str, int]] = []
    for record in proxy.records[mark:]:
        if record.get("port") in (lab.page_port, lab.site_port):
            entry = (str(record.get("command")), str(record.get("form")), int(record["port"]))
            if entry not in seen:
                seen.append(entry)
    return seen


def _recorded(lab: Lab, proxy: LabProxy, mark: int) -> List[Tuple[str, Any, int, Any]]:
    """The records of the proxy after ``mark`` at the two ports of the origin as ``(command, target, port, outcome)``: what a failure message shows of the origin's requests, whatever name or address they carry."""
    return [(str(r.get("command")), r.get("target"), int(r["port"]), r.get("outcome")) for r in proxy.records[mark:] if r.get("port") in (lab.page_port, lab.site_port)]


def _read_behind(lab: Lab, goto: Any, evaluate: Any, proxy: LabProxy, name: str) -> Dict[str, Any]:
    """:func:`_read` with the HTTPS record, and the forms the proxy saw while it ran (``forms``) with the records they come from (``records``)."""
    mark = len(proxy.records)
    reading = _read(lab, goto, evaluate, name, True)
    reading["forms"] = _forms(lab, proxy, mark)
    reading["records"] = _recorded(lab, proxy, mark)
    return reading


@contextlib.contextmanager
def _retail_behind_the_proxy(lab: Lab, native: bool) -> Iterator[Tuple[Any, Any, LabProxy]]:
    """Retail Firefox 159 behind a lab proxy of its own of the kind http, on the road a user's settings write: ``(evaluate, goto, proxy)``. The proxy is started for it and stopped after the browser ended."""
    proxy = lab_of._start_proxy(lab, "http", "retail-" + ("native" if native else "trr3"))
    try:
        road = cells.retail_road_prefs({"kind": "http", "host": "127.0.0.1", "port": proxy.port})
        with lab_of._retail_driver(lab, native=native, prefs=dict(shared.RETAIL_USER_PREFS, **road)) as (driver, _pause):
            yield driver.eval, driver.goto, proxy
    finally:
        proxy.stop()


def _only(reading: Dict[str, Any], form: str, ports: Tuple[int, ...]) -> bool:
    """True when the proxy saw the origin at ``ports`` in ``form`` and in no other, and saw it at least once."""
    return {f for _command, f, port in reading["forms"] if port in ports} == {form}


def test_an_http_page_in_a_connect_to_its_origin_reads_as_retail_does_in_the_absolute_form_when_the_origin_has_an_https_record(tmp_path):
    lab = Lab(tmp_path, site_alpn=[ALPN], page_speaks_tls=True)
    try:
        assert shared.certificate_covers(lab.site_certificate[0], shared.new_name(lab)), "the certificate of the TLS site of the lab does not cover a new name of the zone"
        labels = ("retail, direct, TRR 3, record", "retail, direct, TRR 3, no record", "retail, through the HTTP lab proxy, native resolver, record",
                  "retail, through the HTTP lab proxy, TRR 3, record", "ours, through the HTTP lab proxy, record")
        names = {label: shared.new_name(lab) for label in labels}
        assert all(name.endswith("." + lab_of.ZONE) for name in names.values()), "every name is in the zone the certificate of the TLS site covers (*.%s)" % lab_of.ZONE
        readings: Dict[str, Dict[str, Any]] = {}
        # The control of the lab: retail directly connected, with and without the record, as the model of this test reads it.
        with retail_tab(lab, shared.RETAIL_USER_PREFS) as (evaluate, _pause, goto):
            readings[labels[0]] = _read(lab, goto, evaluate, names[labels[0]], True)
        with retail_tab(lab, shared.RETAIL_USER_PREFS) as (evaluate, _pause, goto):
            readings[labels[1]] = _read(lab, goto, evaluate, names[labels[1]], False)
        direct = "; ".join(_line(label, readings[label]) for label in labels[:2])
        if _secured(readings[labels[0]]) != ("https:", ["https"]) or readings[labels[1]] != {"protocol": "http:", "served": [("http", lab.page_port)]}:
            raise BrokenControl("retail Firefox 159 in TRR mode 3, directly connected, did not read https: from the page whose origin has the HTTPS record (served over TLS) and http: from the page whose origin has none (served by the plain page), "
                                "so the lab or the reference is broken and this says nothing about ours. %s TLS handshakes the servers of the lab saw fail: %s. %s" % (direct, lab.tls_errors or "none", timeline(lab.doh, [])))
        # The two retail arms behind the proxy of an http kind, which must send the page in the absolute form.
        for label, native in ((labels[2], True), (labels[3], False)):
            with _retail_behind_the_proxy(lab, native) as (evaluate, goto, proxy):
                readings[label] = _read_behind(lab, goto, evaluate, proxy, names[label])
        everything = "; ".join(_line(label, readings[label]) for label in labels[2:4])
        wrong = [label for label in labels[2:4] if not _only(readings[label], ABSOLUTE, (lab.page_port,))]
        if wrong:
            raise BrokenControl("retail Firefox 159 behind the HTTP lab proxy did not send the page of the origin in the absolute form (%s), so the lab does not make retail send what a user at home sends and this says nothing about ours. %s" % (", ".join(wrong), everything))
        with ours_tab(lab, "http", lab.trust_model(), tmp_path) as (evaluate, _pause, goto, proxy):
            readings[labels[4]] = _read_behind(lab, goto, evaluate, proxy, names[labels[4]])
            seen = timeline(lab.doh, [proxy])
            port_80 = [(str(r.get("command")), str(r.get("target")), r.get("outcome")) for r in proxy.records if r.get("port") == 80]
        listing = "; ".join(_line(label, readings[label]) for label in labels[2:])
        if not _only(readings[labels[4]], TUNNEL, (lab.page_port, lab.site_port)):
            raise BrokenControl("ours behind the HTTP lab proxy did not send the page of the origin in a CONNECT, so the lab did not make the core measure that the proxy accepts a CONNECT to port 80 (or the engine did not ask for the tunnel) and what ours reads says "
                                "nothing about the tunnel. The CONNECTs and requests to port 80 the proxy recorded (command, target, outcome): %s. The records at the port of the plain page and at the port of the TLS site (command, target, port, outcome): %s. %s"
                                % (port_80 or "none", readings[labels[4]]["records"] or "none", listing))
        ours_reading, direct_reading = readings[labels[4]], readings[labels[0]]
        assert lab.site_port in {port for _command, _form, port in ours_reading["forms"]}, (
            "ours behind an HTTP proxy never asked the proxy for the port of the HTTPS record (%d), which Happy Eyeballs tries first; the records at the two ports of the origin: %s. %s" % (lab.site_port, ours_reading["records"], listing))
        native_reading, trr3_reading = readings[labels[2]], readings[labels[3]]
        # The verdict is on the protocol and on the schemes of the servers that answered; the forms are the control above. The reference is retail directly connected (the user at home, core-19);
        # retail behind the proxy is a reading in the message.
        ours_verdict, direct_verdict = _secured(ours_reading), _secured(direct_reading)
        assert ours_verdict == direct_verdict, (
            "ours behind an HTTP proxy, in a CONNECT to the origin, did not read what retail Firefox 159 of a user at home reads for a page whose origin has an HTTPS record (retail, directly connected, TRR 3: %s; ours: %s). "
            "For reference, retail behind the proxy in the absolute form read: native resolver %s, TRR 3 %s. %s\n  %s"
            % (direct_verdict, ours_verdict, (native_reading["protocol"], native_reading["served"]), (trr3_reading["protocol"], trr3_reading["served"]), listing, seen))
    finally:
        lab.close()
