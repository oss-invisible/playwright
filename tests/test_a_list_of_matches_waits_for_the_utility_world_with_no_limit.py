"""`query_selector_all` and `eval_on_selector_all` of an element wait for the utility world as long as they have.

Neither command takes a timeout in the protocol, and the stock driver gives them none, so their time has no limit. The
one wait they reach for the frame's utility world said nothing and got the core's own bound, 10 s until 80, which failed
a command on a host that made the world later than that. A wait with no limit still ends when the page closes, with
the error of the close: the second case is the core's own wait, with a page whose world never comes.
"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from invisible_core.juggler import waiting
from invisible_core.juggler.connection import EventListeners, TargetClosedError
from invisible_core.juggler.injected import InjectedScript

from invisible_playwright._juggler.server import FrameDispatcher

pytestmark = pytest.mark.unit


def test_the_wait_for_the_world_of_a_list_in_an_element_has_no_limit():
    injected = Mock()
    injected.call.return_value = "the list"
    injected.context_id.return_value = "context"
    injected.properties.return_value = [{"name": "0", "value": {"objectId": "first"}}]

    assert FrameDispatcher._all(SimpleNamespace(injected=injected), "frame", "span", "root") == ["first"]

    assert injected.context_id.call_args.kwargs == {"timeout": None}


class _Engine(EventListeners):
    """An engine that is asked for a world and never makes it."""

    def send(self, method, params=None, session=None, timeout=None):
        return {}

    def post(self, method, params=None, session=None, on_done=None):
        pass


def test_a_page_that_closes_while_the_list_waits_for_the_world_ends_the_command_with_the_close(monkeypatch):
    injected = InjectedScript(_Engine(), "session")
    injected.call = lambda *args, **kwargs: "the list"      # the world goes between this call and the next wait
    slept = []

    class Sleeps:
        """The page closes while the wait sleeps; a second sleep would be a wait the close did not end."""

        def __init__(self, condition):
            pass

        def sleep(self, seconds):
            assert not slept, "the wait went on after the page closed"
            slept.append(seconds)
            injected.detach()

    monkeypatch.setattr(waiting, "Sleeps", Sleeps)

    with pytest.raises(TargetClosedError):
        FrameDispatcher._all(SimpleNamespace(injected=injected), "frame", "span", "root")

    assert slept == [None]
