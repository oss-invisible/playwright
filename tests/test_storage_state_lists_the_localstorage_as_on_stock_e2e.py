"""`context.storage_state()` lists the localStorage of the origins a context visited, and a saved state is restored, as Playwright's
own Firefox does (F178z).

The same steps run on stock Firefox with stock Playwright and on ours, against the same servers, and the two states are compared. Upstream
reads the main frames of the open pages in place, then opens a page and navigates it to every other visited origin; ours reads those others
in the browser's own process. So, on ours, nothing is asked of a server, and no page hears a `storage` event, while the state is read.

The origins: one written and left, one only visited, one written and emptied, one with IndexedDB and no localStorage, one with a service
worker and a `storage` listener, one written at the top and then framed by another site (whose frame writes its own, partitioned, store),
and the one still open, written a moment before the read.

Then a saved state is restored: from a file into a new context, where a page that reads its localStorage and its cookie as it loads finds
them; and with `set_storage_state` into a context with an open page, which hears the `storage` events that stock's gives.

The last test holds the one fact the engine's reader takes from Firefox without an API for it: where the localStorage of an origin is on
disk (`<profile>/storage/default/<origin>/ls/data.sqlite`). Without it an origin whose store cannot be read would pass for an empty one.
"""
from __future__ import annotations

import contextlib
import http.server
import threading

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

PAGE = "<!DOCTYPE html><title>store</title><body>store</body>"
WORKER = "self.addEventListener('install', () => self.skipWaiting());"

WRITE = "([name, value]) => localStorage.setItem(name, value)"
INDEXED_DB_ONLY = (
    "() => new Promise((done, failed) => { const open = indexedDB.open('db');"
    " open.onupgradeneeded = () => open.result.createObjectStore('s').put('v', 'k');"
    " open.onsuccess = () => { open.result.close(); done(); }; open.onerror = () => failed(open.error); })"
)
FRAMED = (
    "([address]) => new Promise(done => { const frame = document.createElement('iframe'); frame.onload = done;"
    " frame.src = address; document.body.append(frame); })"
)
LISTEN = "() => { window.heard = 0; window.addEventListener('storage', () => window.heard++); }"
WORKER_SEEN = ("async () => [navigator.serviceWorker.controller !== null,"
               " (await navigator.serviceWorker.getRegistrations()).length]")
WITH_A_WORKER = "async () => { await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready; }"


@contextlib.contextmanager
def _origins(*names, page=PAGE):
    """One server, so one origin, per name; `asked` records every request any of them gets."""
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.server.server_port, self.path))
            body, kind = (WORKER, "text/javascript") if self.path == "/sw.js" else (page, "text/html")
            self.send_response(200)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    servers = [LocalServer(("127.0.0.1", 0), Handler) for _ in names]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        # `localhost` is another site than 127.0.0.1: the framed origin is a third party where it is framed.
        yield {name: "http://%s:%d" % ("localhost" if name == "framed" else "127.0.0.1", server.server_port)
               for name, server in zip(names, servers)}, asked
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


def _open_pages(browser, origin):
    """Two tabs of a context of their own, each written a moment before the read."""
    context = browser.new_context()
    for name in ("first", "second"):
        page = context.new_page()
        page.goto(origin[name])
        page.evaluate(WRITE, ["a", name])
        page.evaluate(WRITE, ["b", "2"])
    state = context.storage_state()
    context.close()
    return state


def _every_origin(browser, origin, asked):
    context = browser.new_context()
    other = context.new_page()
    other.goto(origin["left"])
    other.evaluate(WRITE, ["k", "left"])
    other.goto(origin["visited"])
    other.goto(origin["emptied"])
    other.evaluate(WRITE, ["k", "v"])
    other.evaluate("() => localStorage.removeItem('k')")
    other.goto(origin["database"])
    other.evaluate(INDEXED_DB_ONLY)
    other.goto(origin["framed"])
    other.evaluate(WRITE, ["k", "first party"])
    listener = context.new_page()
    listener.goto(origin["worker"])
    listener.evaluate(WITH_A_WORKER)
    listener.evaluate(WRITE, ["k", "worker"])
    listener.evaluate(LISTEN)
    other.goto(origin["open"])
    other.evaluate(FRAMED, [origin["framed"]])
    other.frames[1].evaluate(WRITE, ["k", "partitioned"])
    other.evaluate(WRITE, ["k", "open"])
    before = list(asked)
    state = context.storage_state()
    told = {"state": state, "asked": [request for request in asked if request not in before or asked.count(request) != before.count(request)],
            "heard": listener.evaluate("window.heard"), "pages": len(context.pages)}
    context.close()
    return told


