"""`set_content` waits for the document it writes, not for the old one.

`document.open()` starts a document without a navigation, so the lifecycle keeps
the states of the previous one and a wait on them answered at once. The script
logs a marker between `open()` and `write()`; the page's listener starts the
lifecycle of the frame over on it and hands it to nobody else.
"""
from __future__ import annotations

import re
import threading
from types import SimpleNamespace

import pytest

from invisible_core.juggler.connection import ReplyTimeout
from invisible_core.juggler.injected import ContextDestroyed
from invisible_playwright._juggler import server

pytestmark = pytest.mark.unit


class _StateWait:
    """What `Lifecycle.state_wait` gives: made before the script is written, and `result` is where the call waits."""

    def __init__(self, result):
        self.result = result

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def look(self):
        pass


def _page():
    """The part of the page dispatcher `op_set_content` and its marker use."""
    seen = {"opened": [], "logged": [], "emitted": [], "states": []}
    page = SimpleNamespace(
        channel={"guid": "page"}, _console_log=[], _set_content_markers={}, _announced=True,
        lifecycle=SimpleNamespace(
            document_opened=seen["opened"].append,
            state_wait=lambda frame_id, state, **kwargs: _StateWait(lambda: seen["states"].append(state))),
        context=SimpleNamespace(options={},
                                emit=lambda name, entry: seen["emitted"].append(entry["text"])),
        _remember=lambda log, entry: seen["logged"].append(entry["text"]),
        wait_while_open=lambda seconds: threading.Event().wait(seconds))
    return page, seen


def _console(page, text):
    server.PageDispatcher._on_juggler_event(
        page, "Runtime.console", {"type": "debug", "args": [{"value": text}]})


def _set_content(page, params=None, *, marker_after=0, raises=None):
    """Run one `set_content`; the engine answers with the marker (`marker_after` seconds later, or never when None)."""
    scripts = []

    def evaluate(frame_id, script, **kwargs):
        scripts.append(script)
        marker = re.search(r'console\.debug\("(.*?)"\)', script).group(1)
        if marker_after == 0:
            _console(page, marker)
        elif marker_after is not None:
            threading.Timer(marker_after, _console, (page, marker)).start()
        if raises:
            raise raises

    frame = SimpleNamespace(
        frame_id="f", page=page, lifecycle=page.lifecycle,
        _timeout=lambda params: params.get("timeout", 30.0),
        injected=SimpleNamespace(evaluate_in_caller=evaluate))
    server.FrameDispatcher.op_set_content(frame, dict({"html": "<p>x</p>"}, **(params or {})))
    return scripts[0]


@pytest.mark.parametrize("wait_until, state", [
    (None, "load"), ("load", "load"), ("domcontentloaded", "domcontentloaded"),
    ("networkidle", "networkidle"), ("commit", "commit")])
def test_the_lifecycle_of_the_frame_starts_over_and_is_waited_on(wait_until, state):
    page, seen = _page()
    script = _set_content(page, {"waitUntil": wait_until} if wait_until else None)
    assert script.index("document.open()") < script.index("console.debug(") < script.index("document.write(")
    assert seen["opened"] == ["f"] and seen["states"] == [state]
    assert page._set_content_markers == {}


def test_the_marker_is_no_message_of_the_page():
    page, seen = _page()
    _set_content(page)
    assert seen["logged"] == [] and seen["emitted"] == []
    _console(page, "a message of the page")
    assert seen["logged"] == seen["emitted"] == ["a message of the page"]


def test_it_waits_for_a_marker_that_comes_after_the_answer_of_the_script():
    page, seen = _page()
    _set_content(page, {"timeout": None}, marker_after=0.2)
    assert seen["opened"] == ["f"] and seen["states"] == ["load"]


def test_a_marker_that_never_comes_ends_at_the_deadline():
    page, seen = _page()
    with pytest.raises(TimeoutError, match="did not reach 'load'"):
        _set_content(page, {"timeout": 0.1}, marker_after=None)
    assert seen["states"] == [] and page._set_content_markers == {}


@pytest.mark.parametrize("given", [{"marker_after": None}, {"raises": ReplyTimeout("Runtime.evaluate: no reply")}],
                         ids=["no-marker", "no-reply"])
def test_a_set_content_out_of_time_says_what_it_waited_for_and_what_to_pass(given):
    page, seen = _page()
    with pytest.raises(TimeoutError) as raised:
        _set_content(page, {"timeout": 0.1}, **given)
    assert str(raised.value) == (
        "Timeout 100ms exceeded: the content set did not reach 'load'. Pass set_content a longer timeout=, or an earlier "
        "wait_until= (commit, domcontentloaded).")
    assert seen["states"] == [] and page._set_content_markers == {}


def test_a_document_that_navigates_away_after_the_marker_is_waited_for():
    page, seen = _page()
    _set_content(page, raises=ContextDestroyed("gone"))
    assert seen["states"] == ["load"]


def test_a_context_destroyed_before_the_document_opened_is_an_error():
    page, seen = _page()
    with pytest.raises(ContextDestroyed):
        _set_content(page, marker_after=None, raises=ContextDestroyed("gone"))
    assert seen["states"] == [] and page._set_content_markers == {}


def test_the_client_is_told_to_forget_the_states_of_the_old_document():
    emitted = []
    child = SimpleNamespace(emit=lambda name, params: emitted.append((name, params)))
    page = SimpleNamespace(
        _announced_closed=False, frame_for=lambda frame_id: child,
        _forget_said_before_announcement=lambda frame: None)
    server.PageDispatcher._on_lifecycle(page, "documentOpened", "f", "http://a/")
    assert emitted == [("loadstate", {"remove": state})
                       for state in ("domcontentloaded", "load", "networkidle")]
