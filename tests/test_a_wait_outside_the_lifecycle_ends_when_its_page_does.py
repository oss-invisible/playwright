"""A wait of a command that is not a wait of the core's lifecycle (which raises `TargetClosedError` at a detach by itself) wakes when its page or download goes.

`Frame.waitForTimeout` slept its whole time on a page that closed in the middle of it, and `Artifact.failure` waited for a download with no
limit and no look at its owner: a thread, and the client's own close behind it, for as long as the page or the browser had been dead. Both now
wake: the first raises what any command on a closed page raises, the second what the other waits of the artifact raise.

No sleep: the thread of the wait says when it is about to wait (an Event), the test ends the page, and the join's expiry is the failure.
"""
from __future__ import annotations

import threading
import types

import pytest

from invisible_core.juggler.connection import TargetClosedError
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import ArtifactDispatcher, FrameDispatcher, PageDispatcher

pytestmark = pytest.mark.unit

#: A wait long enough to be the failure itself if nothing wakes it; the join bounds the test, not this.
LONG_WAIT_MS = 600_000
BOUND_S = 20.0


def _run_in_a_thread(work, about_to_wait):
    """Run `work()` on a thread; return (the thread, a dict that gets "raised" or "returned")."""
    outcome = {}

    def target():
        about_to_wait.set()
        try:
            outcome["returned"] = work()
        except BaseException as failure:  # noqa: BLE001 - the test reads it
            outcome["raised"] = failure
    thread = threading.Thread(target=target, name="the-waiter", daemon=True)
    thread.start()
    return thread, outcome


class _FakeConnection:
    """The close listeners of a connection, and nothing else of it."""

    def __init__(self):
        self.listeners = set()
        self.listening = threading.Event()

    def add_close_listener(self, listener):
        self.listeners.add(listener)
        self.listening.set()

    def remove_close_listener(self, listener):
        self.listeners.discard(listener)

    def end(self):
        for listener in list(self.listeners):
            listener()


def _bare_page():
    page = object.__new__(PageDispatcher)
    page.context = types.SimpleNamespace(browser=types.SimpleNamespace(conn=_FakeConnection()))     # where `page.conn` reads it
    return page


def _frame_of(page):
    frame = object.__new__(FrameDispatcher)
    frame.page = page
    return frame


@pytest.mark.parametrize("how", ["announce", "release"])
def test_a_wait_for_timeout_wakes_when_its_page_is_over_and_raises_target_closed(how):
    page = _bare_page()
    frame = _frame_of(page)
    about_to_wait = threading.Event()
    thread, outcome = _run_in_a_thread(lambda: frame.op_wait_for_timeout({"waitTimeout": LONG_WAIT_MS}), about_to_wait)
    assert about_to_wait.wait(BOUND_S), "the waiter never started"
    if how == "release":
        page.released()                    # the page left the registry (its context was disposed)
    else:
        page._over.set()                   # what `announce_closed` does, under its lock, for the four ways a page ends
    thread.join(BOUND_S)
    assert not thread.is_alive(), "waitForTimeout kept sleeping after its page was over"
    assert isinstance(outcome.get("raised"), TargetClosedError), "waitForTimeout of a closed page ended with %r" % (outcome,)


def test_a_wait_for_timeout_ends_when_the_connection_does_and_its_page_is_never_announced_closed():
    """A browser that dies, or a `stop` with the browser still open, announces no page closed: the end of the connection ends the wait."""
    page = _bare_page()
    frame = _frame_of(page)
    about_to_wait = threading.Event()
    thread, outcome = _run_in_a_thread(lambda: frame.op_wait_for_timeout({"waitTimeout": LONG_WAIT_MS}), about_to_wait)
    assert page.conn.listening.wait(BOUND_S), "the wait does not listen for the end of the connection"
    page.conn.end()
    thread.join(BOUND_S)
    assert not thread.is_alive(), "waitForTimeout kept sleeping after its connection ended"
    assert isinstance(outcome.get("raised"), TargetClosedError), "waitForTimeout of a dead connection ended with %r" % (outcome,)
    assert not page.conn.listeners, "the wait left its listener on the connection"


