"""E2E: behind a proxy a site gets one HTTP/2 connection for requests that retail Firefox connected directly serves on one, and two contexts, or a host that skips the proxy and one that takes it, never share one.

What a page reads. Retail Firefox 162 connected directly serves six requests made at once to a name it has never asked for on one connection (it opens more, and the ones that find that the first is
ready are recognised as doubles by a key made of the address of the site, their requests move and they close with none), and it serves a second name with the same address and a certificate that
covers it on that connection too, with a connect time of 0 in Resource Timing. Behind a proxy Mozilla makes no such key: the page reads a connect time on each of the six, and another for the second
name. A third name of the same certificate that the server does not serve on that connection (421, Misdirected Request) is asked again; where that retry lands is not judged.

The server is one HTTP/2 site on loopback for every name, with one certificate for the three names of a round. It numbers its connections and records, for each request, the connection and the name of
the handshake (SNI), so what the browser shared is read by the server; the page reads the connect time.

The arms: retail Firefox 162 connected directly (the control, ``BrokenControl`` if it does not serve them on one connection), ours behind the lab HTTP proxy, the lab HTTPS proxy in HTTP/1.1 and in
HTTP/2, the lab SOCKS5 proxy and the lab SOCKS5 proxy that takes names only. The retail arm is connected DIRECTLY on purpose: what a site reads of a user behind any proxy has to be what it reads of the
retail Firefox of a home user. Retail behind a proxy makes no key and is not the reference.

Behind an HTTPS proxy that speaks HTTP/2 the first HTTP/2 session of the browser is the one with the proxy, which is not a connection to the site; the certificate of the lab proxy covers the names of the
site too here, so that a browser that took it for one would ask it for a name, and be refused.

On that road a visit in which the site received one request twice is not judged, and another takes its place. This is a defect in Mozilla's HTTP/2 code (D86): a tunnel closed in the middle of a DATA
frame leaves ``Http2Session`` in ``PROCESSING_DATA_FRAME`` with no stream (``Http2Session.cpp``: ``CloseStream`` moves it away, ``WriteSegments`` puts it back after a soft stream error), it returns
``NS_ERROR_UNEXPECTED``, the whole session with the proxy is closed with every tunnel, and the request in flight is sent again on a new connection. The second connection of such a visit is not one the
browser chose to open for the site. The server reads the fact (the same request, answered twice), so no threshold decides it. Retail Firefox behind a proxy has not been measured for this.

Isolation, on ours: two contexts with the same proxy never share a connection, and a host the context sends past the proxy and one that takes the proxy never share one; in each the positive control is
that within one context the two names do share.
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Tuple

import pytest

from _proxy_lab import FETCH_DEADLINE_S, PAGE, ZONE, H2SiteServer, Lab, ours_tab, retail_tab
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: How long the site holds the TLS handshake of every new connection (the stimulus of the lab): every one of the six requests is made while the first connection is not ready, and a connection a
#: request waited for reads at least this connect time.
CONNECT_HOLD_MS = 200
AT_ONCE = 6
#: The roads of the proxied arms: ``(kind, names_only, h2)``. ``socks5`` takes a name and an address, ``socks5-names`` refuses an address. ``https`` is an HTTPS proxy that speaks HTTP/1.1, where each
#: tunnel is a connection of its own to the proxy; ``https-h2`` one that speaks HTTP/2, where the tunnels are streams of the one session with the proxy.
ROADS = {"http": ("http", False, False), "https": ("https", False, False), "https-h2": ("https", False, True), "socks5": ("socks5", False, False), "socks5-names": ("socks5", True, False)}
#: Visits of one browser behind an HTTPS proxy, each with new names: how many connections Firefox opens for six requests made at once is a race of its own, and one visit could pass with a difference still there.
HTTPS_VISITS = 5
#: Visits behind an HTTPS proxy that speaks HTTP/2. Each visit is a new top-level site, so a new session with the proxy, and the browser reports that session under the site
#: it was opened for: a browser that took it for a connection to the site does so only when the address of the name is known before the handshake with the proxy ends. Both
#: happen inside the browser, and all it sends after it has the address goes over that session, so the lab cannot order them. Against a browser without the hook of the engine
#: that keeps the session from being taken so, this test is red only in some runs, 15 visits too: a green run does not prove the hook is there. Both without the hook:
#: https://github.com/oss-invisible/playwright/actions/runs/52023388046 (red), https://github.com/oss-invisible/playwright/actions/runs/52027857556 (green).
H2_PROXY_VISITS = 15


class CoalescingSite(H2SiteServer):
    """The h2 site of the lab with one certificate for several names (``add_shared``), so a browser may serve them on one connection. A name of ``misdirected`` is answered 421 on a connection whose
    handshake named another. Each record of ``streams`` also has ``sni``."""

    def __init__(self, ca: Any) -> None:
        self.misdirected: List[str] = []
        super().__init__(ca)

    def add_shared(self, names: List[str]) -> None:
        context = self._context_of_many(names)
        with self._lock:
            for name in names:
                self._contexts[name.lower()] = context

    def _context_of_many(self, names: List[str]) -> Any:
        import ssl

        certificate, key = self._ca.leaf("h2-shared-" + names[0], names, [], None)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.set_alpn_protocols(["h2"])
        context.load_cert_chain(str(certificate), str(key))
        return context

    def _server_name_seen(self, tls: Any, server_name: Any, context: Any) -> None:
        super()._server_name_seen(tls, server_name, context)
        tls.lab_sni = (server_name or "").lower()

    def _h2(self, tls: Any, number: int, pair: Any) -> None:
        import h2.config
        import h2.connection
        import h2.events
        import h2.exceptions

        sni = getattr(tls, "lab_sni", "")
        connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=False, header_encoding="utf-8"))
        connection.initiate_connection()
        tls.sendall(connection.data_to_send())
        while True:
            data = tls.recv(65536)
            if not data:
                return
            try:
                events = connection.receive_data(data)
            except h2.exceptions.ProtocolError:
                tls.sendall(connection.data_to_send())
                return
            for event in events:
                if isinstance(event, h2.events.RequestReceived):
                    request = dict(event.headers)
                    name = request.get(":authority", "").split(":")[0]
                    path = request.get(":path", "/")
                    refused = name in self.misdirected and name != sni
                    with self._lock:
                        order = self._streams_on.get(number, 0)
                        self._streams_on[number] = order + 1
                        self.streams.append({"conn": number, "host": name, "path": path, "order": order, "sni": sni, "status": 421 if refused else 200})
                    body = b"" if refused else (PAGE.encode() if path == "/" else b"x")
                    connection.send_headers(event.stream_id, [(":status", "421" if refused else "200"), ("content-type", "text/html; charset=utf-8" if path == "/" else "text/plain"),
                                                              ("content-length", str(len(body))), ("access-control-allow-origin", "*"), ("timing-allow-origin", "*"), ("cache-control", "no-store")])
                    connection.send_data(event.stream_id, body, end_stream=True)
                elif isinstance(event, h2.events.DataReceived):
                    connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, h2.events.ConnectionTerminated):
                    return
            out = connection.data_to_send()
            if out:
                tls.sendall(out)


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("one-connection"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def site(lab):
    made = CoalescingSite(lab.ca)
    made.hold_handshakes(CONNECT_HOLD_MS / 1000)
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    return lab.trust_model()


# ------------------------------------------------------------------------------------------------------- what a page does
def _names(lab: Lab, site: CoalescingSite, count: int) -> List[str]:
    """``count`` new names of the zone, one certificate for all, that the FakeDoh answers at the loopback."""
    import secrets

    names = ["n%s.%s" % (secrets.token_hex(6), ZONE) for _ in range(count)]
    for name in names:
        for asked in (name, "_%d._https.%s" % (site.port, name)):
            lab.doh.names[asked] = "127.0.0.1"
    site.add_shared(names)
    return names


def _top(lab: Lab, site: CoalescingSite) -> str:
    """The URL of the page of a new top-level site on ``site``."""
    import secrets

    name = "t%s.test" % secrets.token_hex(6)
    for asked in (name, "_%d._https.%s" % (site.port, name)):
        lab.doh.names[asked] = "127.0.0.1"
    lab._top_level.add(name)
    site.add_name(name)
    return "https://%s:%d/" % (name, site.port)


def _url(site: CoalescingSite, name: str, number: int = 0) -> str:
    return "https://%s:%d/x?%d" % (name, site.port, number)


def _fetch(evaluate: Callable[[str], Any], pause: Callable[[], Any], urls: List[str]) -> List[Dict[str, Any]]:
    """Starts the fetch of every URL of ``urls`` in one task of the page and waits for all: what the page reads of each (``{timing}`` or ``{error}``)."""
    evaluate("(%s).map((u) => window.__visit(u))" % json.dumps(urls))
    seen: Dict[str, Any] = {}

    def done() -> bool:
        for url in urls:
            if url not in seen:
                read = evaluate("window.__read(%s)" % json.dumps(url))
                if read is not None:
                    seen[url] = read
        return len(seen) == len(urls)

    if not wait_until(done, FETCH_DEADLINE_S, pause):
        pytest.fail("LAB FAILURE: the fetches %s did not end within %s s" % (urls, FETCH_DEADLINE_S), pytrace=False)
    return [seen[url] for url in urls]


def _page_tools(page: Any) -> Tuple[Callable[[str], Any], Callable[[], Any]]:
    """``(evaluate, pause)`` for :func:`_fetch` on a page this file opens itself: ``pause`` is the step of the poll that waits for the answers."""

    def evaluate(expression: str) -> Any:
        return page.evaluate("() => (%s)" % expression)

    def pause() -> None:
        page.wait_for_timeout(50)

    return evaluate, pause


def _conns(site: CoalescingSite, name: str) -> List[int]:
    """The numbers of the connections that carried a request for ``name`` and answered it 200."""
    return [s["conn"] for s in site.streams_of(name) if s["status"] == 200]


def _sent_twice(site: CoalescingSite, names: Tuple[str, ...]) -> List[Tuple[str, str]]:
    """``(name, path)`` of the requests for ``names`` that the site answered 200 more than once: every URL of a visit is fetched once, so the browser sent it again."""
    times = Counter((s["host"], s["path"]) for name in names for s in site.streams_of(name) if s["status"] == 200)
    return sorted(request for request, count in times.items() if count > 1)


def _unlike_retail(visits: List[Dict[str, Any]], retail: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The visits that did not read what retail connected directly reads: none is let through because another one was right."""
    return [visit for visit in visits if _verdict(visit) != _verdict(retail)]


