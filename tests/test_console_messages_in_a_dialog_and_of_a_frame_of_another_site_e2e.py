"""``console_messages()`` and ``page_errors()`` answer while a dialog is open, and hold what a frame of another site wrote before the client listened.

The agents of a frame of another site are born when the client needs them, so what its documents logged earlier is what Firefox kept: ``console_messages()`` and ``page_errors()`` ask the
engine for it before they read. The channel of the page's process is paused while a dialog is open, so there is nothing to ask it then: a handler of ``page.on("dialog")`` that reads the
messages is the one who closes the dialog, and it must be answered at once.

The first test opens a page that logged one line, lets it call ``confirm()``, reads the messages inside the handler, and then accepts. The read has two possible durations, at once or the
deadline of the command (30 s, ``consoleMessages`` carries no timeout of the client), and half of the deadline tells them apart on any runner.

The second test serves A with an iframe of B (another site, so another content process). B logs a line, throws an error and only then tells the top page that it is done; the client never
listens to the console and never talks to the frame before it reads. Both lines must be in what ``console_messages()`` and ``page_errors()`` return. That the frame is of another process is
proved after the read, from inside the pages.

Red on a wrapper that asks the engine with a dialog open, and on an engine or wrapper that does not say what a document logged before its agents listened.
"""
from __future__ import annotations

import time

import pytest

from _evidence_on_failure import FailureEvidence
from _fission_frames import Sites, assert_other_process, launch, new_page, wait_for

pytestmark = pytest.mark.e2e

#: A read inside a dialog ends at once or at the deadline of the command (30 s): half of it tells the two apart.
AT_ONCE_S = 15
#: How long the page may take to open its dialog and have it answered, or the frame to say that it is done (the condition of a wait).
DEADLINE_S = 60

DIALOG_PAGE = "<!doctype html><body><script>console.log('before');</script>"
#: ``confirm()`` in a task of its own, so the call that asks for it has answered before the dialog opens.
ASK = "() => { setTimeout(() => { window.__answered = confirm('go on?'); }, 0); }"

TOP_PAGE = ("<!doctype html><body><script>addEventListener('message', e => { if (e.data === 'b-done') window.__b = true; });</script>"
            "<iframe src=\"%s\"></iframe>")
#: Three scripts, so the error of the second stops nothing: the frame says it is done after both lines were logged.
FRAME_PAGE = ("<!doctype html><body><script>console.log('b-wrote');</script>"
              "<script>throw new Error('b-threw');</script>"
              "<script>parent.postMessage('b-done', '*');</script>")


@pytest.mark.wall_clock     # its verdict reads how long a call took
def test_console_messages_answers_while_a_dialog_is_open(firefox_binary):
    with FailureEvidence("console-messages-while-a-dialog-is-open") as evidence:
        evidence.arm()
        with Sites() as sites:
            sites.route("A", "/page", DIALOG_PAGE)
            with launch(firefox_binary) as browser:
                _, page = new_page(browser)
                read = {}

                def answer(dialog):
                    started = time.monotonic()
                    try:
                        read["texts"] = [message.text for message in page.console_messages()]
                    finally:
                        read["seconds"] = time.monotonic() - started
                        dialog.accept()

                page.on("dialog", answer)
                page.goto(sites.url("A", "/page"))
                page.evaluate(ASK)
                assert wait_for(page, lambda: "seconds" in read, DEADLINE_S), "the page's confirm() did not reach the handler within %s s" % DEADLINE_S
                assert read["seconds"] < AT_ONCE_S, "console_messages() inside the dialog took %.1f s: it waited for a process whose channel is paused" % read["seconds"]
                assert "before" in read.get("texts", []), "console_messages() inside the dialog gave %r, without the line the page logged before it" % (read.get("texts"),)
                page.wait_for_function("() => window.__answered === true", timeout=30000)


def test_what_a_frame_of_another_site_wrote_before_anybody_listened_is_in_the_messages(firefox_binary):
    with FailureEvidence("messages-of-a-frame-of-another-site") as evidence:
        evidence.arm()
        with Sites() as sites:
            frame_url = sites.url("B", "/b")
            sites.route("A", "/page", TOP_PAGE % frame_url)
            sites.route("B", "/b", FRAME_PAGE)
            with launch(firefox_binary) as browser:
                _, page = new_page(browser)
                page.goto(sites.url("A", "/page"))
                assert wait_for(page, lambda: page.evaluate("() => !!window.__b"), DEADLINE_S), "the frame of site B did not say it was done within %s s" % DEADLINE_S
                texts = [message.text for message in page.console_messages()]
                errors = [error.message for error in page.page_errors()]
                assert "b-wrote" in texts, "console_messages() = %r, without the line of the frame of the other site" % (texts,)
                assert "b-threw" in errors, "page_errors() = %r, without the error of the frame of the other site" % (errors,)
                frame = next(f for f in page.frames if f.url == frame_url)
                assert_other_process(page.main_frame, frame)
