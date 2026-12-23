"""A proxy that takes a destination both by name and by address, and a DoH provider that does not answer: the page opens, and the proxy is given the name, as retail Firefox does behind the same proxy.

The road of such a proxy sends the engine the address it resolved by DoH. When the DoH of the road does not answer (nothing comes back, or the connection to the provider is refused), there is no address to send, and
the destination is named to the proxy, which resolves it. Retail Firefox of the shelf behind the same proxy and the same provider names it from the start and loads the page: it is the control of every case here
(``BrokenControl`` when it does not).

Two launches, the two ways a session takes the road of its proxy: a browser with a context of its own that has no proxy (the road of the launch), and a persistent context with the proxy (the default context).
The persistent launch with a silent provider also counts the questions of the confirmation of the DoH of the road before the first navigation: the road is confirmed once when it is born.
A navigation on a road whose DoH did not answer asks it once more, so what is asked after it is not part of this count.
"""
from __future__ import annotations

import contextlib
import os
import socket
import time
from typing import Any, Callable, Iterator, Optional
from unittest import mock

import pytest

import _doh_servers
import _dualstack_cells as cells
import _dualstack_proxies as dsp
from _proxy_lab import TOP_LEVEL_SUFFIX, ZONE, Lab, LabProxy, _retail_driver, _start_proxy, host_of
from _session_end import EndingPlaywright
from _stock_twin import BrokenControl

pytestmark = pytest.mark.e2e

#: A name of the lab that nothing but the confirmation of the DoH of a road asks.
CONFIRMATION_NS = "confirmation." + ZONE
QTYPE_NS = 2
#: The deadline of one navigation. Both outcomes end far before it: the page loads, or the lookup of the name fails.
GOTO_TIMEOUT_MS = 45000
#: The ways a provider does not answer: it takes the connection and every question and says nothing, or the connection to it is refused.
SILENT, REFUSED = "silent", "refused"
DOH_FAILURES = (SILENT, REFUSED)
KINDS = ("http", "socks5")
RULE = ("rule: where retail Firefox loads a page behind a proxy, ours loads it too; a proxy that takes names is given the name when the DoH of its road does not answer (netwerk/base/StealthRoute.cpp StealthRouteFor in the engine)")


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("doh-that-does-not-answer"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    return lab.trust_model()


@contextlib.contextmanager
def _provider_that_does_not_answer(lab: Lab, failure: str) -> Iterator[Callable[[LabProxy], None]]:
    """The DoH provider of the test, not answering in the way of ``failure``: yields the routing to give the proxy, which ends a CONNECT to the provider at the FakeDoh of the lab with every name held (``silent``),
    or at a port of the loopback where nothing listens (``refused``)."""
    held = set(lab.doh.held_names)
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))   # bound and never listening: the connection is refused, and nobody else can take the port meanwhile
        port = lab.doh.port if failure == SILENT else closed.getsockname()[1]
        if failure == SILENT:
            lab.doh.held_names = held | {ZONE, TOP_LEVEL_SUFFIX}
        try:
            yield lambda proxy: proxy.serve_hosts([_doh_servers.DOH_HOST, _doh_servers.DOH_BOOTSTRAP], ("127.0.0.1", port), _doh_servers.DOH_PORT)
        finally:
            lab.doh.held_names = held


def _open(page: Any, url: str) -> Optional[str]:
    """None when ``page`` loaded ``url``; else what happened and after how long."""
    start = time.monotonic()
    try:
        page.goto(url, wait_until="load", timeout=GOTO_TIMEOUT_MS)
    except Exception as error:  # noqa: BLE001 - whatever ends the navigation is the finding of the test
        return "after %.1f s: %s" % (time.monotonic() - start, str(error).splitlines()[0])
    return None


def _names_given_to(proxy: LabProxy, host: str) -> list:
    return [record for record in list(proxy.records)
            if record.get("command") == "CONNECT" and record.get("target") == host and record.get("target_kind") == dsp.KIND_NAME and record.get("outcome") == dsp.OK]


