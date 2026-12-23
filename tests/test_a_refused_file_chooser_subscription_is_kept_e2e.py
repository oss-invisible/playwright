"""The error the engine answers to the file chooser subscription of a page is kept, and the page lives on.

The client sends ``updateSubscription`` with no reply, so the engine's refusal of ``Page.setInterceptFileChooserDialog``
had nowhere to go and was lost. It is kept in ``handler_errors``. ``tests/test_the_engine_error_of_a_file_chooser_
subscription_is_kept.py`` proves the handler with a scripted connection; here the engine itself refuses the command
(``enabled`` that is not a boolean) on a real page.
"""
from __future__ import annotations

import threading

import pytest

pytestmark = pytest.mark.e2e

#: Only a guard against a hang: the answer of the engine arrives within milliseconds.
GUARD_S = 60


def test_a_refused_subscription_is_kept_and_the_page_answers(firefox_binary, monkeypatch):
    from invisible_core.juggler.connection import Connection
    from invisible_playwright import InvisiblePlaywright
    from invisible_playwright._juggler import server

    real_send = Connection.send_async
    # Absent before the answer was waited at all: then nothing is patched and the assertion on `handler_errors` says it.
    real_await = getattr(server.PageDispatcher, "_await_file_chooser_subscription", None)
    conns = []
    answered = threading.Event()

    def send_async(self, method, params=None, *args, **kwargs):
        if method == "Page.setInterceptFileChooserDialog":
            conns.append(self)
            params = {"enabled": "not a boolean"}
        return real_send(self, method, params, *args, **kwargs)

    def await_subscription(self, pending):
        try:
            real_await(self, pending)
        finally:
            answered.set()

    monkeypatch.setattr(Connection, "send_async", send_async)
    if real_await is not None:
        monkeypatch.setattr(server.PageDispatcher, "_await_file_chooser_subscription", await_subscription)
    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, seed=1) as browser:
        page = browser.new_page()
        page.on("filechooser", lambda chooser: None)
        # The subscription has no reply: a call that has one, made after it, says the server has taken it.
        page.evaluate("1")
        if real_await is not None:
            assert answered.wait(GUARD_S), "BLOCKED: the engine never answered the subscription"
        kept = list(conns[0].handler_errors) if conns else []
        assert page.evaluate("1 + 1") == 2
    assert conns, "the subscription never reached the engine"
    assert [e for e in kept if "setInterceptFileChooserDialog" in e], f"the refusal was lost: {kept}"
