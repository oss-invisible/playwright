"""What a script reads from a document with its first command, whatever the document: just committed, reached over a navigation or back from the cache,
in a frame of its own site or of another one, in a popup, or gone with its frame.

The client keeps worlds of its own in every frame, apart from the page's: the one its queries run in and the one the caller's ``evaluate`` runs in.
Every test below is something a script does that needs one of them at a moment where the client may not hold it yet. A record of what a script
sees today, written ahead of a change in when those worlds are born, and the change keeps each value.

Every test builds one dictionary of what it saw and compares it whole, so a red names every value that moved at once. Order comes from events
(a response the server holds, an event of the page), never from a pause.
"""
from __future__ import annotations

import asyncio
import threading
from typing import Any, Awaitable, Callable, Dict

import pytest

from _fission_frames import Sites
from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e

#: The launch's own language and zone: what every document below reads, and what a script reads with ``evaluate``.
LOCALE, ZONE = "de-DE", "Europe/Berlin"
ZONE_READ = """() => [Intl.DateTimeFormat().resolvedOptions().timeZone, new Date(2024, 0, 15).getTimezoneOffset(), navigator.language]"""

ATTACH = """([url, id]) => new Promise(done => {
  const frame = document.createElement('iframe');
  frame.id = id;
  frame.onload = () => done();
  frame.src = url;
  document.body.appendChild(frame);
})"""

#: A page that says how it was shown: ``false`` for a new load, ``true`` for a return from the back-forward cache.
SHOWN = ("<!doctype html><title>shown</title><script>window.shown = []; addEventListener('pageshow', e => window.shown.push(e.persisted));</script>"
         "<p id=p>shown</p>")

OPENER = """<!doctype html><title>opener</title>
<button id=open onclick="window.open('/doc?k=pop')">open</button>
<button id=again onclick="window.open('/doc?k=again')">again</button>
<button id=blank onclick="window.open()">blank</button>"""

SHADOW = """<!doctype html><title>shadow</title><div id=host></div><p id=log>untouched</p><script>
const root = document.getElementById('host').attachShadow({mode: 'closed'});
root.innerHTML = '<button id=in>inside</button>';
root.querySelector('button').onclick = () => { document.getElementById('log').textContent = 'clicked'; };
</script>"""


