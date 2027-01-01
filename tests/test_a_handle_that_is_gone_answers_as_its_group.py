"""A handle to something that is gone (document navigated, frame removed, node removed) answers what stock Playwright answers.

⛔ THE KNOWN-BAD INPUT, measured against stock: a handle kept across a navigation or a frame removal answered "Target page, context or browser
has been closed" (nothing was closed), an engine text ("Cannot find object with id"), a false success, or ran the caller's code in the new
document. Stock answers by the method: a read says the context was destroyed, an action that the element is not attached (or the frame was
detached), a few give their "no" value. A call already under way when the frame is removed is answered as for a navigated document.

No browser here: the handle's operations are made to fail the way the engine and the core make them fail. The browser half, against stock
itself, is `test_a_handle_that_is_gone_says_what_stock_says_e2e.py`.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from invisible_core.juggler.connection import (
    EventListeners,
    ProtocolError,
    ReplyTimeout,
)
from invisible_core.juggler.injected import (
    ContextDestroyed,
    EvaluationError,
    FrameDetached,
)
from invisible_core.juggler.lifecycle import Lifecycle

from invisible_playwright._juggler.dispatcher import (
    Dispatcher,
    ProtocolException,
    TargetClosedError,
)
from invisible_playwright._juggler.server import (
    ElementHandleDispatcher,
    FrameDispatcher,
    JugglerServer,
    PageDispatcher,
)
from invisible_playwright._juggler.steps import run_blocking

pytestmark = pytest.mark.unit

CONTEXT = "Execution context was destroyed, most likely because of a navigation"
NOT_ATTACHED = "Element is not attached to the DOM"
FRAME = "Frame was detached"

#: method -> (its document navigated or anything went under the call, its frame removed before the call). A text is the error, a dict
#: the answer.
READ = (CONTEXT, CONTEXT)
ACTION = (NOT_ATTACHED, FRAME)
QUERY = (CONTEXT, FRAME)
EXPECTED = {
    **dict.fromkeys(["textContent", "innerText", "innerHTML", "inputValue", "getAttribute", "isEnabled", "isDisabled", "isChecked",
                     "isEditable", "evaluateExpression", "evaluateExpressionHandle", "jsonValue", "getProperty", "getPropertyList",
                     "dispatchEvent", "waitForSelector", "ownerFrame"], READ),
    **dict.fromkeys(["click", "dblclick", "hover", "fill", "type", "press", "focus", "check", "uncheck", "selectOption", "selectText",
                     "setInputFiles", "scrollIntoViewIfNeeded", "screenshot", "contentFrame", "waitForElementState"], ACTION),
    **dict.fromkeys(["querySelector", "querySelectorAll", "evalOnSelector", "evalOnSelectorAll"], QUERY),
    "isVisible": ({"value": False}, FRAME),
    "isHidden": ({"value": True}, FRAME),
    "boundingBox": ({"value": None}, {"value": None}),
}
#: The rows with no group: released, refused or not Playwright's, the same before and after.
NO_GROUP = {"dispose", "checkHitTarget", "tap"}

#: What says the thing the handle holds is gone, as the core and the engine say it.
GONE = {
    "context": lambda: ContextDestroyed(CONTEXT + " (Runtime.callFunction, context 3)"),
    "frame": lambda: FrameDetached("frame 'payment' was detached"),
    "object": lambda: ProtocolError("Protocol error (Page.describeNode): Cannot find object with id = id-3"),
    "node": lambda: ProtocolError("Protocol error (Page.scrollIntoViewIfNeeded): Node is detached from document"),
}


@pytest.fixture
def page():
    server = JugglerServer()
    server.attach(SimpleNamespace(emit_message=lambda message: None))
    context = Dispatcher(server, None)
    context.options = {}
    page = object.__new__(PageDispatcher)
    page.context = context
    page.lifecycle = Lifecycle(EventListeners(), "session")
    page.injected = Mock(contexts={})
    page.actions = Mock()
    page.send = Mock(return_value={})
    page._frames = {}
    page._told_attached = set()
    page._frames_lock = threading.RLock()
    page._announce_lock = threading.RLock()
    page._announced = True
    page._said_before_announcement = []
    page._navigation_requests = {}
    page._announced_closed = False
    page._calls_waiting, page._binding_ends = {}, {}
    Dispatcher.__init__(page, server, context)
    page.frame = FrameDispatcher(server, page, "main")
    for fid, parent in (("main", None), ("payment", "main")):
        page.lifecycle._on_event("Page.frameAttached", {"frameId": fid, "parentFrameId": parent})
    page.lifecycle.announce = page._on_lifecycle
    return page


def _handle(page, frame="payment", **how):
    return ElementHandleDispatcher(page.server, page.frame_for(frame), "object-1", **how)


def _detach(page, frame_id="payment"):
    page.lifecycle._on_event("Page.frameDetached", {"frameId": frame_id})


def _call(page, handle, method, params=None):
    return page.server.handle({"guid": handle.guid, "method": method, "params": params or {}})


def _answers(page, handle, method, expected):
    if isinstance(expected, dict):
        assert _call(page, handle, method) == expected
        return
    with pytest.raises(Exception) as raised:
        _call(page, handle, method)
    assert isinstance(raised.value, ProtocolException) and not isinstance(raised.value, TargetClosedError), repr(raised.value)
    assert str(raised.value) == expected


def _fails(handle, method, failure):
    """The operation behind `method` fails with `failure`."""
    operation = Mock(side_effect=failure)
    setattr(handle, ElementHandleDispatcher.METHODS[method], operation)
    return operation


def test_every_method_of_a_handle_has_a_group_or_is_named_without_one():
    assert set(ElementHandleDispatcher.METHODS) == set(EXPECTED) | NO_GROUP
    assert not set(EXPECTED) & NO_GROUP


@pytest.mark.parametrize("why", sorted(GONE))
@pytest.mark.parametrize("method", sorted(EXPECTED))
def test_what_went_under_a_call_is_answered_as_its_group(page, method, why):
    handle = _handle(page)
    _fails(handle, method, GONE[why]())
    _answers(page, handle, method, EXPECTED[method][0])


@pytest.mark.parametrize("method", sorted(m for m, row in EXPECTED.items() if row == ACTION))
def test_an_action_whose_node_is_not_connected_says_so(page, method):
    handle = _handle(page)
    _fails(handle, method, EvaluationError("focus: error:notconnected"))
    _answers(page, handle, method, NOT_ATTACHED)


@pytest.mark.parametrize("method", sorted(EXPECTED))
def test_a_handle_of_a_removed_frame_answers_without_asking_the_page(page, method):
    handle = _handle(page)
    _detach(page)
    operation = _fails(handle, method, AssertionError("asked the page about a frame that is gone"))
    _answers(page, handle, method, EXPECTED[method][1])
    assert not operation.called


@pytest.mark.parametrize("why", sorted(GONE))
@pytest.mark.parametrize("method", sorted(EXPECTED))
def test_a_frame_removed_during_the_call_is_answered_as_for_a_navigated_document(page, method, why):
    """Stock's document dies before its frame is seen as detached: a `click` under way says the element is not attached and an
    `evalOnSelector` that the context was destroyed, where the same calls made after the removal say the frame was detached."""
    handle = _handle(page)

    def removed_under_it(params):
        _detach(page)
        raise GONE[why]()

    _fails(handle, method, removed_under_it)
    _answers(page, handle, method, EXPECTED[method][0])


@pytest.mark.parametrize("method", ["evaluateExpression", "evaluateExpressionHandle", "querySelector"])
def test_the_chain_of_a_call_answers_as_the_call_does(page, method):
    def gone(*_args, **_kwargs):
        raise GONE["object"]()
        yield

    handle = _handle(page)
    handle._evaluate = handle._evaluate_handle = gone
    page.frame_for("payment")._query_selector_chain = gone
    _, chain = handle.chain_for(method, {})
    with pytest.raises(ProtocolException) as raised:
        run_blocking(chain())
    assert str(raised.value) == CONTEXT
    _detach(page)
    _, chain = handle.chain_for(method, {})
    with pytest.raises(ProtocolException) as raised:
        run_blocking(chain())
    assert str(raised.value) == EXPECTED[method][1]


@pytest.mark.parametrize("failure", [
    EvaluationError("Error: Cannot find object with id, Node is detached from document, error:notconnected"),
    ProtocolError("Protocol error (Page.describeNode): Failed to find frame with id = frame-9"),
    ReplyTimeout("Page.describeNode: no reply within 30s"),
    TargetClosedError("Target page, context or browser has been closed"),
    TimeoutError("Timeout 30000ms exceeded"),
    ProtocolError('Runtime.callFunction: Failed "callFunction": browser::page[0f2a]/10/23622320129/17 is disposed.'),
], ids=["the-callers-own-code", "another-engine-text", "no-reply", "target-closed", "timeout", "a-root-disposed"])
@pytest.mark.parametrize("method", ["evaluateExpression", "textContent", "ownerFrame", "querySelector"])
def test_any_other_failure_passes_as_it_is(page, method, failure):
    handle = _handle(page)
    _fails(handle, method, failure)
    with pytest.raises(type(failure)) as raised:
        _call(page, handle, method)
    assert raised.value is failure


@pytest.mark.parametrize("method", ["jsonValue", "getPropertyList"])
@pytest.mark.parametrize("removed", [False, True], ids=["navigated", "frame-removed"])
def test_a_primitive_answers_from_itself(page, method, removed):
    page.injected.caller_context.return_value = "world-new"
    handle = ElementHandleDispatcher(page.server, page.frame_for("payment"), "", world="caller",
                                     remote={"value": 7}, context="world-old")
    if removed:
        _detach(page)
    answer = _call(page, handle, method)
    assert answer == ({"value": {"n": 7}} if method == "jsonValue" else {"properties": []})
    assert not page.injected.call_raw.called


def test_a_primitive_of_the_callers_code_keeps_its_world(page):
    """The world is the one the code was sent to, read before it runs: after it, the frame may be gone."""
    page.injected.caller_context.return_value = "world-old"

    def ran(*_args, **_kwargs):
        page.injected.caller_context.return_value = "world-new"
        return {"value": 7}

    page.injected.evaluate_raw.side_effect = ran
    answer = _call(page, page.frame, "evaluateExpressionHandle", {"expression": "7"})
    assert page.server._objects[answer["handle"]["guid"]].context == "world-old"


def test_a_value_handle_runs_in_the_world_it_was_born_in(page):
    """Known-bad: `handle.evaluate("window.x = 1")` after a navigation ran in the new document and answered ok."""
    page.injected.caller_context.return_value = "world-new"
    page.injected.evaluate_raw.side_effect = lambda _context, text, **_k: (
        {"value": 1} if text == "1" else {"type": "function", "objectId": "the-function"})
    page.injected.call_raw.side_effect = lambda context, declaration, args, **k: (
        page.injected.evaluate_raw(context, args[0]["value"]) if declaration == "eval" else {"objectId": "made-1", "type": "object"})
    page.injected.properties.return_value = [{"name": "a", "value": {"value": 1}}]
    page.injected.by_value.return_value = 1
    handle = ElementHandleDispatcher(page.server, page.frame, "obj-5", world="caller", context="world-old")
    for method, params in (("evaluateExpression", {"expression": "1"}), ("evaluateExpressionHandle", {"expression": "1"}),
                           ("jsonValue", {}), ("getProperty", {"name": "a"}), ("getPropertyList", {}), ("dispose", {})):
        _call(page, handle, method, params)
    assert {c.args[0] for c in page.injected.evaluate_raw.call_args_list} == {"world-old"}
    assert {c.args[0] for c in page.injected.call_raw.call_args_list} == {"world-old"}
    assert {c.args[0] for c in page.injected.properties.call_args_list} == {"world-old"}
    assert [c.args[0] for c in page.injected.by_value.call_args_list] == ["world-old"]
    assert ("world-old", "obj-5") in [c.args for c in page.injected.release.call_args_list]


def test_a_navigation_between_the_query_and_the_list_is_the_context_gone(page):
    world = ["world-old"]

    def query(*_args, **_kwargs):
        born = world[0]
        world[0] = "world-new"          # the navigation arrives with the reply of the query
        return "list-of-" + born

    def properties(context, found):
        if context == "world-old":
            raise GONE["context"]()
        raise EvaluationError("ReferenceError: arg is not defined")   # the new world asked for an object of the old one

    page.injected.context_id.side_effect = lambda *a, **k: world[0]
    page.injected.call.side_effect = query
    page.injected.properties.side_effect = properties
    with pytest.raises(ProtocolException) as raised:
        _call(page, _handle(page), "querySelectorAll", {"selector": "p"})
    assert str(raised.value) == CONTEXT


@pytest.mark.parametrize("failure, expected", [
    (ProtocolError("Page.scrollIntoViewIfNeeded: Node does not have a layout object"), "Element is not visible"),
    (ProtocolError("Page.scrollIntoViewIfNeeded: Node is detached from document"), NOT_ATTACHED),
    (ContextDestroyed(CONTEXT), NOT_ATTACHED),
    (ProtocolError("Page.scrollIntoViewIfNeeded: Failed to find frame with id = frame-9"), "Page.scrollIntoViewIfNeeded: Failed to find frame with id = frame-9"),
], ids=["no-layout", "detached-node", "context-gone", "another-engine-text"])
def test_a_picture_is_refused_as_not_visible_only_for_a_node_with_no_box(page, failure, expected):
    page.injected.scroll_into_view.side_effect = failure
    with pytest.raises(Exception) as raised:
        _call(page, _handle(page), "screenshot")
    assert str(raised.value) == expected


def test_a_picture_of_an_empty_box_is_refused_as_not_visible(page):
    page.injected.bounding_box.return_value = {"x": 0, "y": 0, "width": 0, "height": 4}
    with pytest.raises(ValueError, match="Element is not visible"):
        _call(page, _handle(page), "screenshot")


def test_every_refusal_of_the_engine_is_no_box(page):
    page.injected.bounding_box.side_effect = ProtocolError("Page.getContentQuads: Failed to find frame with id = frame-9")
    assert _call(page, _handle(page), "boundingBox") == {"value": None}


@pytest.mark.parametrize("failure, raises", [
    (ReplyTimeout("Page.getContentQuads: no reply"), ReplyTimeout),
    (ProtocolError("Page.getContentQuads: Cannot find session"), TargetClosedError),
], ids=["no-reply", "session-gone"])
def test_a_box_that_was_not_answered_is_not_no_box(page, failure, raises):
    page.injected.bounding_box.side_effect = failure
    with pytest.raises(raises):
        _call(page, _handle(page), "boundingBox")


def test_a_handle_of_a_removed_frame_can_still_be_released(page):
    handle = _handle(page)
    _detach(page)
    assert _call(page, handle, "dispose") is None
    assert handle.disposed and handle.guid not in page.server._objects


def test_handles_of_removed_frames_leave_with_their_page(page):
    before = set(page.server._objects)
    made = []
    for i in range(50):
        frame_id = f"widget-{i}"
        page.lifecycle._on_event("Page.frameAttached", {"frameId": frame_id, "parentFrameId": "main"})
        made.append(_handle(page, frame_id))
        _detach(page, frame_id)
    assert all(not h.disposed for h in made)
    page.dispose()
    assert all(h.disposed for h in made)
    assert set(page.server._objects) <= before
