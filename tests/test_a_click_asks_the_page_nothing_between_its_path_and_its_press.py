"""A person looks, moves, presses: the page is asked nothing in between.

The server used to draw the whole path of the pointer first and then call the
core's action, whose checks (visible, stable, in view, where is it now) came
after the path and before the button. A busy page answers those late, and reads a
gap between the pointer arriving and the button going down that no user's machine
adds. The path is walked inside the action now: every question comes before the
first point, and from there to the button nothing is asked.

A real `PageDispatcher` over a real `Actions`; the connection only records.
"""
from __future__ import annotations

import pytest

import test_pointer_server as _server
from test_pointer_server import _boxes_of, build_page, play

clock = _server.clock  # the fixture: the pointer, the strokes and the core's pauses on one clock

pytestmark = pytest.mark.unit

#: Everything the client asks the page through its script.
QUESTIONS = ("context_id", "query_selector", "scroll_element", "scroll_into_view", "element_states", "element_state",
             "evaluate", "call", "bounding_box", "border_widths", "check_hit_target")


def _record(page):
    """One list, in order: the client's questions to the page and the events it sends."""
    order = []

    def noting(name, asked):
        def wrapped(*args, **kwargs):
            order.append(name)
            return asked(*args, **kwargs)
        return wrapped

    for name in QUESTIONS:
        setattr(page.injected_fake, name, noting(name, getattr(page.injected_fake, name)))
    connection = page.actions.c
    send = connection.send

    def sent(method, params=None, *args, **kwargs):
        order.append(params["type"] if method == "Page.dispatchMouseEvent" else method)
        return send(method, params, *args, **kwargs)

    connection.send = sent
    return order


@pytest.mark.parametrize("hand", [{}, {"position": {"x": 7.0, "y": 9.0}}], ids=["the hand's point", "the caller's point"])
@pytest.mark.parametrize("action", ["click", "dblclick", "check"])
def test_the_path_leads_straight_to_the_button(clock, action, hand):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    order = _record(page)

    play(page, clock, [[action, "#b", hand]])

    first, down = order.index("mousemove"), order.index("mousedown")
    assert "element_states" in order[:first] and "scroll_into_view" in order[:first], order
    assert order[first:down].count("mousemove") > 3, "no path was drawn: %r" % (order,)
    assert [step for step in order[first:down] if step != "mousemove"] == [], order


def test_a_hover_ends_its_path_on_the_element_with_nothing_asked_on_the_way(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    order = _record(page)

    play(page, clock, [["hover", "#b"]])

    first, last = order.index("mousemove"), len(order) - 1 - order[::-1].index("mousemove")
    assert "element_states" in order[:first], order
    assert order[first:last].count("mousemove") > 3, "no path was drawn: %r" % (order,)
    assert [step for step in order[first:last] if step != "mousemove"] == [], order