def _the_proxy_answers_for_the_site_too(lab: Lab, monkeypatch: Any, kind: str) -> None:
    """The certificate of an HTTPS proxy of the lab covers the names of the zone as well, as the wildcard of a gateway could: a session with the proxy taken for a connection to the site would then be asked for
    a name of it, and this proxy refuses that. The certificate is read when the proxy is started."""
    if kind == "https":
        monkeypatch.setattr(lab, "proxy_certificate", lab.ca.leaf("proxy-covering", ["*." + ZONE], ["127.0.0.1"], None))


def _visit(lab: Lab, site: CoalescingSite, evaluate: Any, pause: Any, goto: Any, drop_sent_twice: bool = False) -> Optional[Dict[str, Any]]:
    """One visit of one browser: six requests at once to a new name, then a second name of the same certificate, then a third one the server answers 421 on a connection that did not name it.
    ``drop_sent_twice``: None for a visit in which the site received a request twice (the module docstring says why)."""
    first, second, third = _names(lab, site, 3)
    site.misdirected.append(third)
    goto(_top(lab, site))
    burst = _fetch(evaluate, pause, [_url(site, first, i) for i in range(AT_ONCE)])
    then = _fetch(evaluate, pause, [_url(site, second)])[0]
    elsewhere = _fetch(evaluate, pause, [_url(site, third)])[0]
    errors = [r["error"] for r in burst + [then, elsewhere] if "error" in r]
    if errors:
        pytest.fail("LAB FAILURE or a fetch that failed: %s" % errors, pytrace=False)
    twice = _sent_twice(site, (first, second, third)) if drop_sent_twice else []
    if twice:
        print("visit not judged, the site received these requests twice: %s" % [(name[:6], path) for name, path in twice])
        return None
    conns = _conns(site, first)
    if len(conns) != AT_ONCE or len(_conns(site, second)) != 1:
        each = [(s["conn"], s["path"], s["order"]) for name in (first, second) for s in site.streams_of(name)]
        pytest.fail("LAB FAILURE: the site recorded %d and %d requests for the two names, %d and 1 are needed; (connection, path, place on it) of each: %s"
                    % (len(conns), len(_conns(site, second)), AT_ONCE, each), pytrace=False)
    third_streams = site.streams_of(third)
    print("the site, streams (name, conn, sni, status): %s" % [(s["host"][:6], s["conn"], s["sni"][:6], s["status"]) for n in (first, second, third) for s in site.streams_of(n)])
    return {
        "burst_connections": len(set(conns)),
        "burst_opened": sum(1 for r in burst if r["timing"]["connect"] > 0),
        "second_on_the_first": _conns(site, second)[0] in conns,
        "second_opened": then["timing"]["connect"] > 0,
        "third_refused_first": third_streams[0]["status"] == 421,
        "third_asked_again": len(third_streams) > 1,
        "connect": [round(r["timing"]["connect"], 1) for r in burst] + [round(then["timing"]["connect"], 1), round(elsewhere["timing"]["connect"], 1)],
    }


