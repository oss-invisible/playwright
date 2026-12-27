"""The error the engine answers to `Page.setInterceptFileChooserDialog` is kept in `conn.handler_errors`, not lost.

The client sends `updateSubscription` with NO reply (`send_no_reply`), so an error of the engine on the command that arms `fileChooser` has no reply to
travel in: the old handler waited for the engine's answer on the worker and raised the error inside the call, to a reply nobody reads. Now the handler
returns once the command is written (`send_async`) and the answer is waited for on a thread of its own, which keeps an error where this repository keeps
what no caller can be told (`handler_errors`, at most 32 entries).

NO BROWSER HERE: `PageDispatcher.op_update_subscription` is called on a stand-in for `self` with a scripted connection. The connection has both ways of
sending, the old (`send`, which raises the engine's error inside the call) and the new (`send_async`, whose handle raises it when waited on, after the test
lets the answer arrive), so the same test runs on the code before and after. Nothing is slept on; each wait has a bound with a name (`GUARD_S`) that only
keeps a hang from lasting and is reported as BLOCKED.

  * the engine refuses the command: red on the old code (`send` raises inside the call, `handler_errors` stays empty: "LOST: ..."), green on the new one;
  * the page is closed or the connection ended while waiting (`TargetClosedError`, `Interrupted`): `handler_errors` stays empty. This case is green on the
    old code too, and rightly: there `handler_errors` was never written by this handler. It holds that the new thread does not start to report the death of
    the page it was arming as an error of the subscription.
"""
from __future__ import annotations

import threading
import types

import pytest

from invisible_core.juggler.connection import Interrupted, ProtocolError, TargetClosedError
from invisible_playwright._juggler import server

pytestmark = pytest.mark.unit

#: Only a guard against a hang (a healthy run needs milliseconds).
GUARD_S = 30
COMMAND = "Page.setInterceptFileChooserDialog"
ENGINE_TEXT = "ERROR: page 7 is already disposed! (the engine's own words)"
SUBSCRIPTION = {"event": "fileChooser", "enabled": True}


class _Starter:
    """The browser's thread starter: it records what it was handed and starts a real thread."""

    def __init__(self):
        self.threads = []
        self.handed = []

    def start(self, **thread_arguments):
        self.handed.append(thread_arguments)
        thread = threading.Thread(daemon=True, **thread_arguments)
        self.threads.append(thread)
        thread.start()


class _Pending:
    """The handle of a command already written: its `wait` returns only when the test lets the engine's answer arrive."""

    def __init__(self, conn):
        self._conn = conn

    def wait(self, timeout=30.0):
        if not self._conn.answer_arrives.wait(GUARD_S):
            self._conn.blocked.append("the engine's answer was never let through")
        raise self._conn.failure()


class _Conn:
    def __init__(self, failure):
        self.failure = failure
        self.handler_errors = []
        self.answer_arrives = threading.Event()
        self.blocked = []
        self.written = []

    def send(self, method, params=None, session=None, timeout=30.0):
        """The old way: the call waits for the answer and raises the engine's error inside it."""
        self.written.append(method)
        raise self.failure()

    def send_async(self, method, params=None, session=None):
        """The new way: the command is written and the handle comes back at once."""
        self.written.append(method)
        return _Pending(self)


def _stand_in_for_a_page(conn):
    starter = _Starter()
    page = types.SimpleNamespace(conn=conn, session="session-1", context=types.SimpleNamespace(browser=types.SimpleNamespace(thread_starter=starter)),
                                 listened=frozenset(), lifecycle=types.SimpleNamespace(listen=lambda holder, events: None))
    # The thread's body is a method of the new code; the old code has none and never looks for it.
    waiting = getattr(server.PageDispatcher, "_await_file_chooser_subscription", None)
    if waiting is not None:
        page._await_file_chooser_subscription = types.MethodType(waiting, page)
    return page, starter


def _subscribe(conn):
    """The call, then the engine's answer, then the end of the thread made for it: what the call raised (or None) and the starter."""
    page, starter = _stand_in_for_a_page(conn)
    raised = None
    returned_while_unanswered = None
    try:
        server.PageDispatcher.op_update_subscription(page, dict(SUBSCRIPTION))
        returned_while_unanswered = all(thread.is_alive() for thread in starter.threads) and not conn.answer_arrives.is_set()
    except Exception as failure:  # noqa: BLE001 - what the call raised is the evidence
        raised = failure
    finally:
        conn.answer_arrives.set()
        for thread in starter.threads:
            thread.join(GUARD_S)
    stuck = [thread.name for thread in starter.threads if thread.is_alive()]
    assert not stuck, "BLOCKED: the thread that waits for the engine's answer did not end within %d s: %s" % (GUARD_S, stuck)
    assert not conn.blocked, "BLOCKED: %s" % (conn.blocked,)
    return raised, returned_while_unanswered, starter


def test_the_error_of_the_engine_on_the_subscription_is_kept_and_the_call_does_not_wait_for_it():
    conn = _Conn(lambda: ProtocolError("%s: %s" % (COMMAND, ENGINE_TEXT)))
    raised, returned_while_unanswered, starter = _subscribe(conn)
    if raised is not None:
        pytest.fail("LOST: the engine's error went to a reply nobody reads (the client sends updateSubscription with no reply): the call raised %s: %s; "
                    "handler_errors is %r" % (type(raised).__name__, raised, conn.handler_errors), pytrace=False)
    assert conn.written == [COMMAND], "the command was written %r" % (conn.written,)
    assert returned_while_unanswered, (
        "the call did not return while the engine's answer was still to come, or the wait is not on a thread of its own (threads handed to the starter: %r)" % (starter.handed,))
    assert len(conn.handler_errors) == 1, "handler_errors should hold the engine's error once: %r" % (conn.handler_errors,)
    assert conn.handler_errors[0].startswith(COMMAND + ": "), conn.handler_errors
    assert ENGINE_TEXT in conn.handler_errors[0], conn.handler_errors


@pytest.mark.parametrize("failure", [lambda: TargetClosedError("Target page, context or browser has been closed"),
                                     lambda: Interrupted("Page.dialogOpened", {})],
                         ids=["TargetClosedError", "Interrupted"])
def test_a_page_that_closed_while_the_subscription_was_waited_for_leaves_no_error(failure):
    conn = _Conn(failure)
    _subscribe(conn)
    assert conn.handler_errors == [], "the death of the page being armed is not an error of the subscription: %r" % (conn.handler_errors,)
