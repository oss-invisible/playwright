"""`context.storage_state()` lists the localStorage of every origin the context visited (F178z).

The order and the rules are Playwright's `BrowserContext.storageState`: the main frames of the open pages first, read in those
frames, then every other visited origin, only those that hold something. The others are read by the engine in its own process
(`Browser.getLocalStorage`), where upstream opens a page and navigates it to each of them. No browser here: the context is the real
dispatcher class with the engine and the pages replaced.
"""
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import BrowserContextDispatcher


def _context(visited, pages, engine_reads):
    context = BrowserContextDispatcher.__new__(BrowserContextDispatcher)
    context.visited_origins = {}
    for url in visited:
        context.visit(url)
    context.pages = pages
    context.sent = []

    def send(command, params):
        context.sent.append((command, params))
        if command == "Browser.getCookies":
            return {"cookies": [{"name": "c"}]}
        return {"origins": [{"origin": o, "localStorage": engine_reads[o]} for o in params["origins"] if o in engine_reads]}

    context._browser_send = send
    return context


def _page(url, entries):
    return SimpleNamespace(frame=SimpleNamespace(url=url), local_storage_of_the_main_frame=lambda: entries)


def _entry(value):
    return [{"name": "k", "value": value}]


def test_the_open_main_frames_come_first_and_the_engine_reads_the_rest():
    context = _context(
        ["http://closed.test/a", "http://open.test/b", "http://framed.test/c", "http://empty.test/"],
        [_page("http://open.test/b?x#y", _entry("open")), _page("http://empty.test/", [])],
        {"http://closed.test": _entry("closed"), "http://framed.test": _entry("framed")})

    state = context.op_storage_state({})

    assert state["cookies"] == [{"name": "c"}]
    assert [o["origin"] for o in state["origins"]] == ["http://open.test", "http://closed.test", "http://framed.test"]
    assert state["origins"][0]["localStorage"] == _entry("open")
    assert context.sent[-1] == ("Browser.getLocalStorage", {"origins": ["http://closed.test", "http://framed.test"]})


def test_an_open_page_that_cannot_be_asked_is_left_to_the_engine():
    context = _context(["http://open.test/"], [_page("http://open.test/", None)], {"http://open.test": _entry("kept")})

    assert context.op_storage_state({})["origins"] == [{"origin": "http://open.test", "localStorage": _entry("kept")}]


def test_two_pages_of_one_origin_list_it_once():
    context = _context(["http://open.test/"], [_page("http://open.test/1", _entry("v")), _page("http://open.test/2", _entry("v"))], {})

    assert [o["origin"] for o in context.op_storage_state({})["origins"]] == ["http://open.test"]
    assert [command for command, _ in context.sent] == ["Browser.getCookies"]


def test_only_web_origins_are_visited_and_each_once():
    context = _context(
        ["about:blank", "data:text/html,x", "http://user:pass@127.0.0.1:8080/a", "http://127.0.0.1:8080/b", "https://two.test/",
         "", "blob:http://three.test/1"], [], {})

    assert list(context.visited_origins) == ["http://127.0.0.1:8080", "https://two.test"]


def test_indexed_db_is_refused_before_anything_is_read():
    context = _context(["http://open.test/"], [], {})

    with pytest.raises(ProtocolException, match="indexed_db=True"):
        context.op_storage_state({"indexedDB": True})
    assert context.sent == []