#: What a visit reads of retail connected directly, and so of ours. Not the status the 421 retry ends with: Mozilla may give the retry a spare connection another name opened (measured on Firefox 159.0: retail reads [421, 421] then),
#: and whether one is idle at that moment is a matter of timing.
def _verdict(read: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in read.items() if key != "connect"}


@pytest.fixture(scope="module")
def retail_visit(lab, site):
    with retail_tab(lab) as (evaluate, pause, goto):
        read = _visit(lab, site, evaluate, pause, goto)
    print("retail, direct: %s" % read)
    if read["burst_connections"] != 1 or not read["second_on_the_first"] or read["second_opened"] or not read["third_refused_first"] or not read["third_asked_again"]:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 connected directly does not serve six requests and a second name of the certificate on one connection, or does not ask "
                            "the 421 name on it first and then again: %s" % read)
    return read


# ============================================================================================================ tests
@pytest.mark.parametrize("road", sorted(ROADS))
def test_behind_a_proxy_a_site_has_the_connections_it_has_on_retail_direct(road, lab, site, retail_visit, trust_model, tmp_path, monkeypatch):
    kind, names_only, h2 = ROADS[road]
    _the_proxy_answers_for_the_site_too(lab, monkeypatch, kind)
    with ours_tab(lab, kind, trust_model, tmp_path, names_only=names_only, h2=h2) as (evaluate, pause, goto, proxy):
        begun = len(lab.proxy_log)
        wanted = H2_PROXY_VISITS if h2 else HTTPS_VISITS if kind == "https" else 1
        visits: List[Dict[str, Any]] = []
        tried = 0
        while len(visits) < wanted and tried < 2 * wanted:
            tried += 1
            read = _visit(lab, site, evaluate, pause, goto, drop_sent_twice=h2)
            if read is not None:
                visits.append(read)
    connects = [r for r in lab.proxy_log[begun:] if r.get("command") == "CONNECT" and r.get("port") == site.port]
    forms = sorted({(r.get("target_kind"), r.get("outcome")) for r in connects})
    print("%s: ours %s; retail %s; the proxy was asked %s" % (road, visits, retail_visit, forms))
    assert forms == [("name" if names_only else "lit4", "ok")], "the control: the %s road asks the proxy for %s (a name only on the road that takes names only)" % (road, forms)
    if kind == "https":
        spoken = sorted({r.get("form") for r in connects})
        assert spoken == ["h2" if h2 else "connect"], "the control: the CONNECTs of the %s road are of the form %s" % (road, spoken)
    assert len(visits) == wanted, "LAB FAILURE: %d of %d visits could be judged, the site received a request twice in the other %d" % (len(visits), wanted, tried - len(visits))
    differing = _unlike_retail(visits, retail_visit)
    assert not differing, "behind the %s proxy the site does not have the connections retail direct gives it, on %d of %d visits: ours %s, retail %s" % (road, len(differing), len(visits), differing, retail_visit)


