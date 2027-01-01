"""A handle is born of the answer that made it, as stock's is: nothing is asked of the page between the engine's answer and the handle.

⛔ THE KNOWN-BAD INPUT: after the answer this server asked the page again (the id of the caller's world, and for a node the adoption into
the utility world). A frame removed or a document replaced in that gap turned a call that had succeeded into an error ("Frame was
detached", "Execution context was destroyed"), and no handle was made. Stock adopts a node when a method of an element first needs it.

No browser here: the engine answers, then the frame goes. The browser half, against stock itself, is
`test_a_handle_is_born_of_the_answer_e2e.py`.
"""
from __future__ import annotations

import pytest
from invisible_core.juggler.injected import (
    CALLER_WORLD,
    FrameDetached,
)
from test_a_handle_that_is_gone_answers_as_its_group import (
    CONTEXT,
    FRAME,
    NOT_ATTACHED,
    _answers,
    _call,
    _detach,
    page,  # noqa: F401 - the fixture
)

from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.steps import run_blocking

pytestmark = pytest.mark.unit

NODE = {"type": "object", "subtype": "node", "objectId": "obj-9"}
OBJECT = {"type": "object", "objectId": "obj-9"}
NUMBER = {"type": "number", "value": 7}
NOTHING = {"value": {"v": "null"}, "handles": []}


def _answering(page, remote, then=lambda: None):  # noqa: F811
    """The caller's code answers `remote` in the frame `payment`, and `then` happens before the server does anything else."""
    worlds = {("payment", CALLER_WORLD): "ctx-3", ("main", CALLER_WORLD): "ctx-1"}
    page.injected.contexts = worlds

    def caller_context(frame_id):
        if (frame_id, CALLER_WORLD) not in worlds:
            raise FrameDetached(f"frame '{frame_id}' was detached")
        return worlds[(frame_id, CALLER_WORLD)]

    def answer(*_args, **_kwargs):
        worlds.pop(("payment", CALLER_WORLD), None)
        then()
        return dict(remote)

    page.injected.caller_context.side_effect = caller_context
    page.injected.call_raw.side_effect = answer
    return page.frame_for("payment")


def _born(page, frame):  # noqa: F811
    made = _call(page, frame, "evaluateExpressionHandle", {"expression": "window.made", "arg": NOTHING})
    return page.server.object(made["handle"]["guid"])


def _runs_the_function(_context, declaration, _args, **_kwargs):
    """The engine, for a function of the caller: the function, then what it answers."""
    return {"type": "function", "objectId": "the-function"} if declaration == "eval" else {"type": "string", "value": "n"}


def _node(page):  # noqa: F811
    """A handle of a node, its frame still there, and the adoption that answers `util-1`."""
    handle = _born(page, _answering(page, NODE))
    page.injected.adopt.return_value = "util-1"
    return handle


@pytest.mark.parametrize("remote", [NODE, OBJECT, NUMBER], ids=["node", "object", "number"])
def test_a_handle_is_made_when_its_frame_is_removed_right_after_the_answer(page, remote):  # noqa: F811
    frame = _answering(page, remote, then=lambda: _detach(page))
    handle = _born(page, frame)
    assert (handle.context, handle.world, handle.object_id) == ("ctx-3", "caller", remote.get("objectId", ""))
    assert not page.injected.adopt.called
    if "objectId" not in remote:
        assert _call(page, handle, "jsonValue") == {"value": {"n": 7}}


def test_a_node_of_a_removed_frame_answers_as_any_handle_of_one(page):  # noqa: F811
    handle = _born(page, _answering(page, NODE, then=lambda: _detach(page)))
    _answers(page, handle, "textContent", CONTEXT)
    _answers(page, handle, "click", FRAME)
    assert not page.injected.adopt.called


