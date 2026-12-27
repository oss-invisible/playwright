"""The ``url`` of a popup at the ``page`` event reads as on stock Playwright with its Firefox, whatever the popup was opened for.

A popup of a download reads the empty string there: it only ever held the initial ``about:blank``, and ours said that one
to the client. The popups that do stay on ``about:blank`` are in the same table, so that none of them changes with it.
"""
from __future__ import annotations

from typing import Any, Dict

import _reference_profile
import pytest
from _fission_frames import Sites
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client
from _waits import GESTURE_NEVER_EXPIRES, wait_until

pytestmark = pytest.mark.e2e

#: The ways a popup is opened, by the element clicked.
KINDS = ("document", "open", "blank", "download", "nothing")

MAIN = ("<!doctype html><title>main</title><a id='document' target='_blank' href='/doc'>a</a>"
        "<button id='open' onclick='window.open()'>b</button><button id='blank' onclick='window.open(\"about:blank\")'>c</button>"
        "<a id='download' target='_blank' href='/file'>d</a><a id='nothing' target='_blank' href='/nothing'>e</a>")


def test_the_url_of_a_popup_at_the_page_event_is_stocks(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with Sites() as sites:
        sites.route("A", "/main", MAIN)
        sites.route("A", "/doc", "<!doctype html><title>doc</title>")
        sites.route("A", "/file", "bytes", ctype="application/octet-stream",
                    headers=[("Content-Disposition", "attachment; filename=f.bin")])
        sites.route("A", "/nothing", "", status=204)

        def measure(context) -> Dict[str, Any]:
            page = context.new_page()
            page.goto(sites.url("A", "/main"), wait_until="load", timeout=30000)
            seen: list = []
            context.on("page", lambda popup: seen.append((popup, popup.url)))
            record = {}
            for kind in KINDS:
                before = len(seen)
                page.click("#" + kind)
                if not wait_until(lambda before=before: len(seen) > before, 20, lambda: page.wait_for_timeout(100)):
                    record[kind] = "no page event"
                    continue
                popup, at_event = seen[before]
                page.evaluate("1")     # the events the engine sent before this round trip are handled
                record[kind] = (at_event, popup.url)
            return record

        def stock() -> Dict[str, Any]:
            with stock_client()() as playwright:
                browser = playwright.firefox.launch(headless=True, firefox_user_prefs=_reference_profile.prefs(GESTURE_NEVER_EXPIRES))
                try:
                    return measure(browser.new_context())
                finally:
                    browser.close()

        theirs = in_a_thread_of_its_own(stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False,
                                  extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
            ours = measure(browser.new_context())

    record = "\n  stock %r\n  ours  %r" % (theirs, ours)
    print("POPUPURL" + record)
    assert theirs["download"] != "no page event" and theirs["download"][0] == "", "the control: stock reads an empty url" + record
    assert ours == theirs, "a popup reads another url than stock's" + record