@pytest.mark.parametrize("road", sorted(ROADS))
def test_two_contexts_with_the_same_proxy_never_share_a_connection(road, lab, site, trust_model, tmp_path, monkeypatch):
    kind, names_only, h2 = ROADS[road]
    _the_proxy_answers_for_the_site_too(lab, monkeypatch, kind)
    first, second = _names(lab, site, 2)
    pages: List[Any] = []
    top = _top(lab, site)
    with ours_tab(lab, kind, trust_model, tmp_path, names_only=names_only, pages=pages, h2=h2) as (evaluate, pause, goto, proxy):
        context = pages[0].context.browser.new_context(proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port)}, ignore_https_errors=True)
        other = context.new_page()
        other_evaluate, other_pause = _page_tools(other)

        goto(top)
        other.goto(top, wait_until="load", timeout=45000)
        _fetch(evaluate, pause, [_url(site, first)])
        _fetch(evaluate, pause, [_url(site, second)])
        _fetch(other_evaluate, other_pause, [_url(site, first, 1)])
        _fetch(other_evaluate, other_pause, [_url(site, second, 1)])
    mine = [s["conn"] for name in (first, second) for s in site.streams_of(name) if s["path"] == "/x?0"]
    theirs = [s["conn"] for name in (first, second) for s in site.streams_of(name) if s["path"] == "/x?1"]
    assert len(mine) == 2 and len(theirs) == 2, "LAB FAILURE: the site recorded %s and %s" % (mine, theirs)
    assert not set(mine) & set(theirs), "two contexts with the same proxy shared a connection: %s and %s" % (mine, theirs)
    assert mine[0] == mine[1] and theirs[0] == theirs[1], "the positive control (isolation above holds): within one context the two names of the certificate are on one connection (%s, %s)" % (mine, theirs)


