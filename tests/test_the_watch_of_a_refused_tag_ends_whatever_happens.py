"""The listener that reads a refused tag is removed whatever happens to the insertion [F448].

The real `add_script_tag` / `add_style_tag` of the server with a double of the injected script. The listener itself runs in the engine
(`tests/test_a_tag_the_policy_refuses_raises_e2e.py`). Here is what a browser cannot be made to do at a chosen moment: the document going
away between the insertion and the reading, and an insertion that fails.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from invisible_core.juggler.injected import ContextDestroyed, EvaluationError
from invisible_playwright._juggler import server as module
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import FrameDispatcher

REFUSAL = {"directive": "script-src-elem", "policy": "script-src 'none'"}
WATCHED = ["watch", "insert", ("end", {"objectId": "utility-1"}), ("dispose", "watch-1")]


class _Injected:
    """What the insertion asks of the injected script, in the order it asks."""

    def __init__(self, refusal=None, at_insertion=None, at_the_reading=None):
        self.refusal, self.at_insertion, self.at_the_reading = refusal, at_insertion, at_the_reading
        self.asked = []

    def call(self, frame_id, declaration, *arguments, by_value=True):
        if not arguments:
            self.asked.append("watch")
            return "watch-1"
        self.asked.append(("end", arguments[1]))
        if self.at_the_reading:
            raise self.at_the_reading
        return self.refusal

    def evaluate_in_caller(self, frame_id, expression, by_value=True):
        self.asked.append("insert")
        if self.at_insertion:
            raise self.at_insertion
        return "caller-1"

    def adopt(self, frame_id, object_id):
        return "utility-1"

    def dispose(self, frame_id, object_id):
        self.asked.append(("dispose", object_id))


@pytest.fixture(autouse=True)
def handles(monkeypatch):
    monkeypatch.setattr(module, "ElementHandleDispatcher",
                        lambda server, frame, element: SimpleNamespace(channel={"guid": element}))


def _add(injected, tag, **params):
    frame = FrameDispatcher.__new__(FrameDispatcher)
    frame.server, frame.frame_id = None, "frame-1"
    frame.page = SimpleNamespace(injected=injected, context=SimpleNamespace(options={}))
    return frame._add_tag(params, tag)


@pytest.mark.unit
@pytest.mark.parametrize("tag, outcome", [("script", "did not run"), ("style", "does not apply")])
def test_a_refused_tag_raises_and_says_by_what(tag, outcome):
    injected = _Injected(refusal=REFUSAL)
    with pytest.raises(ProtocolException) as raised:
        _add(injected, tag, content="x")
    for said in ("add_%s_tag" % tag, "Content-Security-Policy", "script-src-elem", "script-src 'none'", outcome, "url=",
                 "bypass_csp=True"):
        assert said in str(raised.value)
    assert injected.asked == WATCHED


@pytest.mark.unit
def test_a_tag_nothing_refused_is_answered_and_the_listener_is_gone():
    injected = _Injected()
    assert _add(injected, "script", content="x") == {"element": {"guid": "utility-1"}}
    assert injected.asked == WATCHED


@pytest.mark.unit
@pytest.mark.parametrize("gone", [ContextDestroyed("navigated"), EvaluationError("can't access dead object")])
def test_a_document_gone_before_the_reading_leaves_the_call_as_it_was(gone):
    injected = _Injected(refusal=REFUSAL, at_the_reading=gone)
    assert _add(injected, "script", content="location.reload()") == {"element": {"guid": "utility-1"}}
    assert injected.asked == WATCHED


@pytest.mark.unit
def test_an_insertion_that_fails_keeps_its_error_and_removes_the_listener():
    injected = _Injected(at_insertion=EvaluationError("boom"), at_the_reading=ContextDestroyed("navigated"))
    with pytest.raises(EvaluationError, match="boom"):
        _add(injected, "script", content="x")
    assert injected.asked == ["watch", "insert", ("end", None), ("dispose", "watch-1")]


@pytest.mark.unit
def test_a_tag_with_a_url_is_judged_by_its_load_and_has_no_listener():
    injected = _Injected(refusal=REFUSAL)
    assert _add(injected, "script", url="http://127.0.0.1/x.js") == {"element": {"guid": "utility-1"}}
    assert injected.asked == ["insert"]
