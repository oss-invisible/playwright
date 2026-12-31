"""[F617] A handle that holds a plain value gives that value to the caller's function, and the properties of a handle are read
as stock Playwright reads them.

⛔ THE KNOWN-BAD INPUT, measured against stock: `evaluate` on a handle of `5` answered `undefined`, `get_property("id")` of an
element gave a handle that answered an internal error, the properties of a node were none, and `get_properties` ran the
getters of the page, one command per name.

No browser here: what goes to the engine is read off the commands. The browser half, against stock itself, is
`test_a_handle_of_a_value_gives_its_value_e2e.py`.
"""
from __future__ import annotations

import pytest

from test_every_argument_reaches_the_page_as_playwright_sends_it import FUNCTION, _Engine, page  # noqa: F401 - the fixture
from invisible_playwright._juggler.server import ElementHandleDispatcher

pytestmark = pytest.mark.unit


class _Lists(_Engine):
    """The engine that also lists the properties of an object."""

    def __init__(self):
        super().__init__()
        self.listed = [{"name": "id", "value": {"value": "x"}}]

    def properties(self, context, object_id):
        self.log.append(("properties", context, object_id))
        return list(self.listed)

    def adopt(self, frame_id, element=None, *, into=None):
        self.log.append(("adopt", frame_id, element, into))
        return "moved-" + element

    def of(self, kind):
        return [entry[1:] for entry in self.log if entry[0] == kind]


@pytest.fixture
def engine():
    return _Lists()


def _value_handle(page, remote):  # noqa: F811 (the fixture imported above)
    return ElementHandleDispatcher(page.server, page.frame, "", world="caller", remote=remote, context="world-1")


def _object_handle(page):  # noqa: F811 (the fixture imported above)
    return ElementHandleDispatcher(page.server, page.frame, "obj-9", world="caller", context="world-1")


def _node_handle(page):  # noqa: F811 (the fixture imported above)
    return ElementHandleDispatcher(page.server, page.frame, "u-1")


def _made(page, answer):  # noqa: F811 (the fixture imported above)
    return page.server._objects[answer["handle"]["guid"]]


VALUES = [
    ({"value": 5}, {"value": 5}),
    ({"value": "abc"}, {"value": "abc"}),
    ({"value": True}, {"value": True}),
    ({"value": None, "subtype": "null", "type": "object"}, {"value": None}),
    ({"unserializableValue": "NaN"}, {"unserializableValue": "NaN"}),
    ({"unserializableValue": "-0"}, {"unserializableValue": "-0"}),
    ({"unserializableValue": "Infinity"}, {"unserializableValue": "Infinity"}),
    ({"type": "undefined"}, {}),
]


@pytest.mark.parametrize("method", ["evaluateExpression", "evaluateExpressionHandle"])
@pytest.mark.parametrize("remote, sent", VALUES, ids=["number", "string", "boolean", "null", "nan", "minus-zero", "infinity", "undefined"])
def test_the_function_of_a_value_handle_is_given_the_value(page, engine, method, remote, sent):  # noqa: F811 (the fixture imported above)
    """Known-bad: `{"objectId": ""}`, which the engine reads as no argument."""
    _value_handle(page, remote).call(method, {"expression": "x => x", "isFunction": True})
    (call,) = engine.callers()
    assert call[3][:2] == [{"objectId": "the-function"}, sent], call[3]


def test_the_function_of_an_object_handle_is_given_the_object(page, engine):  # noqa: F811 (the fixture imported above)
    _object_handle(page).call("evaluateExpression", {"expression": "x => x", "isFunction": True})
    (call,) = engine.callers()
    assert call[3][:2] == [{"objectId": "the-function"}, {"objectId": "obj-9"}]


@pytest.mark.parametrize("handle, receiver, released", [
    (_node_handle, {"objectId": "copy-u-1"}, ["copy-u-1", "made-1"]),
    (_object_handle, {"objectId": "obj-9"}, ["made-1"]),
], ids=["node", "object"])
def test_a_property_is_put_in_an_object_and_taken_off_it_by_the_engine(page, engine, handle, receiver, released):  # noqa: F811 (the fixture imported above)
    """The function returns the object that holds the property, so a promise there is not waited for; the engine lists it."""
    engine.answers = [{"objectId": "made-1", "type": "object"}]
    answer = handle(page).call("getProperty", {"name": "id"})
    (call,) = engine.callers()
    assert call[3] == [{"objectId": "the-function"}, receiver, {"value": "id"}] and call[4] is False, call
    assert engine.of("properties") == [("world-1", "made-1")]
    assert [one for _, one in engine.of("release") if one != "the-function"] == released
    assert _made(page, answer).call("jsonValue", {}) == {"value": {"s": "x"}}


@pytest.mark.parametrize("handle, asked, released", [
    (_node_handle, "copy-u-1", ["copy-u-1"]),
    (_object_handle, "obj-9", []),
], ids=["node", "object"])
def test_the_properties_are_one_question_to_the_engine(page, engine, handle, asked, released):  # noqa: F811 (the fixture imported above)
    """Known-bad: a `Object.keys` and one read per name, which ran the getters of the page and lost what a node holds."""
    engine.listed = [{"name": "b", "value": {"value": 1}}, {"name": "a", "value": {"objectId": "o-2", "type": "object"}},
                     {"name": "n", "value": {"objectId": "n-3", "type": "object", "subtype": "node"}}]
    answer = handle(page).call("getPropertyList", {})
    assert engine.of("properties") == [("world-1", asked)]
    assert not engine.calls(), "a function of ours ran to list properties: %s" % engine.calls()
    assert [one["name"] for one in answer["properties"]] == ["b", "a", "n"]
    b, a, n = (page.server._objects[one["value"]["guid"]] for one in answer["properties"])
    assert b.remote == {"value": 1} and (a.world, a.object_id) == ("caller", "o-2")
    assert (n.world, n.object_id) == ("utility", "moved-n-3")
    assert [one for _, one in engine.of("release") if one != "n-3"] == released


RETURNS_AN_OBJECT = {"objectId": "made-1", "type": "object"}


@pytest.mark.parametrize("target, method, params", [
    ("frame", "evaluateExpressionHandle", {"expression": "() => ({})", "isFunction": True}),
    ("frame", "waitForFunction", {"expression": "() => ({})", "isFunction": True, "timeout": 1000}),
    ("node", "evaluateExpressionHandle", {"expression": "x => ({})", "isFunction": True}),
], ids=["evaluate_handle", "wait_for_function", "evaluate_handle of a node"])
def test_a_handle_belongs_to_the_world_its_code_ran_in(page, engine, target, method, params):  # noqa: F811 (the fixture imported above)
    """Known-bad: the world was asked again after the answer, so a frame that had gone to another document by then gave the
    handle a world its object was never in."""
    engine.answers = [dict(RETURNS_AN_OBJECT)]
    engine.worlds_in_turn = ["world-1", "world-2"]
    receiver = page.frame if target == "frame" else _node_handle(page)
    made = _made(page, receiver.call(method, params))
    assert made.context == "world-1"
    assert {entry[1] for entry in engine.calls()} == {"world-1"}, engine.calls()
    assert FUNCTION["objectId"] in [one for _, one in engine.of("release")]