@pytest.mark.parametrize("road", ["http", "https", "https-h2", "socks5-names"])
def test_a_host_past_the_proxy_and_one_through_it_never_share_a_connection(road, lab, site, trust_model, tmp_path, monkeypatch):
    """Both orders: a connection made through the proxy first and a bypassed host after, and the reverse. The connections of the site judge both roads; what the proxy of the lab was asked can name the
    bypassed host only where the road asks it names (socks5-names; the others ask it an address)."""
    kind, names_only, h2 = ROADS[road]
    _the_proxy_answers_for_the_site_too(lab, monkeypatch, kind)
    through, past, control = _names(lab, site, 3)
    past_first, through_after = _names(lab, site, 2)  # a certificate of its own: no connection through the proxy exists when the one past it is made
    pages: List[Any] = []
    top = _top(lab, site)
    with ours_tab(lab, kind, trust_model, tmp_path, names_only=names_only, pages=pages, h2=h2) as (_evaluate, _pause, _goto, proxy):
        context = pages[0].context.browser.new_context(proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port), "bypass": "%s,%s" % (past, past_first)}, ignore_https_errors=True)
        page = context.new_page()
        evaluate, pause = _page_tools(page)

        page.goto(top, wait_until="load", timeout=45000)
        reads = [_fetch(evaluate, pause, [_url(site, name)])[0] for name in (through, past, control, past_first, through_after)]
    assert not [r["error"] for r in reads if "error" in r], "LAB FAILURE or a fetch that failed: %s" % reads
    conn = {name: _conns(site, name)[0] for name in (through, past, control, past_first, through_after)}
    asked = [str(r.get("target")) for r in lab.proxy_log if r.get("command") == "CONNECT" and r.get("port") == site.port]
    assert not [t for t in asked if past in t or past_first in t], "the control: the proxy is never asked the name of a bypassed host (%s)" % asked
    assert conn[past] != conn[through], "a host past the proxy was served by the connection made through it (%s)" % conn
    assert conn[through_after] != conn[past_first], "a host through the proxy was served by the connection made past it (%s)" % conn
    assert conn[control] == conn[through], "the positive control (isolation above holds): two names of the certificate through the proxy are on one connection (%s)" % conn
