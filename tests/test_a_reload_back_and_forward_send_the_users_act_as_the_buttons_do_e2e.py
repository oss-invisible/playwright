"""The client's reload, go_back and go_forward are what the tab's own commands of the retail Firefox are.

Retail Firefox sends ``Sec-Fetch-User: ?1`` for a reload (F5, Ctrl+R, the button) and for Back and Forward (the buttons, Alt and
an arrow): the person asked for the page. The client's three commands left the header out, so a server could tell them from a
person. They are now the functions Firefox itself calls for a tab: the button's reload for a page in front and "Reload Tab" for a
page behind, and the Back and Forward an extension's ``tabs.goBack()`` / ``tabs.goForward()`` call. So a page behind stays behind,
a script that is running is stopped on the way to another origin, and the entry beside is the one reached, also one that a
script left without a click. The page gets nothing more than after the retail's keys: no user activation, before it leaves or
after it arrives, and a window it asks for by itself stays blocked, with the popup blocker as the product leaves it: on.

THE SOURCE OF THE EXPECTATIONS is retail Firefox 162 on Windows and Linux with the same pages and the same steps.

Known-bad input: the three commands as they were: ``history.back()`` run without the user's act and a reload command with no
gesture behind it, so no ``Sec-Fetch-User``; a reload that brings a page behind to the front; a Back that waits for the script.
"""
from __future__ import annotations

import asyncio

import pytest

from _fission_frames import Sites
from _waits import open_by_key

pytestmark = pytest.mark.e2e

#: What the page reads of its own activation, when it arrives and when it leaves.
PAGE = """<!doctype html><title>s</title><script>
const act = () => [navigator.userActivation.isActive, navigator.userActivation.hasBeenActive];
window.arrived = act();
// A window the page asks for by itself, as soon as it arrives: true when it is blocked.
const blocked = () => { const w = window.open('about:blank'); if (w) w.close(); return !w; };
window.early = blocked();
addEventListener('pagehide', () => sessionStorage.setItem('left', JSON.stringify(act())));
</script>"""
NOTHING = [False, False]

#: Writes every ``focus`` and ``blur`` of its window where the next document of the tab reads it.
WATCHER = """<!doctype html><title>s</title><script>
for (const type of ['focus', 'blur'])
  addEventListener(type, e => { if (e.target === window) sessionStorage.setItem('heard', (sessionStorage.getItem('heard') || '') + type + ' '); });
</script>"""

#: Writes the keys and the leaving of the document, in the order the page reads them, across the documents of the tab.
LISTENER = """<!doctype html><title>s</title><script>
for (const type of ['keydown', 'keyup', 'beforeunload'])
  addEventListener(type, () => sessionStorage.setItem('heard', (sessionStorage.getItem('heard') || '') + type + ' '));
</script>"""

#: A page the browser can keep alive for Back and Forward; ``restored`` says whether it was, once it is shown again.
KEPT = """<!doctype html><title>s</title><script>
addEventListener('pagehide', () => { window.restored = undefined; });
addEventListener('pageshow', e => { window.restored = e.persisted; });
</script>"""

#: Holds the page's thread from its next task on; a page that is not stopped writes ``ran`` at the end of the loop.
SPIN = """ms => {
  const channel = new MessageChannel();
  channel.port1.onmessage = () => {
    const end = performance.now() + ms;
    while (performance.now() < end);
    sessionStorage.setItem('ran', '1');
  };
  channel.port2.postMessage(0);
}"""


def _browser(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False)


def _sent(sites):
    """-> (site, path, ``Sec-Fetch-User``) of each request for a document, in the order of arrival."""
    return [(r["site"], r["path"], r["headers"].get("Sec-Fetch-User")) for r in sites.requests if r["path"] != "/favicon.ico"]


def test_the_server_reads_sec_fetch_user_as_in_retail(firefox_binary):
    with Sites() as sites, _browser(firefox_binary) as browser:
        sites.route("A", "/a", PAGE)
        sites.route("A", "/b", PAGE)
        page = browser.new_page()
        page.goto(sites.url("A", "/a"))
        page.goto(sites.url("A", "/b"))
        for command, path in (("reload", "/b"), ("go_back", "/a"), ("go_forward", "/b")):
            del sites.requests[:]
            getattr(page, command)()
            assert _sent(sites) == [("A", path, "?1")], "%s: the server read %r" % (command, _sent(sites))
            read = page.evaluate("[JSON.parse(sessionStorage.getItem('left')), window.arrived, act()]")
            assert read == [NOTHING] * 3, "%s: the page read an activation %r" % (command, read)
            popups = page.evaluate("[window.early, blocked()]")
            assert popups == [True, True], "%s: the page was given a window nobody asked for %r" % (command, popups)
        # The control: from the person's Enter on a button the window is given, so the blocker is one that can say no and yes.
        page.evaluate("() => { const b = document.createElement('button'); b.id = 'o'; b.textContent = 'o';"
                      " b.onclick = () => { window.given = !blocked(); }; document.body.appendChild(b); }")
        open_by_key(page, "#o")
        assert page.evaluate("window.given") is True