def test_a_wait_for_timeout_on_a_page_that_stays_open_still_waits_its_time_and_returns():
    page = _bare_page()
    frame = _frame_of(page)
    assert frame.op_wait_for_timeout({"waitTimeout": 20}) is None, "a short wait on an open page did not return None"
    assert not page._over.is_set()


class _FakeServer:
    def __init__(self):
        self.sent = []
        self._tree_lock = threading.RLock()

    def _names_a_gone_object(self, _params):
        return False

    def send_up(self, message):
        self.sent.append(message)

    def unregister(self, _obj):
        pass

    def descendants_of(self, _obj):
        return []


def _closable_page():
    """A page with the close path of `announce_closed` wired (as the page tests of the close wire it), so the close itself runs."""
    page = _bare_page()
    page.server = _FakeServer()
    page.guid = "page@test"
    page.parent = None
    page.session = "S1"
    page._close_lock = threading.RLock()
    page._ended = threading.Event()
    page._announced_closed = False
    page.disposed = False
    page._detach_listeners = lambda: None
    page.lifecycle = types.SimpleNamespace(judge=lambda: None)
    page.context = types.SimpleNamespace(browser=types.SimpleNamespace(conn=page.conn, _page_over=lambda _page: None))
    return page


def test_the_page_says_it_is_over_the_same_way_whichever_way_it_ends():
    """`announce_closed` is the one place that knows a page ended (its docstring lists the four ways in): the waits that hang on the page end
    when it runs, whatever its text says."""
    page = _closable_page()
    assert page._over is page._over and not page._over.is_set(), "a page has no Event for its end, or a new one at every read"
    frame = _frame_of(page)
    about_to_wait = threading.Event()
    thread, outcome = _run_in_a_thread(lambda: frame.op_wait_for_timeout({"waitTimeout": LONG_WAIT_MS}), about_to_wait)
    assert about_to_wait.wait(BOUND_S), "the waiter never started"
    page.announce_closed()
    thread.join(BOUND_S)
    assert not thread.is_alive(), "a wait in flight kept sleeping after announce_closed ran"
    assert isinstance(outcome.get("raised"), TargetClosedError), "the wait of a page that announced its close ended with %r" % (outcome,)
    assert page._over.is_set(), "announce_closed ran and the page does not say it is over"
    assert any(m.get("method") == "close" for m in page.server.sent), "announce_closed did not run to its close event: %r" % page.server.sent


def _bare_artifact():
    artifact = object.__new__(ArtifactDispatcher)
    artifact.server = types.SimpleNamespace(artifacts_changed=threading.Condition())
    artifact.finished = False
    artifact._decided = []
    artifact.error = None
    artifact.disposed = False
    return artifact


def test_artifact_failure_ends_with_its_target_instead_of_waiting_for_ever():
    artifact = _bare_artifact()
    about_to_wait = threading.Event()
    thread, outcome = _run_in_a_thread(lambda: artifact.op_failure({}), about_to_wait)
    assert about_to_wait.wait(BOUND_S), "the waiter never started"
    artifact.disposed = True               # the page, the context or the browser went
    thread.join(BOUND_S)
    assert not thread.is_alive(), "Artifact.failure kept waiting for a download of a target that was gone"
    assert isinstance(outcome.get("raised"), ProtocolException) and "has been closed" in str(outcome["raised"]), \
        "Artifact.failure of a gone target ended with %r" % (outcome,)


@pytest.mark.parametrize("command", ["op_path_after_finished", "op_save_as", "op_save_as_stream"])
def test_a_download_that_failed_raises_its_error_where_its_file_is_asked_for(command, tmp_path):
    artifact = _bare_artifact()
    artifact.report_finished("canceled")
    with pytest.raises(ProtocolException) as raised:
        getattr(artifact, command)({"path": str(tmp_path / "file")})
    assert str(raised.value) == "canceled"


def test_artifact_failure_still_answers_the_error_of_a_download_that_failed():
    """The failure of a download is an ANSWER of `failure`, not an error of it: the other waits raise it, this one returns it."""
    artifact = _bare_artifact()
    artifact.report_finished("canceled")
    assert artifact.op_failure({}) == {"value": "canceled"}, "failure answered %r" % artifact.op_failure({})
    ok = _bare_artifact()
    ok.report_finished(None)
    assert ok.op_failure({}) == {"value": None}, "failure of a download that succeeded answered %r" % ok.op_failure({})
