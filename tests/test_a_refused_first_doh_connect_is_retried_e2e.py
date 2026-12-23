"""E2E: a page still loads when the proxy refuses the connections the browser opens to the DoH server, as it does on retail connected directly.

The browser resolves a name it has never seen with DNS over HTTPS. Behind a proxy that lookup is a connection to the DoH server through the proxy, and a proxy may refuse a connection
(a 502 from an HTTP or HTTPS proxy, a general failure from a SOCKS5 one) and accept the next one a moment later. A lookup that does not try again after that refusal fails the page, where a
lookup of retail does not fail at all: retail connected directly has no proxy to refuse it and loads the page.

The lab (``_proxy_lab``): loopback only, the FakeDoh, the CA of the lab, a TLS site whose names are the zone of the FakeDoh. Ours is launched as the product launches it, behind a lab proxy of
the kind under test (P1, the launch proxy). The page runs in a NEW context made through the product, with a lab proxy of the same kind of its own (P2). The browser itself and its background
services keep P1; only P2 is armed. After the launch, just before the visit, P2 is armed to refuse the next CONNECT(s) to the DoH server's port (502, or SOCKS5 reply 1), and the DoH connections
the browser holds are closed so that the lookup of the visit opens a new one. Both proxies answer nothing but success at the launch, because the core refuses a proxy that gives a 4xx to a
CONNECT to an address.

Why the red on an engine without the fix is deterministic, by construction. A lookup of a context resolves by DoH through the proxy of its own context, and the DoH tunnel is not shared between
proxies, so P2 carries the DoH of the page's context and of nothing else: the page's context is the only user of P2, and every CONNECT to the DoH server that P2 refuses is a lookup of the
page's context. No lookup of the browser's own (its background services ask in the default context, through P1) can take a refusal armed on P2. The exit the lab declares for that context has no
IPv6: the core measures the exit of the context's proxy with the echoes of the lab, which answer the IPv4 question only, and sends ``v6: false`` with the context's proxy, and the engine asks IPv4
only for a lookup of a context whose exit has no IPv6. So the lookup of the page's name is an A request. That A request fails at the refused CONNECT. The resolver then sends the AAAA request,
to see whether the name exists, on a new tunnel that succeeds, and that AAAA request closes last, with its channel in order. An engine that decides the retry from the channel of the last request
sees a channel in order and does not retry, and an engine with no retry does not retry either: the lookup of the A request ends in error and the page fails, on both. The fixed engine decides from
the reason the A request failed and retries it once; the page loads. That holds for [http] and [https], where the refusal is a 502 to the CONNECT.
For [socks5] it does not hold. A run with MOZ_LOG on the engine of candidate 49174639260 (ours, without the retry of the lookup) shows that the lab refuses one CONNECT, and the request for the HTTPS
record of the name (type 65) takes it, with NS_ERROR_CONNECTION_REFUSED (804B000D). The A request goes on a second tunnel, which the proxy accepts. The lookup of the A never meets the refusal, so [socks5]
is green with or without the retry of the lookup. It is a guard that stays green. The red of that retry for SOCKS5 is the test of the burst below,
``test_a_burst_of_refused_doh_connects_on_a_slow_proxy_is_retried``.

Three controls come first: retail must load the page (else BROKEN CONTROL, no finding about ours), the lab must have refused (the record of P2 shows a refused CONNECT to the DoH port during the
visit, else the lab is the failure: a page that loads then proves nothing), and the page's context must have been alone (from the arming to the end of the visit P2 saw only CONNECTs to the DoH
server's port or to the site's port, and P1 saw no CONNECT to the site's port, else the lab is the failure: a refusal armed for the page was met by something else, or the page's traffic did not
leave by its own proxy).

The second case is the production shape: the session's first DoH exchange succeeds through P2 (a new name is fetched with nothing armed), the lab then closes the DoH connection, and the next two
CONNECTs to the DoH server, which a browser may open at the same moment for one new name, are refused on P2 (502, or SOCKS5 reply 1); every later one is accepted. Retail connected directly loads
the page after the same steps. The visit after the arming is the only lookup of the page's context after it, and P2 serves nobody else, so both refusals are met by the DoH requests of that
visit. The test waits until every DoH tunnel that was open at P2 at the instant of the drop has ended there (the browser saw the close; a tunnel opened after the drop is not waited for) before
the second fetch, and it checks that the lab made the shape: a first exchange through P2 and two refused CONNECTs. What the second case proves depends on the kind of proxy, and it claims no more:
- HTTP and HTTPS: the refusal is a 502 to the CONNECT. The A request fails at the first refusal, the AAAA check that follows meets the second, and the lookup ends in error unless the engine
  retries it. The page fails on an engine with no retry of the lookup and loads on an engine that retries it, also on one that decides by the channel of the last request (here the AAAA check
  failed too). It guards that a retry exists; how the fixed engine decides is the first case.
- SOCKS5: the refusal is a connection refused at the socket. Mozilla's connection setup retries a refused connection once with the other address family (DnsAndConnectSocket, MOZ_LOG nsHttp:5:
  "ToggleIpFamilyFlagsIfRetryEnabled", "retry DNS"), so both refusals are met by the connection of one DoH request (in the logged run on an engine without the retry, the HTTPS record of the
  name, which ends in NS_ERROR_CONNECTION_REFUSED), and the A request, queued behind it, gets a new connection ("Creating DnsAndConnectSocket" for the queued transaction) that is accepted. The
  lookup of the name never meets a refusal: [socks5] exercises that stock retry of the connection, never the retry of the lookup, loads with or without the fix, and has no row red on the old
  engine in the registry of regressions.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple

import pytest

from _stock_twin import BrokenControl

import _dualstack_proxies as dsp
import _proxy_lab as lab_of
from _proxy_lab import KINDS, Lab, LabProxy, ours_page_in_a_context_of_its_own, ours_tab_in_a_context_of_its_own, retail_page, retail_tab, visit
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: The deadline for the browser to close the DoH tunnels the lab closed, in seconds: the time a healthy run is allowed, never a measure.
CLOSE_DEADLINE_S = 30
#: The latencies of the proxy of a real session at its DoH CONNECTs, the medians of the field (a run of the 73 engine through a residential SOCKS5 proxy): a CONNECT it serves is answered 2.42 s after it
#: arrived, one it refuses (SOCKS5 reply 1) 2.66 s after. They are the stimulus of the test of the burst below, never a threshold of the verdict.
ACCEPT_S = 2.42
REFUSE_S = 2.66



@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("doh-retry"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    """The files of a profile that trusts the CA of the lab (``Lab.trust_model``, made once by the retail browser) and copied into the profile of every launch of ours."""
    return lab.trust_model()


def _phases(reading: Dict[str, Any]) -> str:
    timing = reading.get("timing")
    return "no Resource Timing entry for the fetch" if timing is None else "gap %.1f ms, dns %.1f ms, connect %.1f ms" % (timing["gap"], timing["dns"], timing["connect"])


def _mark(page_proxy: LabProxy, launch_proxy: LabProxy) -> Tuple[int, int]:
    """How many records P2 and P1 hold now: the edge of a window of the run."""
    return len(page_proxy.records), len(launch_proxy.records)


def _seen(records: List[Dict[str, Any]]) -> str:
    """What a list of records of a proxy says: (command, port, answer) of each."""
    return str([(r.get("command"), r.get("port"), r.get("outcome")) for r in records])


def _assert_the_page_context_was_alone(lab: Lab, page_proxy: LabProxy, launch_proxy: LabProxy, begin: Tuple[int, int], end: Tuple[int, int]) -> None:
    """From the arming (``begin``) to the end of the visit (``end``) P2, the proxy of the page's context, saw only CONNECTs to the DoH server's port or to the site's port (by construction every
    DoH CONNECT on P2 belongs to the page's context), and P1, the launch proxy, saw no CONNECT to the site's port (the page's traffic did not leave by the launch proxy). Else the lab is the
    failure, not the product."""
    ports = (lab.doh.port, lab.site_port)
    on_page = page_proxy.records[begin[0]:end[0]]
    stray = [r for r in on_page if not (r.get("command") == "CONNECT" and r.get("port") in ports)]
    assert not stray, ("the page's context was not alone behind its proxy: from the arming to the end of the visit its proxy (P2) recorded %d request(s) that are not a CONNECT to the DoH server (port %d) "
                       "or to the site (port %d): %s; everything it recorded in that window, as (command, port, answer): %s"
                       % (len(stray), lab.doh.port, lab.site_port, _seen(stray), _seen(on_page)))
    left = [r for r in launch_proxy.records[begin[1]:end[1]] if r.get("command") == "CONNECT" and r.get("port") == lab.site_port]
    assert not left, ("the page's traffic left by the launch proxy: from the arming to the end of the visit the launch proxy (P1) recorded %d CONNECT(s) to the site (port %d): %s; "
                      "what P2, the proxy of the page's context, recorded in that window: %s" % (len(left), lab.site_port, _seen(left), _seen(on_page)))


def _doh_attempts(lab: Lab, records: List[Dict[str, Any]]) -> str:
    """What reached the proxy for the DoH server's port among ``records``: (command, target, answer) of each attempt."""
    return str([(r.get("command"), r.get("target"), r.get("outcome")) for r in records if r.get("port") == lab.doh.port])


@pytest.fixture(scope="module")
def retail_loaded(lab):
    """Retail Firefox 159, directly connected, fetches a new name after its DoH connections were closed: what it read."""
    with retail_page(lab) as (evaluate, pause):
        return visit(lab, evaluate, pause, before=lab.doh.drop)


@pytest.mark.parametrize("kind", KINDS)
def test_a_refused_first_doh_connect_is_retried(kind, lab, retail_loaded, trust_model, engine_at_least, tmp_path):
    """The proxy of the page's context (P2, of ``kind``) refuses the first connection to the DoH server of a visit and accepts the next; the page loads, as on retail. The red on an engine that
    does not retry as the fixed one does is deterministic: only the page's context uses P2, so the refused CONNECT is a lookup of the page's context; the exit declared for that context has no
    IPv6, so the lookup is an A request; it fails at the refusal, the AAAA request that follows on a new tunnel succeeds and closes last, and an engine that decides the retry by the channel of
    the last request, or has no retry, does not retry: the page fails. That is [http] and [https]; [socks5] loads with or without the fix (the module's docstring)."""
    engine_at_least("firefox-74")
    if "error" in retail_loaded:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159, connected directly with DNS over HTTPS to the FakeDoh, did not load the page: %s (%s)"
                            % (retail_loaded["error"], _phases(retail_loaded)))
    with ours_page_in_a_context_of_its_own(lab, kind, trust_model, tmp_path) as (evaluate, pause, page_proxy, launch_proxy):
        since = len(page_proxy.records)
        begins: List[Tuple[int, int]] = []

        def arm_and_close() -> None:
            begins.append(_mark(page_proxy, launch_proxy))
            page_proxy.arm(lab.doh.port)
            lab.doh.drop()

        reading = visit(lab, evaluate, pause, before=arm_and_close, proxy=page_proxy)
        end = _mark(page_proxy, launch_proxy)
    attempts = _doh_attempts(lab, page_proxy.records[since:])
    print("doh retry [%s]: page %s; DoH attempts at the proxy of the page's context (command, target, answer): %s; phases: %s"
          % (kind, "FAILED: " + reading["error"] if "error" in reading else "loaded", attempts, _phases(reading)))
    refused = [r for r in page_proxy.records[since:] if r.get("port") == lab.doh.port and r.get("outcome") == lab_of.REFUSED]
    assert refused, ("the lab did not refuse: the proxy of the page's context recorded no refused CONNECT to the DoH server (port %d) during the visit, so a page that loads or fails says nothing "
                     "about a retry. DoH attempts: %s" % (lab.doh.port, attempts))
    _assert_the_page_context_was_alone(lab, page_proxy, launch_proxy, begins[0], end)
    assert "error" not in reading, ("the page did not load behind the %s proxy that refused the first DoH connection (retail connected directly loads it): the page said %r; the DoH attempts that reached "
                                    "the proxy of the page's context, with its answer to each: %s; phases of the fetch: %s"
                                    % (kind, reading["error"], attempts, _phases(reading)))