READS_AS_IT_LOADS = "<!DOCTYPE html><title>app</title><script>window.seen = [localStorage.getItem('token'), document.cookie]</script>"
SIGN_IN = "([value]) => { localStorage.setItem('token', value); document.cookie = 'session=' + value + '; max-age=3600'; }"
HEAR = ("() => { sessionStorage.setItem('tab', 'kept'); window.events = []; window.addEventListener('storage',"
        " e => window.events.push([e.key, e.oldValue, e.newValue, e.url])); }")
NOW = "() => [Object.entries({...localStorage}).sort(), Object.entries({...sessionStorage}), document.cookie]"


def _saved_and_reused(browser, origin, asked, path):
    context = browser.new_context()
    page = context.new_page()
    for name in ("app", "other"):
        page.goto(origin[name])
        page.evaluate(SIGN_IN, [name])
    context.storage_state(path=path)
    context.close()
    before = len(asked)
    context = browser.new_context(storage_state=path)
    told = {"asked": asked[before:], "pages": len(context.pages), "listed": _values(context.storage_state()), "seen": {}}
    page = context.new_page()
    for name in ("app", "other"):
        page.goto(origin[name])
        told["seen"][name] = page.evaluate("window.seen")
    context.close()
    return told


def _set_into_an_open_context(browser, origin, asked):
    context = browser.new_context()
    left = context.new_page()
    left.goto(origin["left"])
    left.evaluate(SIGN_IN, ["left"])
    left.close()
    page = context.new_page()
    page.goto(origin["open"])
    # The open page is controlled by a service worker: restoring unregisters it, and the page stays alive and controlled
    # until it is loaded again.
    page.evaluate(WITH_A_WORKER)
    page.reload()
    page.evaluate(SIGN_IN, ["before"])
    page.evaluate(HEAR)
    before = len(asked)
    context.set_storage_state({
        "cookies": [{"name": "session", "value": "after", "domain": "127.0.0.1", "path": "/", "expires": -1,
                     "httpOnly": False, "secure": False, "sameSite": "Lax"}],
        "origins": [{"origin": origin["open"], "localStorage": [{"name": "token", "value": "after"}]}]})
    page.wait_for_function("window.events.length >= 2")
    told = {"asked": asked[before:], "pages": len(context.pages), "events": page.evaluate("window.events"),
            "now": page.evaluate(NOW), "listed": _values(context.storage_state()), "worker": page.evaluate(WORKER_SEEN)}
    page.reload()
    told["worker_after_reload"] = page.evaluate(WORKER_SEEN)
    context.close()
    return told


def _values(state):
    return {entry["origin"]: {item["name"]: item["value"] for item in entry["localStorage"]} for entry in state["origins"]}


#: The order of the keys inside one origin is not compared. A page reads it from a hash table of the engine (`LSSnapshot::GetKeys`,
#: dom/localstorage), not from the order of the writes; that code is Firefox 159's own in ours, and stock Playwright's Firefox is 151.
def _keys_in_any_order(state):
    return {**state, "origins": [{**entry, "localStorage": sorted(entry["localStorage"], key=lambda item: item["name"])}
                                 for entry in state["origins"]]}


#: Stock Playwright's Firefox turns the partitioning of third-party storage off (playwright.cfg, cookieBehavior 4); retail has it on (5).
RETAIL_COOKIES = {"network.cookie.cookieBehavior": 5}


