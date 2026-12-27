"""The two points of a `drag_and_drop`: the caller's when it names them, a hand's when it does not.

Before, `sourcePosition` and `targetPosition` were read by nobody and both ends were the exact centre of their element.
"""
from __future__ import annotations

import contextlib
from types import SimpleNamespace

import pytest

from _pointer_fakes import BOX, make_pointer
from invisible_playwright._juggler.server import FrameDispatcher

pytestmark = pytest.mark.unit


def test_a_hand_offset_is_inside_the_box_off_its_centre_and_nothing_walks():
    page, pointer = make_pointer()
    offset = pointer.landing_offset("F", "el")
    assert 0 < offset["x"] < BOX["width"] and 0 < offset["y"] < BOX["height"]
    assert (offset["x"], offset["y"]) != (BOX["width"] / 2, BOX["height"] / 2)
    assert (page.moves, page.walks, page.singles) == ([], [], [])


def test_a_point_that_misses_the_element_leaves_the_centre():
    _, pointer = make_pointer(hits=False)
    assert pointer.landing_offset("F", "el") is None


def _run(params, *, active=True):
    sent = {}

    def landing_offset(frame_id, element):
        raise AssertionError("the core asks for the point, once the element is there: not this operation")

    frame = SimpleNamespace(
        frame_id="F",
        page=SimpleNamespace(pointer=SimpleNamespace(active=active, landing_offset=landing_offset, _by_wheel=contextlib.nullcontext)),
        actions=SimpleNamespace(drag_and_drop=lambda source, target, **kw: sent.update(kw)),
        _act_opts=lambda p: {"trial": False},
        _timeout=lambda p: 30.0,
    )
    frame._position = lambda p: FrameDispatcher._position(frame, p)
    FrameDispatcher.op_drag_and_drop(frame, {"source": "#a", "target": "#b", **params})
    return (sent["source_position"], sent["target_position"], sent["frame_id"]), landing_offset


def test_without_positions_each_end_is_the_hand_s_to_choose():
    (source, target, frame_id), chooser = _run({})
    assert (source, target, frame_id) == (chooser, chooser, "F")


def test_the_caller_s_positions_are_passed_as_they_are():
    sent, _ = _run({"sourcePosition": {"x": 7, "y": 9}, "targetPosition": {"x": 61, "y": 13}})
    assert sent == ({"x": 7, "y": 9}, {"x": 61, "y": 13}, "F")


def test_without_a_hand_nothing_is_chosen():
    sent, _ = _run({}, active=False)
    assert sent == (None, None, "F")


@pytest.mark.parametrize("position", [{"x": 5, "y": 7}, None], ids=["named", "chosen"])
def test_a_bordered_element_s_offsets_start_inside_the_border(position):
    page, pointer = make_pointer()
    page.injected.border_widths = lambda frame_id, element: (20.0, 12.0)
    aim = pointer._choose_landing("F", "#a", position, "el")
    if position:
        assert aim.landing == (BOX["x"] + 25.0, BOX["y"] + 19.0)
    else:
        assert aim.landing == (BOX["x"] + 20.0 + aim.override["x"], BOX["y"] + 12.0 + aim.override["y"])