def _doh_record_timed(lab: Lab, records: List[Dict[str, Any]], origin: float) -> str:
    """What reached the proxy for the DoH server's port among ``records``: (command, answer, time in ms relative to ``origin``, a ``time.perf_counter()`` stamp) of each record."""
    return str([(r.get("command"), r.get("outcome"), "%+.0f ms" % ((r["at"] - origin) * 1000)) for r in records if r.get("port") == lab.doh.port and "at" in r])


@pytest.fixture(scope="module")
def retail_loaded_after_one_exchange(lab):
    """Retail Firefox 159, connected directly, fetches a new name (its first DoH exchange), its DoH connections are closed, then it fetches another new name: what it read of each."""
    with retail_page(lab) as (evaluate, pause):
        first = visit(lab, evaluate, pause)
        second = visit(lab, evaluate, pause, before=lab.doh.drop)
    return first, second


@pytest.mark.parametrize("kind", KINDS)
def test_two_refused_doh_connects_after_the_first_exchange_are_retried(kind, lab, retail_loaded_after_one_exchange, trust_model, engine_at_least, tmp_path):
    """The first DoH exchange of the session succeeds through the proxy of the page's context (P2, of ``kind``), the lab closes that connection (and the test waits for the tunnels open at P2 at that
    instant to end), and P2 refuses the next two connections to the DoH server; the page loads, as on retail. Only the page's context uses P2 and the visit is its only lookup after the arming,
    so both refused CONNECTs are DoH requests of the visit. [http] and [https] are red on an engine with no retry of the lookup and green on one that retries it (also by the channel of the last
    request: the AAAA check meets the second refusal). [socks5] exercises Mozilla's retry of a refused connection with the other address family, never the retry of the lookup: it loads with or
    without the fix (the module's docstring)."""
    engine_at_least("firefox-74")
    for which, reading in zip(("first", "second"), retail_loaded_after_one_exchange):
        if "error" in reading:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159, connected directly with DNS over HTTPS to the FakeDoh, did not load the %s new name of the visit "
                                "(the second after its DoH connections were closed): %s (%s)" % (which, reading["error"], _phases(reading)))
    with ours_page_in_a_context_of_its_own(lab, kind, trust_model, tmp_path) as (evaluate, pause, page_proxy, launch_proxy):
        launch = len(page_proxy.records)
        first = visit(lab, evaluate, pause, proxy=page_proxy)
        since = len(page_proxy.records)
        started: List[float] = []
        begins: List[Tuple[int, int]] = []

        def arm_close_and_wait() -> None:
            begins.append(_mark(page_proxy, launch_proxy))
            page_proxy.arm(lab.doh.port, times=2)
            closed_by_the_drop = page_proxy.open_ids(lab.doh.port)
            lab.doh.drop()
            if not wait_until(lambda: not (closed_by_the_drop & page_proxy.open_ids(lab.doh.port)), CLOSE_DEADLINE_S, pause):
                pytest.fail("the browser did not close the DoH tunnels the lab closed within %s s: %d of the %d tunnels open at the drop are still open at the proxy of the page's context"
                            % (CLOSE_DEADLINE_S, len(closed_by_the_drop & page_proxy.open_ids(lab.doh.port)), len(closed_by_the_drop)), pytrace=False)
            started.append(time.perf_counter())

        second = visit(lab, evaluate, pause, before=arm_close_and_wait, proxy=page_proxy)
        end = _mark(page_proxy, launch_proxy)
    timed = _doh_record_timed(lab, page_proxy.records[since:], started[0])
    first_attempts = _doh_attempts(lab, page_proxy.records[launch:since])
    print("doh retry, two refused after the first exchange [%s]: first page %s; second page %s; DoH attempts at the proxy of the page's context during the first fetch: %s; "
          "after the arming, time relative to the second fetch (command, answer, time): %s; phases of the second: %s"
          % (kind, "FAILED: " + first["error"] if "error" in first else "loaded", "FAILED: " + second["error"] if "error" in second else "loaded", first_attempts, timed, _phases(second)))
    assert "error" not in first, ("the first new name of the session did not load behind the %s proxy with nothing refused (retail connected directly loads it): the page said %r; "
                                  "DoH attempts at the proxy of the page's context during that fetch: %s" % (kind, first["error"], first_attempts))
    served = [r for r in page_proxy.records[:since] if r.get("port") == lab.doh.port and r.get("command") == "CONNECT" and r.get("outcome") == dsp.OK]
    assert served, ("the lab did not make the shape: no DoH connection through the proxy of the page's context succeeded before the lab closed them, so no first exchange happened. DoH attempts: %s"
                    % _doh_attempts(lab, page_proxy.records[:since]))
    refused = [r for r in page_proxy.records[since:] if r.get("port") == lab.doh.port and r.get("outcome") == lab_of.REFUSED]
    assert refused, ("the lab did not refuse: the proxy of the page's context recorded no refused CONNECT to the DoH server (port %d) after the arming, so a page that loads or fails says nothing "
                     "about a retry. DoH attempts: %s" % (lab.doh.port, timed))
    _assert_the_page_context_was_alone(lab, page_proxy, launch_proxy, begins[0], end)
    assert "error" not in second, ("the page did not load behind the %s proxy that refused the two connections to the DoH server after the first exchange (retail connected directly loads it): the page said %r; "
                                   "the DoH attempts after the arming, with the proxy's answer and the time relative to the fetch: %s; phases of the fetch: %s"
                                   % (kind, second["error"], timed, _phases(second)))
    assert len(refused) == 2, ("the lab refused %d of the two connections it was armed to refuse, so the page that loaded did not meet two refusals. DoH attempts: %s"
                               % (len(refused), timed))


