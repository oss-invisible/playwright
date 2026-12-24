"""A context closed while its page is opening a popup leaves no window in the browser, as closing the tab of a site does on every Firefox.

Firefox builds a popup on later turns, so its tab can open after ``context.close()`` has closed every page the context had. Nothing closed that window: it stayed, with its content process, until the
browser quit; a popup that opened while the context was still closing became a page of a context that was going away.

Each round opens a context and clicks a button whose handler, at the next frame, logs a line and calls ``window.open``; the client closes the context as soon as it reads the line. The line leaves the
page before the request for the window, so the browser has that request before it has the close, and every popup is born: the chrome (Marionette) counts the windows that open and waits until the
windows of all the rounds have opened (the page's and the popup's), then until the ``navigator:browser`` windows are again the ones there were before. No round waits a fixed time. The control is in
the same test: with a popup open in a context that stays, the count of windows is higher.

Red on an engine where a popup that opens after its context ended keeps its window.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from _stock_twin import MARIONETTE_ARGS, PRODUCT_FOCUS_PREFS, Chrome
from _waits import GESTURE_NEVER_EXPIRES
from _window_origin import DEADLINE_S, launch_case, wait_for

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
ROUNDS = 24

#: The navigator:browser windows there are, and how many windows opened since COUNT_OPENINGS_JS ran.
WINDOWS_JS = """
let count = 0;
for (const _ of Services.wm.getEnumerator("navigator:browser")) count += 1;
return JSON.stringify({windows: count, opened: Services.prefs.getIntPref("test.windows.opened", 0)});
"""
COUNT_OPENINGS_JS = """
Services.obs.addObserver((subject, topic) => {
  Services.prefs.setIntPref("test.windows.opened", Services.prefs.getIntPref("test.windows.opened", 0) + 1);
}, "domwindowopened");
return JSON.stringify({});
"""

PAGE = """<!doctype html><meta charset=utf-8><title>opener</title><button id=b>open</button>
<script>
document.getElementById('b').addEventListener('click', () => requestAnimationFrame(() => {
  console.log('opening');
  window.open('/popup', '_blank', 'width=300,height=200');
}));
</script>"""
POPUP = "<!doctype html><meta charset=utf-8><title>popup</title><body>popup"


def test_a_popup_of_a_context_closed_right_after_it_leaves_no_window(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    prefs = {**GESTURE_NEVER_EXPIRES, **PRODUCT_FOCUS_PREFS, "marionette.port": 0}
    with Sites() as sites, launch_case(firefox_binary, CASE, extra_args=MARIONETTE_ARGS, extra_prefs=prefs) as browser:
        sites.route("A", "/opener", PAGE)
        sites.route("A", "/popup", POPUP)
        stays = browser.new_page()
        chrome = Chrome(stays)
        try:
            def read() -> dict:
                return chrome.script(WINDOWS_JS)

            before = read()["windows"]
            stays.goto(sites.url("A", "/opener"))
            with stays.expect_popup() as opened:
                stays.click("#b")
            assert read()["windows"] == before + 1, "the count did not see the popup that is open (the control of the count)"
            opened.value.close()
            assert wait_for(stays, lambda: read()["windows"] == before, DEADLINE_S), "the popup closed by the client left its window: %r, %d before" % (read(), before)

            chrome.script(COUNT_OPENINGS_JS)
            for _ in range(ROUNDS):
                context = browser.new_context()
                page = context.new_page()
                page.goto(sites.url("A", "/opener"))
                with page.expect_console_message():
                    page.click("#b")
                context.close()

            assert wait_for(stays, lambda: read()["opened"] >= 2 * ROUNDS, DEADLINE_S), "not every popup was born: %r after %d rounds" % (read(), ROUNDS)
            wait_for(stays, lambda: read()["windows"] == before, DEADLINE_S)
            assert read()["windows"] == before, "%r after %d contexts were closed, %d windows before them" % (read(), ROUNDS, before)
        finally:
            chrome.close()