class _Gates:
    """The answers the server holds: ``arrived(key)`` is set when the request is in, ``released(key)`` lets it be answered."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: Dict[tuple, threading.Event] = {}

    def _event(self, which: str, key: str) -> threading.Event:
        with self._lock:
            return self._events.setdefault((which, key), threading.Event())

    def arrived(self, key: str) -> threading.Event:
        return self._event("arrived", key)

    def released(self, key: str) -> threading.Event:
        return self._event("released", key)

    def held(self, key: str, body: str) -> Callable[[Any], str]:
        def answer(request: Any) -> str:
            self.arrived(key).set()
            self.released(key).wait(60)
            return body

        return answer


def _doc(name: str) -> str:
    return "<!doctype html><title>%s</title><body><p id=p>%s</p></body>" % (name, name)


@pytest.fixture(scope="module")
def gates() -> _Gates:
    return _Gates()


@pytest.fixture(scope="module")
def sites(gates):
    with Sites() as served:
        served.route("A", "/doc", lambda request: _doc("doc " + request.query.get("k", [""])[0]))
        served.route("A", "/slow", "<!doctype html><title>slow</title><body><p id=early>early</p><script src='/held.js'></script><p id=late>late</p>")
        served.route("A", "/held.js", gates.held("slow", ""), ctype="text/javascript")
        served.route("A", "/next", gates.held("next", "<!doctype html><title>next</title><p id=next>next</p><script>window.ready = 'yes';</script>"))
        served.route("A", "/shown", SHOWN, headers=[("Cache-Control", "max-age=600")])
        served.route("A", "/opener", OPENER)
        served.route("A", "/shadow", SHADOW)
        served.route("A", "/child", _doc("same site"))
        served.route("B", "/child", _doc("other site"))
        yield served


@pytest.fixture(scope="module")
def session(firefox_binary):
    """One browser for the module, with the loop its async client runs on."""
    from invisible_playwright.async_api import InvisiblePlaywright

    loop = asyncio.new_event_loop()
    manager = InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, locale=LOCALE, timezone=ZONE,
                                  extra_prefs=GESTURE_NEVER_EXPIRES)
    browser = loop.run_until_complete(manager.__aenter__())
    try:
        yield loop, browser
    finally:
        loop.run_until_complete(manager.__aexit__(None, None, None))
        loop.close()


def _drive(session: Any, body: Callable[[Any, Any], Awaitable[Any]], **context_kwargs: Any) -> Any:
    """``body(context, page)`` in a context of its own."""
    loop, browser = session

    async def go() -> Any:
        context = await browser.new_context(**context_kwargs)
        context.set_default_timeout(30000)
        context.set_default_navigation_timeout(30000)
        try:
            return await body(context, await context.new_page())
        finally:
            await context.close()

    return loop.run_until_complete(go())


async def _outcome(call: Awaitable[Any]) -> Any:
    """What a call answered: its value, or the kind of its error, and whether the error says the frame left."""
    from invisible_playwright.async_api import Error, TimeoutError

    try:
        return await call
    except TimeoutError:
        return "TimeoutError"
    except Error as exc:
        return "Error: detached" if "detached" in str(exc).lower() else "Error"


async def _arrival(gates: _Gates, key: str) -> None:
    assert await asyncio.get_running_loop().run_in_executor(None, gates.arrived(key).wait, 30), "the request %r never arrived" % key


async def _attach(page: Any, url: str, name: str) -> Any:
    """An iframe at ``url`` in ``page``, once the client has heard it navigate there."""
    async with page.expect_event("framenavigated", predicate=lambda frame: frame.url == url):
        await page.evaluate(ATTACH, [url, name])
    return next(frame for frame in page.frames if frame.url == url)


async def _remove(page: Any, frame: Any, name: str) -> None:
    async with page.expect_event("framedetached", predicate=lambda gone: gone == frame):
        await page.evaluate("name => document.getElementById(name).remove()", name)


def test_the_first_commands_on_a_document_that_is_still_loading(session, sites, gates):
    async def body(context, page):
        await page.add_init_script("window.fromInit = 'ran'")
        await page.goto(sites.url("A", "/slow"), wait_until="commit")
        seen = {"init script": await page.evaluate("window.fromInit"), "state": await page.evaluate("document.readyState")}
        early = await page.wait_for_selector("#early", state="attached")
        kept = await page.evaluate_handle("({a: 7})")
        seen["element"] = await early.inner_text()
        seen["locator"] = await page.locator("#early").inner_text()
        await _arrival(gates, "slow")
        gates.released("slow").set()
        await page.wait_for_load_state("load")
        seen["after the load"] = [await page.evaluate("o => o.a", kept), await kept.json_value(), await early.evaluate("e => e.id"),
                                  await page.locator("#late").inner_text()]
        return seen

    assert _drive(session, body) == {"init script": "ran", "state": "loading", "element": "early", "locator": "early",
                                     "after the load": [7, {"a": 7}, "early", "late"]}


def test_waits_started_on_one_document_find_what_they_wait_for_on_the_next(session, sites, gates):
    async def body(context, page):
        await page.goto(sites.url("A", "/doc") + "?k=first")
        selector = asyncio.ensure_future(page.wait_for_selector("#next"))
        locator = asyncio.ensure_future(page.locator("#next").wait_for())
        predicate = asyncio.ensure_future(page.wait_for_function("window.ready"))
        await page.evaluate("url => { location.href = url; }", sites.url("A", "/next"))
        await _arrival(gates, "next")
        gates.released("next").set()
        element = await selector
        await locator
        ready = await predicate
        return {"selector": await element.inner_text(), "function": await ready.json_value(), "evaluate": await page.evaluate("window.ready"),
                "title": await page.title()}

    assert _drive(session, body) == {"selector": "next", "function": "yes", "evaluate": "yes", "title": "next"}


def test_a_handle_of_a_document_that_has_gone_is_refused_and_the_new_one_answers(session, sites):
    async def body(context, page):
        await page.goto(sites.url("A", "/doc") + "?k=old")
        element = await page.query_selector("#p")
        value = await page.evaluate_handle("({a: 1})")
        await page.goto(sites.url("A", "/doc") + "?k=new")
        seen = {
            "element.inner_text": await _outcome(element.inner_text()),
            "element.evaluate": await _outcome(element.evaluate("e => e.textContent")),
            "value.json_value": await _outcome(value.json_value()),
            "value.evaluate": await _outcome(value.evaluate("o => o.a")),
            "page.evaluate(value)": await _outcome(page.evaluate("o => o.a", value)),
        }
        await element.dispose()
        await value.dispose()
        seen["after"] = [await page.locator("#p").inner_text(), await page.evaluate("document.title")]
        return seen

    assert _drive(session, body) == {"element.inner_text": "Error", "element.evaluate": "Error", "value.json_value": "Error", "value.evaluate": "Error",
                                     "page.evaluate(value)": "Error", "after": ["doc new", "doc new"]}


def test_the_first_command_on_a_frame_of_the_same_site_and_of_another(session, sites):
    async def body(context, page):
        await page.goto(sites.url("A", "/doc") + "?k=top")
        seen = {}
        for name, site in (("same", "A"), ("other", "B")):
            frame = await _attach(page, sites.url(site, "/child") + "?k=%s-eval" % name, name + "-eval")
            seen[name + " evaluate first"] = [await frame.evaluate("location.hostname"), await frame.locator("#p").inner_text()]
            queried = await _attach(page, sites.url(site, "/child") + "?k=%s-query" % name, name + "-query")
            element = await queried.query_selector("#p")
            seen[name + " query first"] = [await element.evaluate("e => e.textContent"), await queried.eval_on_selector("#p", "e => e.id"),
                                          await (await queried.frame_element()).get_attribute("id")]
            await _attach(page, sites.url(site, "/child") + "?k=%s-locator" % name, name + "-locator")
            seen[name + " frame_locator first"] = await page.frame_locator("#%s-locator" % name).locator("#p").inner_text()
        return seen

    assert _drive(session, body) == {
        "same evaluate first": ["127.0.0.1", "same site"],
        "same query first": ["same site", "p", "same-query"],
        "same frame_locator first": "same site",
        "other evaluate first": ["localhost", "other site"],
        "other query first": ["other site", "p", "other-query"],
        "other frame_locator first": "other site",
    }


def test_a_return_from_the_cache_answers_the_next_command(session, sites):
    async def body(context, page):
        await page.goto(sites.url("A", "/shown"))
        await page.goto(sites.url("A", "/doc") + "?k=away")
        await page.go_back()
        seen = {"first evaluate": await page.evaluate("window.shown"), "then a query": await page.locator("#p").inner_text()}
        kept = await page.evaluate_handle("({a: 3})")
        await page.go_forward()
        seen["forward"] = await page.locator("#p").inner_text()
        await page.go_back()
        seen["back again"] = [await page.locator("#p").inner_text(), await page.evaluate("window.shown"), await _outcome(kept.evaluate("o => o.a"))]
        return seen

    # The object was made in the restored document, which is left and restored once more: it comes back with the document.
    assert _drive(session, body) == {"first evaluate": [False, True], "then a query": "shown", "forward": "doc away",
                                     "back again": ["shown", [False, True, True], 3]}


def test_bindings_and_init_scripts_are_there_for_the_first_evaluate(session, sites):
    async def body(context, page):
        await page.expose_function("add", lambda a, b: a + b)
        await context.expose_binding("whoami", lambda source: "me")
        await page.add_init_script("window.fromInit = (window.fromInit || 0) + 1")
        read = "async () => [window.fromInit, await add(2, 3), await whoami()]"
        seen = {}
        await page.goto(sites.url("A", "/doc") + "?k=one")
        seen["first document"] = await page.evaluate(read)
        seen["query"] = await page.locator("#p").inner_text()
        await page.goto(sites.url("A", "/doc") + "?k=two")
        seen["second document"] = await page.evaluate(read)
        await page.expose_function("twice", lambda x: x * 2)
        seen["exposed after the load"] = await page.evaluate("twice(21)")
        frame = await _attach(page, sites.url("B", "/child") + "?k=bound", "bound")
        seen["frame of another site"] = await frame.evaluate(read)
        return seen

    assert _drive(session, body) == {"first document": [1, 5, "me"], "query": "doc one", "second document": [1, 5, "me"],
                                     "exposed after the load": 42, "frame of another site": [1, 5, "me"]}


def test_a_popup_and_a_blank_page_answer_their_first_command(session, sites):
    async def body(context, page):
        seen = {"new page": await (await context.new_page()).evaluate("location.href")}
        await page.goto(sites.url("A", "/opener"))
        async with page.expect_popup() as opened:
            await page.click("#open")
        popup = await opened.value
        await popup.wait_for_url(lambda url: url.endswith("?k=pop"))
        seen["popup"] = [await popup.evaluate("document.title"), await popup.locator("#p").inner_text(), await popup.evaluate("window.opener !== null")]
        async with page.expect_popup() as opened:
            await page.click("#again")
        seen["popup, a query first"] = await (await opened.value).locator("#p").inner_text()
        async with page.expect_popup() as opened:
            await page.click("#blank")
        blank = await opened.value
        href = await blank.evaluate("location.href")
        await blank.evaluate("() => { document.body.innerHTML = '<p id=p>written</p>'; }")
        seen["blank popup"] = [href, await blank.locator("#p").inner_text()]
        return seen

    assert _drive(session, body) == {"new page": "about:blank", "popup": ["doc pop", "doc pop", True], "popup, a query first": "doc again",
                                     "blank popup": ["about:blank", "written"]}


def test_a_frame_that_left_says_so_at_once(session, sites):
    async def body(context, page):
        await page.goto(sites.url("A", "/doc") + "?k=top")
        seen = {}
        for name, site in (("same", "A"), ("other", "B")):
            # Never used: its first command comes after it has left.
            unused = await _attach(page, sites.url(site, "/child") + "?k=%s-unused" % name, name + "-unused")
            await _remove(page, unused, name + "-unused")
            seen[name + " never used"] = [unused.is_detached(), await _outcome(unused.evaluate("1")), await _outcome(unused.query_selector("#p"))]
            used = await _attach(page, sites.url(site, "/child") + "?k=%s-used" % name, name + "-used")
            await used.locator("#p").inner_text()
            await used.evaluate("1")
            await _remove(page, used, name + "-used")
            seen[name + " used"] = [await _outcome(used.evaluate("1")), await _outcome(used.query_selector("#p"))]
            # A wait and a call that are running when the frame leaves end with an error, at once. It says the frame
            # left where the frame is of the page's process; for another it says what the call in flight was told.
            waited = await _attach(page, sites.url(site, "/child") + "?k=%s-waited" % name, name + "-waited")
            waiting = asyncio.ensure_future(waited.wait_for_selector("#never"))
            running = asyncio.ensure_future(waited.evaluate("new Promise(() => {})"))
            await waited.evaluate("1")
            await _remove(page, waited, name + "-waited")
            left = await _outcome(running)
            ended = await _outcome(waiting)
            seen[name + " waiting"] = [ended if name == "same" else str(ended).startswith("Error"), left.startswith("Error")]
        return seen

    gone = "Error: detached"
    assert _drive(session, body) == {
        "same never used": [True, gone, gone], "same used": [gone, gone], "same waiting": [gone, True],
        "other never used": [True, gone, gone], "other used": [gone, gone], "other waiting": [True, True],
    }


def test_a_query_and_the_callers_evaluate_share_the_elements_of_a_document(session, sites):
    async def body(context, page):
        await page.goto(sites.url("A", "/doc") + "?k=shared")
        kept = await page.evaluate_handle("({a: 7})")
        element = await page.query_selector("#p")
        seen = {
            "element.evaluate": await element.evaluate("e => e.textContent"),
            "page.evaluate(element)": await page.evaluate("e => e.id", element),
            "eval_on_selector": await page.eval_on_selector("#p", "e => e.tagName"),
            "eval_on_selector_all": await page.eval_on_selector_all("p", "all => all.length"),
            "locator.evaluate": await page.locator("#p").evaluate("e => e.textContent"),
        }
        await page.locator("#p").inner_text()
        seen["the handle of before the queries"] = [await page.evaluate("o => o.a", kept), await kept.json_value()]
        return seen

    assert _drive(session, body) == {"element.evaluate": "doc shared", "page.evaluate(element)": "p", "eval_on_selector": "P",
                                     "eval_on_selector_all": 1, "locator.evaluate": "doc shared", "the handle of before the queries": [7, {"a": 7}]}


def test_a_closed_shadow_root_is_read_and_clicked(session, sites):
    async def body(context, page):
        await page.goto(sites.url("A", "/shadow"))
        element = await page.wait_for_selector("#in")
        seen = {"locator": await page.locator("#in").inner_text(), "element": await element.evaluate("e => e.textContent")}
        await page.locator("#in").click()
        seen["clicked"] = await page.locator("#log").inner_text()
        return seen

    assert _drive(session, body) == {"locator": "inside", "element": "inside", "clicked": "clicked"}


def test_every_document_reads_the_zone_and_the_language_of_its_session(session, sites):
    async def body(context, page):
        await page.goto(sites.url("A", "/shown"))
        seen = {"first": await page.evaluate(ZONE_READ), "number": await page.evaluate("(1234.5).toLocaleString()")}
        frame = await _attach(page, sites.url("B", "/child") + "?k=zone", "zone")
        seen["frame of another site"] = await frame.evaluate(ZONE_READ)
        await page.goto(sites.url("A", "/doc") + "?k=away")
        seen["second"] = await page.evaluate(ZONE_READ)
        await page.go_back()
        seen["back"] = [await page.evaluate("window.shown"), await page.evaluate(ZONE_READ)]
        return seen

    read = [ZONE, -60, LOCALE]
    assert _drive(session, body) == {"first": read, "number": "1.234,5", "frame of another site": read, "second": read, "back": [[False, True], read]}


def test_every_document_of_a_context_reads_the_zone_and_the_language_of_the_context(session, sites):
    async def body(context, page):
        await page.goto(sites.url("A", "/doc") + "?k=context")
        seen = {"first": await page.evaluate(ZONE_READ)}
        frame = await _attach(page, sites.url("B", "/child") + "?k=context-zone", "context-zone")
        seen["frame of another site"] = await frame.evaluate(ZONE_READ)
        await page.goto(sites.url("A", "/doc") + "?k=context-second")
        seen["second"] = await page.evaluate(ZONE_READ)
        return seen

    read = ["Africa/Cairo", -120, "fr-FR"]
    assert _drive(session, body, timezone_id="Africa/Cairo", locale="fr-FR") == {"first": read, "frame of another site": read, "second": read}
