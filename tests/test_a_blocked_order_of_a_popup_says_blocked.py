"""A guard of the popup orders that expires says blocked and what it was waiting for, and never an outcome of the invariant.

The orders are ``test_every_order_of_the_events_of_a_popup_gives_one_page_event.py``. Here the engine announces no popup, so no adoption ever
starts: the first guard expires, shortened so that the test does not wait for it, and the run stops at that case.
"""
from __future__ import annotations

import pytest

import test_every_order_of_the_events_of_a_popup_gives_one_page_event as orders

pytestmark = pytest.mark.unit


def test_a_guard_that_expires_says_blocked_and_what_it_was_waiting_for(monkeypatch):
    monkeypatch.setattr(orders, "BLOCKED_AFTER_S", 0.2, raising=False)
    monkeypatch.setattr(orders.Engine, "attach", lambda self, opener_target, context_id: None)
    with pytest.raises(AssertionError, match=r"^blocked: waited .* for the adoption thread to start \(events "):
        orders.test_every_order_of_the_events_of_a_popup_gives_one_page_event("detach")