def _top_level(goto: Any, url: str) -> Dict[str, Any]:
    """The top-level navigation to ``url`` (the page is https): ``{"url", "ms"}`` when it loaded, with ``"error"`` (the first line of what the browser said) when it ended on an error page."""
    began = time.perf_counter()
    try:
        failure = goto(url)
    except Exception as raised:  # noqa: BLE001 - a navigation that ends on an error page is an outcome of the visit, with its words
        failure = raised
    reading: Dict[str, Any] = {"url": url, "ms": round((time.perf_counter() - began) * 1000)}
    if failure:
        reading["error"] = (str(failure).strip().splitlines() or [type(failure).__name__])[0][:200]
    return reading


@pytest.fixture(scope="module")
def retail_loaded_top_level(lab):
    """Retail Firefox 159, directly connected, loads the https page of a new name as a top-level navigation: what it read."""
    with retail_tab(lab) as (_evaluate, _pause, goto):
        return _top_level(goto, lab.new_url())


@pytest.mark.parametrize("kind", ("socks5",))
def test_a_burst_of_refused_doh_connects_on_a_slow_proxy_is_retried(kind, lab, retail_loaded_top_level, trust_model, engine_at_least, tmp_path, record_property):
    """The https page of a new name, opened in a context behind a slow SOCKS5 proxy that refuses every DoH CONNECT that arrives before its first DoH answer; the page loads, as on retail. The red on an engine
    that does not retry the lookup is the page's own failure (``dnsNotFound``); the four conditions at once, as the field has them, are what makes it red.

    The refusals are armed twice. At the birth of the page's context (P2 armed before the context is made): the engine opens the DoH connection of a context that has a proxy (the warm one) when the context is
    made, so the first DoH CONNECT P2 receives is that one; it is refused, and no DoH connection is open when the visit begins (a control holds it: a DoH CONNECT that P2 served before the visit began is a LAB FAILURE). From the birth to the visit the test reads of P2 only the CONNECTs to the DoH
    server's port, which belong to the page's context because P2 is its alone; the check that the page's context was alone stays on the window of the visit. And again when the visit begins, with an arming of
    its own (``answer_after`` called again, a new field): the burst of the visit is whole whatever time passed since the birth, so there is no race with the ``REFUSE_S`` of the warm's refusal. A CONNECT is bound
    to the arming current at its arrival and its answer closes that arming's burst only (``_proxy_lab._Field``), so a late answer to a CONNECT of the birth never closes the burst of the visit. A control still
    says the visit met the burst: a refused DoH CONNECT must have arrived after the visit began (a visit that opened no DoH CONNECT would pass on an engine with no retry). The junit carries two numbers of every
    run, green or red: the ms from the birth of the context to the visit and the count of refused DoH CONNECTs after the visit began.

    The four conditions: (1) the page is https, a top-level navigation; (2) the DoH is TLS with ALPN h2 (the FakeDoh of the lab offers h2, and the test checks that the browser used it); (3) the proxy of the
    page's context (P2) answers a DoH CONNECT ``ACCEPT_S`` after it arrived when it serves it and ``REFUSE_S`` after when it refuses it (SOCKS5 reply 1: ``LabProxy.answer_after``); (4) the burst: P2 refuses
    every DoH CONNECT of an arming that arrives before it has sent its first DoH answer of that arming, an event of the proxy and not a time window (the first round of the lookup, the HTTPS record, the AAAA and the A and the
    backup tunnels Necko opens, all arrive within a fraction of the 2.66 s the first answer takes), and serves the later ones. Why it fails on an engine without the retry (MOZ_LOG of a run on the engine of candidate 49174639260): the lookup of the channel (``flags 1812``: speculative, TRR only) asks the HTTPS record
    and the A on tunnels that the burst refuses; the lookup the connection makes for the same name is appended to that record in flight ("is being resolved. Appending callback"); the A fails with
    NS_ERROR_CONNECTION_REFUSED (804B000D), the AAAA check that follows goes on a tunnel that arrived after the first answer, which P2 serves, and says the name has no AAAA: the record is negative ("has NO
    address") and the page gets NS_ERROR_UNKNOWN_HOST, with no new lookup of the A. The engine that retries asks the A again at that point, on a tunnel P2 serves, and the page loads. The existing test above has
    one refusal, which the HTTPS-record request takes and the A never meets, so for [socks5] it is green with or without the retry.

    The controls of the first test hold here too: retail loads the page (BROKEN CONTROL if not), the lab refused (a refused CONNECT to the DoH port at P2 from the birth of the context), and the page's context was alone
    behind P2 during the visit. Then, the visit met the burst (a refused DoH CONNECT arrived after the visit began), on the lab's own record: each burst happened (no DoH CONNECT was served before the visit began, every one of the arming of the visit that arrived before its first answer was refused, and the visit's arming had a first answer), the page loaded, and the lookup
    went on a new tunnel (a DoH CONNECT arrived after the first answer of the visit's arming, was served, and the FakeDoh received the A question of the page's name)."""
    engine_at_least("firefox-74")
    if "error" in retail_loaded_top_level:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159, connected directly with DNS over HTTPS to the FakeDoh, did not load the https page of a new name: %s (after %d ms)"
                            % (retail_loaded_top_level["error"], retail_loaded_top_level["ms"]))
    armed: Dict[str, Any] = {}

    def arm_at_the_birth(page_proxy: LabProxy) -> None:
        """P2 is armed with the proxy started and the context not yet made: ``since`` and the field of the birth are taken at the same instant."""
        armed["since"] = len(page_proxy.records)
        armed["birth"] = page_proxy.answer_after(lab.doh.port, ACCEPT_S, REFUSE_S, refuse_until_first_answer=True)

    with ours_tab_in_a_context_of_its_own(lab, kind, trust_model, tmp_path, before_context=arm_at_the_birth) as (_evaluate, _pause, page_proxy, launch_proxy, goto):
        since, birth = armed["since"], armed["birth"]
        begin = _mark(page_proxy, launch_proxy)
        connections = len(lab.doh.connections)
        url = lab.new_url()
        host = lab_of.host_of(url)
        field = page_proxy.answer_after(lab.doh.port, ACCEPT_S, REFUSE_S, refuse_until_first_answer=True)   # the arming of the visit: its burst is whole
        visit_began = field.armed_at
        reading = _top_level(goto, url)
        end = _mark(page_proxy, launch_proxy)
    doh = [r for r in page_proxy.records[since:] if r.get("port") == lab.doh.port]
    first = field.first_answer_at
    timeline = str([(r.get("command"), r.get("outcome"), "arrival %s" % ("-" if "arrival" not in r else "%+.0f ms" % ((r["arrival"] - doh[0]["arrival"]) * 1000)),
                     "answer %s" % ("-" if "answered" not in r else "%+.0f ms" % ((r["answered"] - doh[0]["arrival"]) * 1000))) for r in doh if "arrival" in r])
    alpn = [protocol for _via, protocol in lab.doh.connections[connections:]]
    print("doh burst [%s]: page %s in %d ms; DoH CONNECTs at the proxy of the page's context (command, answer, arrival and answer in ms from the first arrival): %s; DoH connections served, by ALPN: %s; "
          "A questions of %s at the FakeDoh: %d" % (kind, "FAILED: " + reading["error"] if "error" in reading else "loaded", reading["ms"], timeline, alpn, host, len(lab.doh.queries_for(host, 1))))
    refused = [r for r in doh if r.get("outcome") == lab_of.REFUSED]
    met = [r for r in refused if r["arrival"] >= visit_began]
    record_property("ms_from_the_birth_of_the_context_to_the_visit", round((visit_began - birth.armed_at) * 1000))
    record_property("refused_doh_connects_after_the_visit_began", len(met))
    assert refused, ("the lab did not refuse: the proxy of the page's context recorded no refused CONNECT to the DoH server (port %d) from the birth of the context, so a page that loads or fails says nothing "
                     "about a retry. DoH CONNECTs: %s" % (lab.doh.port, timeline))
    _assert_the_page_context_was_alone(lab, page_proxy, launch_proxy, begin, end)
    assert alpn and set(alpn) == {"h2"}, "the DoH was not over h2 (ALPN of the connections the FakeDoh served during the visit: %s), so the lab is not the case under test" % alpn
    served_before_the_visit = [r for r in doh if r["arrival"] < visit_began and r.get("outcome") != lab_of.REFUSED]
    assert not served_before_the_visit, ("LAB FAILURE: a DoH tunnel was open, or opening, when the visit began (P2 served a DoH CONNECT of the arming of the birth, one that arrived after that arming's first "
                                         "answer, such as a retry of the warm), so the lookup of the visit could travel in it without meeting the burst; the DoH CONNECTs at the proxy of the page's context: %s"
                                         % timeline)
    assert first is not None, "the proxy never sent a first DoH answer of the visit's arming, so the burst of the visit never closed: %s" % timeline
    unrefused_in_the_burst = [r for r in doh if visit_began <= r["arrival"] < first and r.get("outcome") != lab_of.REFUSED]
    assert not unrefused_in_the_burst, ("the lab served a DoH CONNECT that arrived before the first DoH answer: %s" % [(r.get("outcome"), "%+.0f ms" % ((r["arrival"] - doh[0]["arrival"]) * 1000)) for r in unrefused_in_the_burst])
    assert met, ("LAB FAILURE: the visit did not meet the burst (no refused DoH CONNECT arrived after the visit began, with P2 armed again when it began: the visit opened no DoH CONNECT, so a page that loads says nothing about a retry): "
                 "the visit began %+.0f ms after the first DoH CONNECT, the first DoH answer of its arming %+.0f ms after it; the DoH CONNECTs at the proxy of the page's context: %s"
                 % ((visit_began - doh[0]["arrival"]) * 1000, (first - doh[0]["arrival"]) * 1000, timeline))
    assert "error" not in reading, ("the https page did not load behind the %s proxy that refused every DoH CONNECT that arrived before its first DoH answer (retail connected directly loads it): the page said %r "
                                    "after %d ms (the first DoH answer %+.0f ms after the first CONNECT); the DoH CONNECTs at the proxy of the page's context: %s"
                                    % (kind, reading["error"], reading["ms"], (first - doh[0]["arrival"]) * 1000, timeline))
    carried = [r for r in doh if r["arrival"] > first and r.get("outcome") == dsp.OK]
    assert carried and lab.doh.queries_for(host, 1), ("the lookup did not go on a new tunnel: DoH CONNECTs that arrived after the first DoH answer and were served: %d; A questions of %s at the FakeDoh: %d; "
                                                      "the DoH CONNECTs at the proxy of the page's context: %s" % (len(carried), host, len(lab.doh.queries_for(host, 1)), timeline))


