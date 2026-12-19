"""The core measures the exit of a context's proxy by asking the PROXY, by ADDRESS, and nothing else leaves.

When a context is given a SOCKS5 proxy, the core measures what it needs before it sends ``Browser.setContextProxy``
(``invisible_core._udp_exit.context_exit``, which is ``measure_exit`` on the road of that proxy): the exit through that proxy, with the services of the core
(``_geo._LITERAL_ECHOES`` by address, one list per address family, and ``_geo._NAME_ECHOES`` by name, each with its twin on port 80), and the UDP exit
beside it. The destination is an address (ATYP 1 or 4) or a name (ATYP 3, which the proxy resolves), so the host's own resolver is never asked, through
the gateway of THAT context and no other. The DoH e2e declare this measurement away (their subject is the roads of the BROWSER, and the asserts on
the CONNECTs of a gateway would otherwise see the core's addresses), so this test keeps what the declaration hides: the measurement goes through the
gateway of the context, by address, only to the services of the core, each family's echoes once, and a gateway that refuses them never
makes the measurement say ``coherent``.
"""
import pytest
from urllib.parse import urlsplit

from invisible_core import _geo, _udp_exit

pytestmark = pytest.mark.unit


def _asked(question):
    """``(host, 443)`` of each echo of ``question`` (``v4``, ``v6``) the core asks by literal, in the core's order (https, so port 443)."""
    return [(urlsplit(url).hostname, 443) for url in _geo._LITERAL_ECHOES[question]]


def _services():
    """``(host, port)`` of every destination the core asks a proxy for the exit (``_geo._probe_the_road``): each echo by address (``_LITERAL_ECHOES``) and each
    echo by name (``_NAME_ECHOES``, a destination of type 3 that the proxy resolves), on port 443 and its twin on port 80, read from the core."""
    urls = [url for table in (_geo._LITERAL_ECHOES, _geo._NAME_ECHOES) for group in table.values() for url in group]
    return {(urlsplit(url).hostname, port) for url in urls for port in (443, 80)}


ECHO4, ECHO6 = _asked("v4"), _asked("v6")
SERVICES = _services()


def test_the_exit_of_a_context_is_asked_to_its_own_gateway_by_address(gateway):
    mine = gateway("gw-mine")
    other = gateway("gw-other")
    command = _udp_exit.context_proxy_command(mine.proxy, _udp_exit.context_exit(mine.proxy))
    assert command is not None
    # The probes of a road are made side by side, a thread for each (``_geo._probe_the_road``): the order the connections arrive in is the scheduler's, and
    # the core's order is the one its answers are preferred in (``judge_probes``), so each echo is asked once, whichever came first.
    assert sorted(c for c in mine.connects if c in ECHO4) == sorted(ECHO4), "the IPv4 echoes go through the gateway of the context, by address, each once"
    assert sorted(c for c in mine.connects if c in ECHO6) == sorted(ECHO6), "and the IPv6 echoes, each once"
    assert set(mine.connects) <= SERVICES, "only the services of the core are asked through it: %s" % (mine.connects,)
    assert other.connects == [], "the gateway of another context never sees it: %s" % (other.connects,)


def test_a_gateway_that_refuses_the_services_never_gives_a_coherent_udp(gateway):
    gw = gateway("gw-refusing")
    command = _udp_exit.context_proxy_command(gw.proxy, _udp_exit.context_exit(gw.proxy))
    assert command["type"] == "socks"
    assert sorted(c for c in gw.refused if c in ECHO4) == sorted(ECHO4), "the gateway refused the services: %s" % (gw.refused,)
    assert command["road"]["exit"]["udp"] != "whole", "a measurement that could not run is never whole (coherent): %s" % (command,)
