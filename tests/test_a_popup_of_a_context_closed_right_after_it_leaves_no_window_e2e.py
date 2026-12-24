"""A context closed while its page is opening a popup leaves no window in the browser, as closing the tab of a site does on every Firefox.

Firefox builds a popup on later turns, so its tab can open after ``context.close()`` has closed every page the context had. Nothing closed that window: it stayed, with its content process, until the
browser quit; a popup that opened while the context was still closing became a page of a context that was going away.

Each round opens a context, clicks a button whose handler opens the popup after ``ms`` milliseconds, and closes the context at once, with ``ms`` spread from 0 up so that the popup is built before, during
and after the close. The chrome (Marionette) counts the ``navigator:browser`` windows: at the end they are the ones there were before. The control is in the same test: with a popup open in a context that
stays, the same count is higher.

Red on an engine where a popup that opens after its context ended keeps its window.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from _stock_twin import MARIONETTE_ARGS, Chrome
from _waits import GESTURE_NEVER_EXPIRES
from _window_origin import DEADLINE_S, launch_case, wait_for

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
#: Milliseconds between the click and ``window.open``; 0 is the handler itself.
DELAYS = [0, 1, 2, 4, 6, 8, 12, 16, 24, 32, 48, 64] * 2

WINDOWS_JS = """
let count = 0;
for (const _ of Services.wm.getEnumerator("navigator:browser")) count += 1;
return JSON.stringify({windows: count});
"""

PAGE = """<!doctype html><meta charset=utf-8><title>opener</title><button id=b>open</button>
<script>
document.getElementById('b').addEventListener('click', () => {
  const ms = Number(new URLSearchParams(location.search).get('ms'));
  const open = () => window.open('/popup', '_blank', 'width=300,height=200');
  if (ms) setTimeout(open, ms); else open();
});
</script>"""
POPUP = "<!doctype html><meta charset=utf-8><title>popup</title><body>popup"


def test_a_popup_of_a_context_closed_right_after_it_leaves_no_window(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    prefs = dict(GESTURE_NEVER_EXPIRES, **{"marionette.port": 0})
    with Sites() as sites, launch_case(firefox_binary, CASE, extra_args=MARIONETTE_ARGS, extra_prefs=prefs) as browser:
        sites.route("A", "/opener", PAGE)
        sites.route("A", "/popup", POPUP)
        stays = browser.new_page()
        chrome = Chrome(stays)
        try:
            def windows() -> int:
                return chrome.script(WINDOWS_JS)["windows"]

            before = windows()
            stays.goto(sites.url("A", "/opener?ms=0"))
            with stays.expect_popup() as opened:
                stays.click("#b")
            assert windows() == before + 1, "the count did not see the popup that is open (the control of the count)"
            opened.value.close()
            assert wait_for(stays, lambda: windows() == before, DEADLINE_S), "the popup closed by the client left its window: %d, %d before" % (windows(), before)

            for ms in DELAYS:
                context = browser.new_context()
                page = context.new_page()
                page.goto(sites.url("A", "/opener?ms=%d" % ms))
                page.click("#b")
                context.close()

            # A popup still to come would come within the longest delay: a second of turns of the live page lets it.
            stays.wait_for_timeout(1000)
            wait_for(stays, lambda: windows() == before, DEADLINE_S)
            assert windows() == before, "%d windows are open after %d contexts were closed, %d before them" % (windows(), len(DELAYS), before)
        finally:
            chrome.close()