@pytest.mark.parametrize("kind", ("socks5",))
def test_a_doh_that_answers_late_at_the_birth_of_a_context_is_asked_again_at_a_navigation(kind, lab, retail_loaded_top_level, trust_model, engine_at_least, tmp_path):
    """A SOCKS5 proxy that holds the DoH of a context longer than the engine waits at the birth of its road, and answers at once later: the first page opens by the name, and a later navigation of the
    context finds the lookup back, as a browser whose DoH is back does.

    The stimulus: at the birth of the context P2 answers every CONNECT to the DoH server ``ACCEPT_S`` after it arrived, longer than the wait of the confirmation (1500 ms), so the road of the context
    starts without the DoH and the page is opened by the name. After the first page P2 answers at once. Nothing asks the DoH again on a clock: the start of a navigation of the context does, one attempt
    at a time and not more often than the step of the backoff of TRR, so the test navigates to a new name until one navigation goes by the address. Red on an engine that keeps the mark for the life of
    the context: no navigation ever asks the DoH the A of its name, and the proxy is sent the name for ever.

    The controls: retail loads the page (BROKEN CONTROL if not), the first page went to the proxy by name (else the proxy was not slow enough for the case under test), and the page's context was
    alone behind P2."""
    engine_at_least("firefox-78")
    if "error" in retail_loaded_top_level:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159, connected directly with DNS over HTTPS to the FakeDoh, did not load the https page of a new name: %s (after %d ms)"
                            % (retail_loaded_top_level["error"], retail_loaded_top_level["ms"]))

    def hold_the_doh_at_the_birth(page_proxy: LabProxy) -> None:
        page_proxy.answer_after(lab.doh.port, ACCEPT_S, ACCEPT_S)

    def to_the_site(records: List[Dict[str, Any]]) -> List[str]:
        """The kind of the target (name or address) of each CONNECT to the site among ``records``."""
        return [r.get("target_kind") for r in records if r.get("command") == "CONNECT" and r.get("port") == lab.site_port]

    visits: List[Dict[str, Any]] = []
    delays = dict(lab.doh.delay_types)
    with ours_tab_in_a_context_of_its_own(lab, kind, trust_model, tmp_path, before_context=hold_the_doh_at_the_birth) as (evaluate, pause, page_proxy, launch_proxy, goto):
        begin = _mark(page_proxy, launch_proxy)

        def navigate() -> None:
            mark = len(page_proxy.records)
            url = lab.new_url()
            reading = _top_level(goto, url)
            reading["host"] = lab_of.host_of(url)
            reading["connects"] = to_the_site(page_proxy.records[mark:])
            visits.append(reading)

        navigate()
        first = visits[0]
        assert "error" not in first, "the first page did not open behind the proxy that holds the DoH: %s" % first
        assert first["connects"] and set(first["connects"]) == {"name"}, (
            "the first page did not go to the proxy by name (a lab failure unless the engine now waits longer than %.2f s at the birth): %s" % (ACCEPT_S, first))
        asked_before = len([r for r in page_proxy.records if r.get("port") == lab.doh.port])
        page_proxy.answer_after(lab.doh.port, 0.0, 0.0)
        try:
            lab.doh.delay_types = {**delays, 1: 0.05}   # the A answer is held, so the DNS phase of the navigation that asks it is measurable

            def back_by_the_address() -> bool:
                last = visits[-1]
                return "error" not in last and set(last["connects"]) == {"lit4"} and bool(lab.doh.queries_for(last["host"], 1))

            def step() -> None:
                pause()
                navigate()

            found = wait_until(back_by_the_address, CLOSE_DEADLINE_S, step)
            dns_ms = evaluate("(() => { const n = performance.getEntriesByType('navigation')[0]; return n.domainLookupEnd - n.domainLookupStart; })()")
        finally:
            lab.doh.delay_types = delays
        end = _mark(page_proxy, launch_proxy)
    doh = [r for r in page_proxy.records if r.get("port") == lab.doh.port]
    summary = str([(v["host"], v.get("error", "loaded"), v["connects"]) for v in visits])
    assert len(doh) > asked_before, "the proxy of the page's context never saw the DoH again after the first page: %d CONNECTs to the DoH server; the navigations (name, outcome, CONNECT kinds): %s" % (len(doh), summary)
    assert found, "no navigation of the context went by the address within %d s of navigations: the lookup never came back; the navigations (name, outcome, CONNECT kinds): %s" % (CLOSE_DEADLINE_S, summary)
    assert dns_ms > 0, "the navigation that went by the address has no DNS phase (%r ms): %s" % (dns_ms, summary)
    _assert_the_page_context_was_alone(lab, page_proxy, launch_proxy, begin, end)
