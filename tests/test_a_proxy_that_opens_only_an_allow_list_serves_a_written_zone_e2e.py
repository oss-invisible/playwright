"""A proxy that opens tunnels only to an allow list, with a time zone written by the caller: the launch succeeds and the page of the list loads, as in retail Firefox behind the same proxy.

The proxy refuses the CONNECT to every destination that is not the DoH provider of the session or the port of the page, the echoes of the exit measurement included. Retail Firefox 159 is run behind it first, in the
same test, and then ours. The refusal is a decision of the proxy taken when the request arrives, never a wait.
"""
from __future__ import annotations

import contextlib
import os
from typing import Iterator
from unittest import mock

import pytest

import _doh_servers
import _dualstack_cells as cells
import _dualstack_proxies as dsp
from _proxy_lab import Lab, LabProxy, _retail_driver, _start_proxy, host_of
from _session_end import EndingPlaywright
from _stock_twin import BrokenControl

pytestmark = pytest.mark.e2e

# RED PROOF, never merged: the refusal of core before 9dd97822, put back.
from invisible_core import _geo  # noqa: E402
_geo.refusal_of = lambda exit, *a, **k: exit.seen_error if getattr(exit.seen_error, "kind", None) == "proxy_rejected" else None

GOTO_TIMEOUT_MS = 45000
LOADED, FAILED = "loaded", "error"
#: "Not allowed by the rule set": 403 for HTTP, reply 2 for SOCKS5.
REFUSAL = {"http": 403, "socks5": 2}


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("proxy-allow-list"))
    yield made
    made.close()


@contextlib.contextmanager
def _allow_list(lab: Lab, kind: str, port: int, name: str) -> Iterator[LabProxy]:
    proxy = _start_proxy(lab, kind, name)
    try:
        doh = (_doh_servers.DOH_HOST, _doh_servers.DOH_BOOTSTRAP)
        proxy.serve_hosts(doh, ("127.0.0.1", lab.doh.port), _doh_servers.DOH_PORT)
        refuse = dsp.reply_after(REFUSAL[kind])
        proxy.decide_connect = lambda host, to_port, family, order: dsp.SERVE_NOW if to_port == port or host in doh else refuse
        yield proxy
    finally:
        proxy.stop()


def _asked(proxy: LabProxy, port: int) -> int:
    return sum(1 for record in list(proxy.records) if record.get("command") == "CONNECT" and record.get("port") == port)


def _retail(lab: Lab, kind: str, url: str, port: int) -> tuple:
    with _allow_list(lab, kind, port, "stock-" + kind) as proxy:
        with _retail_driver(lab, native=True, prefs=cells.retail_road_prefs({"kind": kind, "host": "127.0.0.1", "port": proxy.port})) as (driver, _pause):
            try:
                driver.goto(url)
                outcome = LOADED
            except Exception:  # noqa: BLE001 - the error page of retail is the outcome
                outcome = FAILED
        return outcome, _asked(proxy, port) > 0


def _ours(lab: Lab, kind: str, url: str, port: int) -> tuple:
    with _allow_list(lab, kind, port, "ours-" + kind) as proxy:
        options = dict(proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port)}, headless=True, timezone="America/New_York", locale="en-US",
                       extra_prefs=lab.provider_prefs(dict(_doh_servers.DOH_PROVIDER_PREFS)), binary_path=os.environ.get("INVPW_BINARY_PATH") or None)
        with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(lab.echo_trust())}):
            with EndingPlaywright(42, **options) as launched:
                page = launched.new_page(ignore_https_errors=True)
                try:
                    page.goto(url, wait_until="load", timeout=GOTO_TIMEOUT_MS)
                    outcome = LOADED
                except Exception:  # noqa: BLE001 - the error of the navigation is the outcome
                    outcome = FAILED
        return outcome, _asked(proxy, port) > 0


@pytest.mark.parametrize("kind", ("http", "socks5"))
def test_an_allow_list_proxy_serves_a_page_with_a_written_zone_as_on_retail(kind, lab):
    port = lab.h2_site.port
    url = lab.new_url(port)
    stock = _retail(lab, kind, url, port)
    if stock != (LOADED, True):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 behind the %s allow-list proxy ended %r for %s" % (kind, stock, host_of(url)))
    ours = _ours(lab, kind, url, port)
    assert ours == stock, ("behind the %s proxy that opens only the allow list, (outcome, tunnel of the page asked) of ours %r, of retail %r. How to fix: a zone written by the caller must not depend on the echoes of the exit."
                           % (kind, ours, stock))
