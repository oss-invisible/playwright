"""The road the client sends to the browser arrives as the exit it was, through the channel that takes the ``None``s out of a dict.

``setSessionRoad`` goes over the Playwright channel, and that channel drops every ``None`` from what it sends, at every depth
(``_pw/_impl/_connection.py``: ``_augment_params`` then ``_filter_none``). The wire form of an exit is full of them (``v6`` of an exit without IPv6, the
``v4`` and ``v6`` of the UDP of a relay that refused, ``stable`` not measured), and ``Exit.from_wire`` of the core takes only the exact keys: sent as a dict, the
exit arrived with keys missing, the server refused it, and the client swallowed the refusal, so the road of the browser stayed the one of the launch while the exit had moved.
The exit now travels as the JSON string of its wire form, the way ``EXIT_PREF`` carries it.

Nothing here has a browser: the exit is built by hand, goes through the real ``_road_params`` and the real ``_augment_params``, and reaches the real server dispatcher, with the
pipe of the engine replaced by a recorder.
"""
from __future__ import annotations

import json
from typing import Any, List, Tuple

import pytest

from _lab_egress import an_exit
from invisible_core._exit import Exit
from invisible_core._udp_exit import launch_proxy_command
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import BrowserDispatcher
from invisible_playwright._pw._impl._connection import _augment_params
from invisible_playwright._session import CommonLaunch

pytestmark = pytest.mark.unit

LAUNCH_PROXY = {"server": "socks5://192.0.2.1:1080", "username": "alice", "password": "not-a-secret"}

# the two exits that lost keys: the UDP refused (its addresses are None) behind an exit with IPv6, and an exit with no IPv6 at all
EXITS = {
    "udp-refused-with-v6": lambda: an_exit(verdict="no", v4="198.51.100.9", v6="2001:db8:b::9"),
    "no-v6": lambda: an_exit(verdict="coherent", v4="198.51.100.9", v6=None),
}


class _Pipe:
    """The pipe of the engine as the browser dispatcher sees it: records every command."""

    def __init__(self) -> None:
        self.sent: List[Tuple[str, Any]] = []

    def send(self, method: str, params: Any = None, *args: Any, **kwargs: Any) -> dict:
        self.sent.append((method, params))
        return {}


def _browser_dispatcher() -> Tuple[BrowserDispatcher, _Pipe]:
    pipe = _Pipe()
    dispatcher = BrowserDispatcher.__new__(BrowserDispatcher)
    dispatcher.conn = pipe
    dispatcher.launch_proxy = dict(LAUNCH_PROXY)
    dispatcher._enable_wait = lambda: None          # a browser whose startup has ended
    return dispatcher, pipe


def _through_the_channel(params: dict) -> dict:
    """What the server receives of what the client sent: the channel's own filter, imported, not copied."""
    return _augment_params(dict(params), None)


@pytest.mark.parametrize("name", sorted(EXITS))
def test_the_wire_form_of_the_exit_loses_keys_in_the_channel_as_a_dict_and_none_as_the_string_of_the_road_params(name):
    exit = EXITS[name]()
    as_a_dict = _through_the_channel({"exit": exit.to_wire()})["exit"]
    with pytest.raises(ValueError):
        Exit.from_wire(as_a_dict)       # the control: this is what the road did before, the core refuses what arrives
    arrived = _through_the_channel(CommonLaunch._road_params(exit))["exit"]
    assert isinstance(arrived, str), "the exit travels as a string, the channel cannot take anything out of it: %r" % (type(arrived),)
    assert Exit.from_wire(json.loads(arrived)).to_wire() == exit.to_wire(), (
        "the exit that reached the server is not the exit that was sent: %r instead of %r" % (json.loads(arrived), exit.to_wire()))


@pytest.mark.parametrize("name", sorted(EXITS))
def test_the_road_the_client_sends_reaches_the_engine_as_the_command_of_the_launch_for_that_exit(name):
    exit = EXITS[name]()
    dispatcher, pipe = _browser_dispatcher()
    dispatcher.op_set_session_road(_through_the_channel(CommonLaunch._road_params(exit)))
    method, body = launch_proxy_command(LAUNCH_PROXY, exit=exit)
    assert pipe.sent == [(method, body)], "the engine was sent %r, expected the command of the launch for the exit %r" % (pipe.sent, (method, body))


def test_a_road_that_is_not_the_string_of_an_exit_is_refused_by_the_server_with_the_protocol_error():
    dispatcher, pipe = _browser_dispatcher()
    for params in ({"exit": EXITS["no-v6"]().to_wire()}, {"exit": "not json"}, {}):
        with pytest.raises(ProtocolException):
            dispatcher.op_set_session_road(params)
    assert pipe.sent == [], "a refused road sent the engine something: %r" % (pipe.sent,)
