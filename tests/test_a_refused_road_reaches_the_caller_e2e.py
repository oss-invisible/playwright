"""A road the engine refuses reaches the caller of ``new_context``, and the next check sends it again.

Behind a proxy whose exit changes, the check of ``new_context`` sends the engine the road of the new exit. Until the
wrapper read the reply, a refusal of the server or of the engine reached nobody and the session believed the road was
sent. ``tests/test_the_road_follows_the_exit.py`` proves it with a scripted channel; here the engine itself refuses the
command (a key its protocol does not declare) on a real launch behind the coherent SOCKS5 gateway of the lab.
"""
from __future__ import annotations

import pytest
from playwright.sync_api import Error as PlaywrightError

from _fission_frames import Sites, launch
from _ipv6_documentation import V6_EXIT, V6_OTHER_EXIT
from _socks_servers import EXIT, SECOND_EXIT, coherent
from _udp_line import measure_servers
from test_the_road_follows_the_exit_against_retail_e2e import change_the_exit
from test_the_zone_follows_the_exit_against_retail_e2e import make_the_check_due

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]


def test_a_road_the_engine_refuses_reaches_the_caller_and_is_sent_again(firefox_binary, monkeypatch):
    from invisible_core.juggler.connection import Connection

    real = Connection.send
    sent = []
    refuse = []

    def send(self, method, params=None, *args, **kwargs):
        if method == "Browser.setBrowserProxy":
            sent.append(method)
            if refuse:
                params = {**params, "aKeyTheProtocolDoesNotDeclare": True}
        return real(self, method, params, *args, **kwargs)

    monkeypatch.setattr(Connection, "send", send)
    with Sites() as sites, coherent(exit_ip=EXIT, exit_ip6=V6_EXIT) as gateway:
        session = launch(firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway), timezone="auto")
        with session as browser:
            sent.clear()
            change_the_exit(gateway, SECOND_EXIT, V6_OTHER_EXIT)
            refuse.append(True)
            make_the_check_due(session)
            with pytest.raises(PlaywrightError, match="setBrowserProxy|setSessionRoad"):
                browser.new_context()
            assert sent, "the road was not sent to the engine at all"

            refuse.clear()
            sent.clear()
            make_the_check_due(session)
            browser.new_context().new_page()
            assert sent, "the road was not sent again after its refusal"