def _retail_control(lab: Lab, kind: str, failure: str) -> None:
    """Retail Firefox 159 of the shelf behind the same proxy, with the same provider not answering: it loads the page and names it to the proxy. ``BrokenControl`` otherwise, and no finding about ours."""
    url = lab.new_url(lab.h2_site.port)
    with _provider_that_does_not_answer(lab, failure) as routes:
        proxy = _start_proxy(lab, kind, "stock-" + kind)
        try:
            routes(proxy)
            with _retail_driver(lab, native=True, prefs=cells.retail_road_prefs({"kind": kind, "host": "127.0.0.1", "port": proxy.port})) as (driver, _pause):
                driver.goto(url)
                body = driver.eval("document.body !== null")
            if not body or not _names_given_to(proxy, host_of(url)):
                raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 behind the %s proxy with a %s DoH provider loaded a body: %r, and the proxy was given the name %r time(s)"
                                    % (kind, failure, body, len(_names_given_to(proxy, host_of(url)))))
        finally:
            proxy.stop()


@contextlib.contextmanager
def _ours(lab: Lab, kind: str, failure: str, persistent: bool, trust_model: Any, directory: Any) -> Iterator[Any]:
    """Ours launched behind the lab proxy of ``kind`` with the provider not answering: ``(page, proxy)``. The exit of the launch is measured through the proxy, as in every launch of the product."""
    with _provider_that_does_not_answer(lab, failure) as routes:
        proxy = _start_proxy(lab, kind, "ours-" + kind)
        try:
            routes(proxy)
            prefs = lab.provider_prefs(dict(_doh_servers.DOH_PROVIDER_PREFS, **{"network.trr.confirmationNS": CONFIRMATION_NS}))
            options = dict(proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port)}, headless=True, timezone="America/New_York", locale="en-US", extra_prefs=prefs,
                           binary_path=os.environ.get("INVPW_BINARY_PATH") or None)
            if persistent:
                options["profile_dir"] = cells.copy_trust_model(trust_model, directory / "profile")
            with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(lab.echo_trust())}):
                with EndingPlaywright(42, **options) as launched:
                    # A persistent launch gives its default context; an ordinary one a browser, whose new context has no proxy of its own.
                    yield (launched.new_page() if persistent else launched.new_page(ignore_https_errors=True)), proxy
        finally:
            proxy.stop()


@pytest.mark.parametrize("persistent", (False, True), ids=("browser", "persistent-context"))
@pytest.mark.parametrize("failure", DOH_FAILURES)
@pytest.mark.parametrize("kind", KINDS)
def test_a_page_opens_behind_a_proxy_when_the_doh_does_not_answer(kind, failure, persistent, lab, trust_model, tmp_path):
    """Behind the ``kind`` proxy of the lab, which takes names and addresses, with a DoH provider that is ``failure``: the page of a new name opens and the proxy was given that name, as with retail Firefox."""
    _retail_control(lab, kind, failure)
    url = lab.new_url(lab.h2_site.port)
    asked = len(lab.doh.queries)
    with _ours(lab, kind, failure, persistent, trust_model, tmp_path) as (page, proxy):
        at_birth = [q for q in lab.doh.queries[asked:] if q.name.lower().rstrip(".") == CONFIRMATION_NS and q.qtype == QTYPE_NS]
        problem = _open(page, url)
        given = _names_given_to(proxy, host_of(url))
    launch = "a persistent context" if persistent else "a browser"
    assert problem is None, ("the page did not open. Where: %s behind the %s proxy with a %s DoH provider. What: %s. How to fix: the road whose DoH did not answer must send the name. %s" % (launch, kind, failure, problem, RULE))
    assert given, ("the page opened and the proxy was not given the name %s. Where: %s behind the %s proxy with a %s DoH provider; the proxy recorded %r. How to fix: the road whose DoH did not answer sends the name. %s"
                   % (host_of(url), launch, kind, failure, [(r.get("command"), r.get("target_kind"), r.get("target"), r.get("outcome")) for r in proxy.records][-12:], RULE))
    if persistent and failure == SILENT:
        assert len(at_birth) == 1, ("the DoH of the road of a persistent context was asked to confirm itself %d time(s) before its first navigation, not once. Where: the questions of the FakeDoh for %s NS. What: the default context "
                                         "behind the proxy of the launch is on the road of the launch, which is confirmed once. How to fix: juggler/TargetRegistry.js in the engine" % (len(at_birth), CONFIRMATION_NS))