def _both(firefox_binary, steps):
    from invisible_playwright import InvisiblePlaywright

    def on_stock():
        with stock_client()() as p:
            browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs(RETAIL_COOKIES))
            try:
                return steps(browser)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    with InvisiblePlaywright(seed=4242, binary_path=firefox_binary, headless=True, humanize=False) as browser:
        return steps(browser), stock


def test_the_open_tabs_are_listed_with_what_they_wrote_a_moment_ago(firefox_binary):
    with _origins("first", "second") as (origin, _):
        ours, stock = _both(firefox_binary, lambda browser: _open_pages(browser, origin))

    assert _values(stock) == {origin["first"]: {"a": "first", "b": "2"}, origin["second"]: {"a": "second", "b": "2"}}, (
        "broken control: stock told %r" % stock)
    assert _keys_in_any_order(ours) == _keys_in_any_order(stock), "ours %r, stock %r" % (ours, stock)


def test_every_visited_origin_is_listed_as_on_stock_and_no_page_learns_of_the_read(firefox_binary):
    names = ("left", "visited", "emptied", "database", "framed", "worker", "open")
    with _origins(*names) as (origin, asked):
        ours, stock = _both(firefox_binary, lambda browser: _every_origin(browser, origin, asked))

    expected = {origin[name]: {"k": value} for name, value in
                (("left", "left"), ("framed", "first party"), ("worker", "worker"), ("open", "open"))}
    assert _values(stock["state"]) == expected, "broken control: stock told %r" % stock
    assert _keys_in_any_order(ours["state"]) == _keys_in_any_order(stock["state"]), "ours %r, stock %r" % (ours, stock)
    assert (ours["asked"], ours["heard"], ours["pages"]) == ([], 0, 2), "ours %r" % ours


def test_a_saved_state_signs_the_site_in_again_as_on_stock(firefox_binary, tmp_path):
    with _origins("app", "other", page=READS_AS_IT_LOADS) as (origin, asked):
        ours, stock = _both(firefox_binary,
                            lambda browser: _saved_and_reused(browser, origin, asked, tmp_path / "state.json"))

    assert stock["listed"] == {origin[name]: {"token": name} for name in ("app", "other")}, "broken control: stock told %r" % stock
    # Cookies do not tell ports apart: the two origins of 127.0.0.1 share the cookie written last.
    assert stock["seen"] == {name: [name, "session=other"] for name in ("app", "other")}, "broken control: stock told %r" % stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
    assert (ours["asked"], ours["pages"]) == ([], 0), "ours %r" % ours


def test_a_state_set_into_an_open_context_is_heard_and_read_as_on_stock(firefox_binary):
    with _origins("open", "left") as (origin, asked):
        ours, stock = _both(firefox_binary, lambda browser: _set_into_an_open_context(browser, origin, asked))

    address = origin["open"] + "/"
    assert stock["events"] == [[None, None, None, address], ["token", None, "after", address]], "broken control: stock told %r" % stock
    assert stock["now"] == [[["token", "after"]], [["tab", "kept"]], "session=after"], "broken control: stock told %r" % stock
    assert stock["worker"][0] is True, "broken control: stock told %r" % stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
    assert (ours["asked"], ours["pages"]) == ([], 1), "ours %r" % ours


def test_the_localstorage_of_an_origin_is_where_the_reader_looks_for_it(firefox_binary, tmp_path):
    from invisible_playwright import InvisiblePlaywright

    profile = tmp_path / "profile"
    with _origins("written") as (origin, _):
        with InvisiblePlaywright(seed=4242, binary_path=firefox_binary, headless=True, humanize=False,
                                 profile_dir=profile) as context:
            page = context.new_page()
            page.goto(origin["written"])
            page.evaluate(WRITE, ["k", "v"])

    folder = origin["written"].replace(":", "+").replace("/", "+")
    there = sorted(str(found.relative_to(profile)) for found in (profile / "storage").rglob("data.sqlite"))
    assert (profile / "storage" / "default" / folder / "ls" / "data.sqlite").is_file(), there
