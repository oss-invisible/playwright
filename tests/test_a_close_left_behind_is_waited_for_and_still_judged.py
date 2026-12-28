"""The step of `test_a_web_socket_is_told_as_on_stock_e2e.py` that is made again until the close of its socket is said: it stops at the first
close, a browser that never says it still differs from one that does, and a round that says anything else is red at once.

NO BROWSER HERE: the step's own function over rounds that are written down.
"""
from __future__ import annotations

import asyncio

import pytest

from test_a_web_socket_is_told_as_on_stock_e2e import ROUNDS_OF_A_CLOSE_LEFT_BEHIND, _until_its_close_is_said

pytestmark = pytest.mark.unit

FIRST = ["framereceived", "first"]
SAID = {"url": "ws://s/stays", "events": [FIRST, ["close", True]], "is_closed": True}
NOT_SAID = {"url": "ws://s/stays", "events": [FIRST], "is_closed": False}


def _run(rounds):
    """The record the step returns over `rounds`, the last of them said for ever, and how many rounds it made."""
    made = []

    async def one_round():
        made.append(rounds[min(len(made), len(rounds) - 1)])
        return made[-1]

    return asyncio.run(_until_its_close_is_said(one_round)), len(made)


def test_the_first_round_that_says_the_close_is_the_one_compared():
    assert _run([SAID]) == (SAID, 1)
    assert _run([NOT_SAID, NOT_SAID, SAID]) == (SAID, 3)


def test_a_browser_that_never_says_the_close_differs_from_one_that_does():
    record, made = _run([NOT_SAID])
    assert (record, made) == (NOT_SAID, ROUNDS_OF_A_CLOSE_LEFT_BEHIND)
    assert record != _run([SAID])[0]


@pytest.mark.parametrize("wrong", [
    {"url": "u", "events": [], "is_closed": False},
    {"url": "u", "events": [["close", True]], "is_closed": True},
    {"url": "u", "events": [FIRST, ["socketerror", "lost"]], "is_closed": False},
    {"url": "u", "events": [FIRST, ["close", False]], "is_closed": True},
    {"url": "u", "events": [FIRST, ["close", True], ["close", True]], "is_closed": True},
    {"url": "u", "events": [FIRST], "is_closed": True},
    {"url": "u", "events": [FIRST, ["close", True]], "is_closed": False},
], ids=["nothing-heard", "closed-unheard", "another-event", "closed-said-open", "closed-twice", "closed-without-the-event", "event-without-closed"])
def test_a_round_that_says_something_else_is_red_at_once(wrong):
    with pytest.raises(AssertionError):
        _run([wrong, SAID])