def test_wait_for_function_hands_back_a_node_of_a_frame_removed_after_the_answer(page):  # noqa: F811
    frame = _answering(page, NODE)

    def call(_context, declaration, _args, **_kwargs):
        if declaration == "eval":
            return {"type": "function", "objectId": "the-predicate"}
        _detach(page)
        return dict(NODE)

    page.injected.call_raw.side_effect = call
    made = _call(page, frame, "waitForFunction", {"expression": "() => document.body", "arg": NOTHING, "timeout": 5000})
    handle = page.server.object(made["handle"]["guid"])
    assert (handle.context, handle.object_id) == ("ctx-3", "obj-9")
    assert not page.injected.adopt.called


def test_the_first_method_of_an_element_adopts_the_node_and_the_next_does_not(page):  # noqa: F811
    handle = _node(page)
    _call(page, handle, "textContent")
    _call(page, handle, "innerText")
    assert [c.args for c in page.injected.adopt.call_args_list] == [("payment", "obj-9")]
    assert (handle.world, handle.object_id) == ("utility", "util-1")


def test_disposing_an_adopted_node_releases_both(page):  # noqa: F811
    handle = _node(page)
    _call(page, handle, "textContent")
    _call(page, handle, "dispose")
    page.injected.release.assert_any_call("ctx-3", "obj-9")
    page.injected.dispose.assert_called_once_with("payment", "util-1")


def test_disposing_a_node_never_used_as_an_element_releases_the_one(page):  # noqa: F811
    handle = _node(page)
    _call(page, handle, "dispose")
    assert [c.args for c in page.injected.release.call_args_list] == [("ctx-3", "obj-9")]
    assert not page.injected.adopt.called and not page.injected.dispose.called


def test_the_callers_code_on_a_node_runs_where_the_node_was_born(page):  # noqa: F811
    handle = _node(page)
    page.injected.call_raw.side_effect = _runs_the_function
    _call(page, handle, "evaluateExpression", {"expression": "n => n.id", "isFunction": True, "arg": NOTHING})
    assert not page.injected.adopt.called
    assert page.injected.call_raw.call_args.args[0] == "ctx-3"


def test_a_query_from_a_node_adopts_it_before_it_looks(page):  # noqa: F811
    handle = _node(page)
    seen = []

    def query(_params, root=None):
        seen.append((handle.world, root))
        return {}
        yield  # a chain, as the frame's

    handle.frame._query_selector_chain = query
    run_blocking(handle.chain_for("querySelector", {"selector": "a"})[1]())
    assert seen == [("utility", "util-1")]


def test_a_node_given_as_the_option_is_adopted(page):  # noqa: F811
    handle = _node(page)
    assert handle.frame._option_nodes({"elements": [{"guid": handle.guid}]}) == ["util-1"]


def test_a_node_given_to_another_frame_is_adopted_first(page):  # noqa: F811
    handle = _node(page)
    page.injected.adopt.side_effect = lambda _frame, object_id, into=None: "road" if into else "util-1"
    page.injected.node_to_caller.return_value = "copy"
    page.injected.call_raw.side_effect = _runs_the_function
    _call(page, page.frame, "evaluateExpression",
          {"expression": "n => n.id", "isFunction": True, "arg": {"value": {"h": 0}, "handles": [{"guid": handle.guid}]}})
    assert [(c.args, c.kwargs) for c in page.injected.adopt.call_args_list] == [
        (("payment", "obj-9"), {}), (("payment", "util-1"), {"into": "main"})]


@pytest.mark.parametrize("method,expected", [("textContent", CONTEXT), ("click", NOT_ATTACHED)])
def test_a_document_that_went_before_the_adoption_answers_as_gone(page, method, expected):  # noqa: F811
    handle = _node(page)
    page.injected.adopt.side_effect = FrameDetached("frame 'payment' was detached")
    _answers(page, handle, method, expected)
    assert (handle.world, handle.object_id) == ("caller", "obj-9")


def test_an_adoption_that_answers_nothing_is_still_refused(page):  # noqa: F811
    handle = _node(page)
    page.injected.adopt.return_value = None
    with pytest.raises(ProtocolException) as raised:
        _call(page, handle, "textContent")
    assert str(raised.value) == "the node the expression returned could not be handed back"
