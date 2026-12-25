"""The judge of the held-key walk names what went wrong with the front, from the events the two pages heard.

The walk is ``test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e.py``. A red of it (run 51769720442 of
oss-invisible/playwright) held keydown, blur, focus and keyup, all of the opener: it was reported as a keyup born after the front
was lost, while the opener had the front again at the release. What is wrong there is that the opener took the front back.
"""
from __future__ import annotations

import test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e as walk


def _keys(*heard):
    """The events of the pages in the order heard, one millisecond apart."""
    return [[who, type_, float(t)] for t, (who, type_) in enumerate(heard)]


class _Page:
    """What the walk asks a page: the events the two pages heard, in order."""

    def __init__(self, keys):
        self._keys = keys

    def evaluate(self, expression):
        assert expression == "window.__keys"
        return self._keys


def test_a_front_taken_back_is_red_by_its_own_name():
    keys = _keys(("opener", "keydown"), ("opener", "blur"), ("opener", "focus"), ("opener", "keyup"))
    assert "took the front back" in str(walk._front_at_release(keys, 400))


def test_a_release_born_after_the_front_was_lost_is_red():
    keys = _keys(("opener", "keydown"), ("opener", "blur"), ("opener", "keyup"))
    assert "born after it had lost the front" in str(walk._front_at_release(keys, 400))


def test_a_release_to_the_popup_in_front_is_green():
    keys = _keys(("opener", "keydown"), ("opener", "blur"), ("popup", "focus"), ("popup", "keyup"))
    assert walk._front_at_release(keys, 400) is None


def test_a_popup_that_had_the_focus_before_its_listeners_has_the_focus():
    keys = _keys(("opener", "keydown"), ("opener", "blur"), ("popup", "had focus"), ("popup", "keyup"))
    assert walk._heard(_Page(keys), "popup", "focus")
    assert walk._front_at_release(keys, 400) is None


def test_a_popup_that_neither_said_nor_had_the_focus_is_red():
    keys = _keys(("opener", "keydown"), ("opener", "blur"), ("popup", "keyup"))
    assert not walk._heard(_Page(keys), "popup", "focus")
