"""`query_selector_all` and `eval_on_selector_all` of an element wait for the utility world as long as they have.

Neither command takes a timeout in the protocol, and the stock driver gives them none, so their time has no limit. The
one wait they reach for the frame's utility world said nothing and got the core's own bound, 10 s until 80, which failed
a command on a host that made the world later than that.
"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from invisible_playwright._juggler.server import FrameDispatcher

pytestmark = pytest.mark.unit


def test_the_wait_for_the_world_of_a_list_in_an_element_has_no_limit():
    injected = Mock()
    injected.call.return_value = "the list"
    injected.context_id.return_value = "context"
    injected.properties.return_value = [{"name": "0", "value": {"objectId": "first"}}]

    assert FrameDispatcher._all(SimpleNamespace(injected=injected), "frame", "span", "root") == ["first"]

    assert injected.context_id.call_args.kwargs == {"timeout": None}
