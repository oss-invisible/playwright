"""A place is never held while something is waited for (F429, R1), also when the wait is the core's: `new_context(proxy=...)` measures the
exit of that proxy between two commands of the call.

`newContext` is in the engine order, so the reader takes its place when the engine answers the command the call wrote last, and the core's
`about_to_wait`, said before the measurement, is what gives it up. A place of the browser holds back the messages that END the browser (the
lanes of a `close` and of a `__dispose__` are the object's own), not the replies of its pages: the first case watches the rule as the
suite's guard judges it (`_place_watch.py`) with a page's message going out meanwhile, the second what a client would have seen."""
from __future__ import annotations

import contextlib
import threading

import pytest

import _lab_egress
from invisible_core import _geo
from invisible_playwright._juggler.server import BrowserDispatcher
from test_a_route_answer_leaves_in_the_order_of_the_engine import Session, reply_to
from test_evaluate_replies_keep_the_order_of_the_browser import BOUND_S

pytestmark = pytest.mark.unit

PROXY = {"server": "socks5://192.0.2.3:1080"}


@contextlib.contextmanager
def _a_context_being_measured(monkeypatch, tmp_path):
    """`(session, browser, measured)`: `newContext` with a proxy of its own is inside the measurement of the exit, which ends (`measured`)
    only after the block."""
    _lab_egress.use_the_lab_database(monkeypatch, tmp_path)
    measuring, release, measured = threading.Event(), threading.Event(), threading.Event()

    def measure_exit(proxy=None, stun_servers=(), **more):
        measuring.set()
        release.wait(3 * BOUND_S)
        measured.set()
        return _lab_egress.an_exit()

    monkeypatch.setattr(_geo, "measure_exit", measure_exit)
    session = Session()
    try:
        session.pool.open()

        def enable() -> None:
            command = session.engine.next()
            assert command["method"] == "Browser.enable"
            session.engine.answer({"id": command["id"], "result": {}})

        threading.Thread(target=enable, daemon=True).start()
        browser = BrowserDispatcher(session.server, None, session.engine.connection, "151.0")
        browser.geo_seed = 20261226
        session.send(1, browser.guid, "newContext", {"proxy": PROXY})
        born = session.engine.next()
        assert born["method"] == "Browser.createBrowserContext"
        session.engine.answer({"id": born["id"], "result": {"browserContextId": "CTX"}})
        scripts = session.engine.next()
        assert scripts["method"] == "Browser.setInitScripts"
        session.engine.answer({"id": scripts["id"], "result": {}})
        assert measuring.wait(BOUND_S), "the exit of the proxy was never measured"
        yield session, browser, measured
    finally:
        release.set()
        session.end()


def test_the_reply_of_another_message_leaves_while_the_exit_of_a_context_is_measured(monkeypatch, tmp_path):
    with _a_context_being_measured(monkeypatch, tmp_path) as (session, _browser, measured):
        route = session.route()
        session.send(2, route, "continue", {})
        resume = session.engine.next()
        assert resume["method"] == "Network.resumeInterceptedRequest"
        session.engine.answer({"id": resume["id"], "result": {}})
        session.until(reply_to(2))
        assert not measured.is_set(), "the reply of the route waited for the measurement of the exit"


def test_the_close_of_the_browser_is_answered_while_the_exit_of_a_context_is_measured(monkeypatch, tmp_path):
    with _a_context_being_measured(monkeypatch, tmp_path) as (session, browser, measured):
        session.send(2, browser.guid, "close", {})
        session.until(reply_to(2))
        assert not measured.is_set(), "the close of the browser waited for the measurement of the exit"
