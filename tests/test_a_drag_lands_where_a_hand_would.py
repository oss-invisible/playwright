"""The two points of a `drag_and_drop`: the caller's when it names them, a hand's when it does not.

Before, `sourcePosition` and `targetPosition` were read by nobody and both ends were the exact centre of their element.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from _pointer_fakes import BOX, make_pointer
from invisible_playwright._juggler.server import FrameDispatcher

pytestmark = pytest.mark.unit


def test_a_hand_offset_is_inside_the_box_off_its_centre_and_nothing_walks():
    page, pointer = make_pointer()
    offset = pointer.landing_offset("F", "#a")
    assert 0 < offset["x"] < BOX["width"] and 0 < offset["y"] < BOX["height"]
    assert (offset["x"], offset["y"]) != (BOX["width"] / 2, BOX["height"] / 2)
    assert (page.moves, page.walks, page.singles) == ([], [], [])


def test_a_point_that_misses_the_element_leaves_the_centre():
    _, pointer = make_pointer(hits=False)
    assert pointer.landing_offset("F", "#a") is None


def _run(params, *, active=True, trial=False):
    sent, asked = {}, []

    def landing_offset(frame_id, selector):
        asked.append((frame_id, selector))
        return {"x": 1.0, "y": 2.0}

    frame = SimpleNamespace(
        frame_id="F",
        page=SimpleNamespace(pointer=SimpleNamespace(active=active, landing_offset=landing_offset)),
        actions=SimpleNamespace(drag_and_drop=lambda source, target, **kw: sent.update(kw)),
        _act_opts=lambda p: {"trial": trial},
        _timeout=lambda p: 30.0,
    )
    frame._position = lambda p: FrameDispatcher._position(frame, p)
    FrameDispatcher.op_drag_and_drop(frame, {"source": "#a", "target": "#b", **params})
    return (sent["source_position"], sent["target_position"], sent["frame_id"]), asked


def test_without_positions_the_hand_chooses_both_ends():
    assert _run({}) == (({"x": 1.0, "y": 2.0}, {"x": 1.0, "y": 2.0}, "F"), [("F", "#a"), ("F", "#b")])


def test_the_caller_s_positions_are_passed_as_they_are():
    sent, asked = _run({"sourcePosition": {"x": 7, "y": 9}, "targetPosition": {"x": 61, "y": 13}})
    assert sent == ({"x": 7, "y": 9}, {"x": 61, "y": 13}, "F")
    assert asked == []


@pytest.mark.parametrize("kw", [{"active": False}, {"trial": True}])
def test_without_a_hand_or_on_a_trial_nothing_is_chosen(kw):
    assert _run({}, **kw) == ((None, None, "F"), [])