def test_a_reload_of_a_page_in_front_without_a_click_is_sent_as_the_users(firefox_binary):
    with Sites() as sites, _browser(firefox_binary) as browser:
        sites.route("A", "/a", PAGE)
        page = browser.new_page()
        page.goto(sites.url("A", "/a"))
        del sites.requests[:]
        page.reload()
        assert _sent(sites) == [("A", "/a", "?1")], "the server read %r" % _sent(sites)


def test_a_page_behind_stays_behind_through_reload_and_back(firefox_binary):
    with Sites() as sites, _browser(firefox_binary) as browser:
        sites.route("A", "/a", WATCHER)
        sites.route("A", "/b", WATCHER)
        behind = browser.new_page()
        behind.goto(sites.url("A", "/a"))
        behind.goto(sites.url("A", "/b"))
        front = browser.new_page()
        front.goto(sites.url("A", "/a"))

        def focused():
            return [p.evaluate("document.hasFocus()") for p in (behind, front)]

        assert focused() == [False, True], "the two pages are not one behind and one in front: %r" % focused()
        for command in ("reload", "go_back"):
            for p in (behind, front):
                p.evaluate("sessionStorage.removeItem('heard')")
            getattr(behind, command)()
            assert focused() == [False, True], "%s: hasFocus of the page behind and of the one in front: %r" % (command, focused())
            heard = [p.evaluate("sessionStorage.getItem('heard')") for p in (behind, front)]
            assert heard == [None, None], "%s: the page behind and the one in front heard %r" % (command, heard)


def test_back_and_forward_reach_the_entry_beside_also_one_a_script_left(firefox_binary):
    with Sites() as sites, _browser(firefox_binary) as browser:
        last = sites.url("A", "/c")
        sites.route("A", "/a", PAGE)
        sites.route("B", "/b", PAGE)
        sites.route("A", "/c", PAGE)
        page = browser.new_page()
        page.goto(sites.url("A", "/a"))
        page.goto(sites.url("B", "/b"))
        # The page goes on by script, with nobody's click: the entry it leaves is one the toolbar's button steps over.
        page.evaluate("url => { location.assign(url); }", last)
        page.wait_for_url(last)
        page.evaluate(SPIN, 4000)
        del sites.requests[:]
        page.go_back()
        assert _sent(sites) == [("B", "/b", "?1")], "go_back: the server read %r" % _sent(sites)
        del sites.requests[:]
        page.go_forward()
        assert _sent(sites) == [("A", "/c", "?1")], "go_forward: the server read %r" % _sent(sites)


def test_back_stops_the_running_script_and_forward_loads_the_page_again(firefox_binary):
    kept = [("Cache-Control", "max-age=0")]
    with Sites() as sites, _browser(firefox_binary) as browser:
        sites.route("A", "/a", KEPT, headers=kept)
        sites.route("B", "/b", KEPT, headers=kept)
        page = browser.new_page()
        page.goto(sites.url("A", "/a"))
        page.goto(sites.url("B", "/b"))
        page.evaluate(SPIN, 4000)
        page.go_back()
        page.go_forward()
        page.wait_for_function("window.restored !== undefined")
        read = page.evaluate("[sessionStorage.getItem('ran'), window.restored]")
        assert read == [None, False], "the script reached its end, the page was the one kept alive: %r" % read


def test_a_key_sent_before_a_reload_or_a_back_is_read_before_the_page_leaves(firefox_binary):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go(sites):
        async with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = await browser.new_page()
            await page.goto(sites.url("A", "/a"))
            await page.goto(sites.url("A", "/b"))
            for command in ("reload", "go_back"):
                await page.evaluate("sessionStorage.removeItem('heard')")
                await page.evaluate(SPIN, 3000)
                press = asyncio.ensure_future(page.keyboard.press("x"))
                # The key has left the client and the page, still busy, has not read it yet.
                await asyncio.sleep(0.4)
                await getattr(page, command)()
                await press
                heard = await page.evaluate("sessionStorage.getItem('heard')")
                assert heard == "keydown keyup beforeunload ", "%s: the pages of the tab read %r" % (command, heard)

    with Sites() as sites:
        sites.route("A", "/a", LISTENER)
        sites.route("A", "/b", LISTENER)
        asyncio.run(go(sites))


def test_a_reload_of_a_page_never_navigated_returns(firefox_binary):
    with _browser(firefox_binary) as browser:
        page = browser.new_page()
        for made in ("never navigated", "after set_content"):
            if made == "after set_content":
                page.set_content("<p>x</p>")
            page.evaluate("() => { window.mark = 1; }")
            page.reload()
            assert page.evaluate("window.mark") is None, "%s: the document is the one from before the reload" % made
