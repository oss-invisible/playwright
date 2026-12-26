"""A popup whose inline script opens a prompt is announced, with the context's scripts already run in it.

Such a popup answers no command until the prompt is closed, and only a client that has been told of the page can close it: a server
that asks the popup for anything before announcing it waits for ever (the official suite's `dialog event should work with inline
script tag` failed now and then on it, when the prompt opened before the command arrived).

The order of the two is forced, not timed: the first command toward the popup's session is held until the engine has said
`Page.dialogOpened` for it. A server that sends none before announcing the page is not touched by the hold.
"""
from __future__ import annotations

import threading

import pytest

from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e

OPENER = "<!doctype html><title>o</title><button onclick=\"window.open('popup.html')\">open</button>"
#: The first inline script of the popup: what the context's scripts left before it ran, then the prompt.
POPUP = ("<!doctype html><title>p</title><script>window.__seen = JSON.stringify(window.__o || []);"
         "window.__answer = %s; window.__after = true;</script>")


def _hold_the_first_command_until_the_prompt_is_open(monkeypatch):
    """Returns the sessions of the popups and those of them whose prompt was said to be open."""
    from invisible_core.juggler.connection import Connection

    popups, prompted, changed = set(), set(), threading.Condition()
    original_dispatch, original_send = Connection.dispatch_event, Connection.send_placed

    def dispatch_event(self, method, params, session):
        with changed:
            if method == "Browser.attachedToTarget" and params["targetInfo"].get("openerId"):
                popups.add(params["sessionId"])
            if method == "Page.dialogOpened":
                prompted.add(session)
            changed.notify_all()
        return original_dispatch(self, method, params, session)

    def send_placed(self, method, params=None, session=None, timeout=30.0, **more):
        with changed:
            if session in popups:
                # The bound only keeps a broken engine from hanging the test: the assertions below say what happened.
                changed.wait_for(lambda: session in prompted, 60)
        return original_send(self, method, params, session, timeout, **more)

    monkeypatch.setattr(Connection, "dispatch_event", dispatch_event)
    monkeypatch.setattr(Connection, "send_placed", send_placed)
    return popups, prompted


@pytest.mark.parametrize("call, answer, expected", [
    pytest.param("alert('hello')", None, None, id="alert"),
    pytest.param("prompt('question', 'default')", "typed", "typed", id="prompt"),
])
def test_a_popup_whose_script_opens_a_prompt_is_announced(firefox_binary, tmp_path, monkeypatch, call, answer, expected):
    from invisible_playwright import InvisiblePlaywright

    (tmp_path / "opener.html").write_text(OPENER, encoding="utf-8")
    (tmp_path / "popup.html").write_text(POPUP % call, encoding="utf-8")
    popups, prompted = _hold_the_first_command_until_the_prompt_is_open(monkeypatch)
    with InvisiblePlaywright(seed=4261, binary_path=firefox_binary, headless=True,
                             extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        context = browser.new_context()
        context.add_init_script("(window.__o = window.__o || []).push('first');")
        context.add_init_script("(window.__o = window.__o || []).push('second');")
        dialogs = []

        def on_dialog(dialog):
            dialogs.append(dialog.type)
            dialog.accept(answer) if answer is not None else dialog.accept()

        context.on("dialog", on_dialog)
        opener = context.new_page()
        opener.goto((tmp_path / "opener.html").as_uri(), wait_until="load")
        with opener.expect_popup(timeout=30_000) as info:
            opener.click("button")
        popup = info.value
        popup.wait_for_function("window.__after === true", timeout=30_000)

        assert popups and popups == prompted, "the prompt of the popup was never opened: the test measured nothing"
        assert dialogs == ["alert" if answer is None else "prompt"]
        assert popup.evaluate("window.__answer") == expected
        assert popup.evaluate("JSON.parse(window.__seen)") == ["first", "second"]
