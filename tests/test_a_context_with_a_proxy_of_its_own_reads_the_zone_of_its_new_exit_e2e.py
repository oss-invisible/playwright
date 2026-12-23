"""E2E: a context with a proxy of its own reads, from a page, the zone of the exit that proxy has NOW.

The rule is decision wrapper-08: at most every 120 s per endpoint a new page of a context behind that proxy measures the exit again, and the zone follows it. The unit test
``test_a_context_with_its_own_proxy_follows_its_exit_mid_session.py`` proves the commands sent to a stand-in engine; no test read the zone a page reads after the change.

The double is the SOCKS5 gateway of ``_socks_servers``: the session goes through one, the context through another, both with the exit ``EXIT`` (192.0.2.7, America/New_York in the
geoip of the lab). The exit of the context's gateway alone moves to ``SECOND_EXIT`` (192.0.2.8, Europe/London), so a page of the session's own context must stay in New York: a
zone that moved there would be the session following the wrong exit.

The 120 s are the cost limit of the product, proven where the product is tested alone: here the clock of the check is put past them.
"""
from __future__ import annotations

import time

import pytest

from _fission_frames import launch
from _socks_servers import EXIT, SECOND_EXIT, coherent, declare_exit
from _udp_line import measure_servers
from _waits import wait_until
from invisible_playwright._juggler.server import BrowserDispatcher
from test_the_zone_follows_the_exit_against_retail_e2e import LONDON, NEW_YORK

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

ZONE = "Intl.DateTimeFormat().resolvedOptions().timeZone"


def test_a_page_of_a_context_with_its_own_proxy_reads_the_zone_of_its_new_exit(firefox_binary, _the_lab_declares_the_exit, monkeypatch):
    with coherent(exit_ip=EXIT) as of_the_session, coherent(exit_ip=EXIT) as of_the_context:
        session = launch(firefox_binary, proxy=of_the_session.proxy, udp_stun_servers=measure_servers(of_the_session), timezone="auto")
        with session as browser:
            context = browser.new_context(proxy=of_the_context.proxy)
            first = context.new_page()
            assert first.evaluate(ZONE) == NEW_YORK["zone"]
            declare_exit(of_the_context.server, SECOND_EXIT)
            late = time.monotonic() + 3600.0
            monkeypatch.setattr(BrowserDispatcher, "exit_clock", staticmethod(lambda: late))
            second = context.new_page()
            assert wait_until(lambda: second.evaluate(ZONE) == LONDON["zone"], 60, lambda: second.evaluate("1")), "the new page of the context never read the zone of the new exit: %s" % second.evaluate(ZONE)
            assert first.evaluate(ZONE) == LONDON["zone"]
            of_the_session_page = browser.new_context().new_page()
            assert of_the_session_page.evaluate(ZONE) == NEW_YORK["zone"]
