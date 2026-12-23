"""`set_content` waits for the load of the document it writes, not of the old one.

`document.open()` starts a document without a navigation, so the lifecycle keeps
the states of the previous one and a wait on them answered at once. The listener
goes on the window between `open()` and `write()`.
"""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from invisible_core.juggler.injected import ContextDestroyed
from invisible_playwright._juggler import server

pytestmark = pytest.mark.unit


def _set_content(wait_until=None, *, raises=None, in_flight=()):
    """What one `set_content` evaluated, asked the lifecycle and slept."""
    scripts, asked, pauses = [], [], []
    open_requests = dict.fromkeys(in_flight)

    def evaluate(frame_id, script, **kwargs):
        scripts.append(script)
        if raises:
            raise raises

    def pause(seconds):
        pauses.append(seconds)
        open_requests.clear()
        threading.Event().wait(seconds)

    frame = SimpleNamespace(
        frame_id="f", _timeout=lambda params: 30.0,
        injected=SimpleNamespace(evaluate_in_caller=evaluate),
        lifecycle=SimpleNamespace(
            _open=open_requests, _last_activity=0.0,
            wait_for_state=lambda frame_id, state, **kwargs: asked.append(state)),
        page=SimpleNamespace(wait_while_open=pause))
    frame._wait_for_quiet = lambda deadline: server.FrameDispatcher._wait_for_quiet(frame, deadline)
    params = {"html": "<p>x</p>"}
    if wait_until:
        params["waitUntil"] = wait_until
    server.FrameDispatcher.op_set_content(frame, params)
    return scripts[0], asked, pauses


@pytest.mark.parametrize("wait_until, event", [
    (None, "load"), ("load", "load"), ("domcontentloaded", "DOMContentLoaded"),
    ("networkidle", "load")])
def test_the_listener_is_added_after_open_and_before_write(wait_until, event):
    script, asked, _ = _set_content(wait_until)
    listener = script.index('window.addEventListener("%s"' % event)
    assert script.index("document.open()") < listener < script.index("document.write(")
    assert asked == []


def test_commit_listens_for_nothing():
    script, asked, _ = _set_content("commit")
    assert "addEventListener" not in script
    assert "done(); }))()" in script
    assert asked == []


def test_a_document_that_navigates_away_is_waited_for_by_the_lifecycle():
    _, asked, _ = _set_content("load", raises=ContextDestroyed("gone"))
    assert asked == ["load"]


def test_networkidle_counts_its_quiet_from_the_load_of_the_new_document():
    began = time.monotonic()
    _, _, pauses = _set_content("networkidle", in_flight=["r"])
    assert pauses and time.monotonic() - began >= server.IDLE_QUIET
