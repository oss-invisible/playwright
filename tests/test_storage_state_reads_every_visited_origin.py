"""`context.storage_state()` lists the localStorage of every origin the context visited, and a state given back is restored (F178z).

The order and the rules are Playwright's `BrowserContext.storageState`: the main frames of the open pages first, read in those
frames, then every other visited origin, only those that hold something. The others are read by the engine in its own process
(`Browser.getLocalStorage`), where upstream opens a page and navigates it to each of them. No browser here: the context is the real
dispatcher class with the engine and the pages replaced.
"""
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import BrowserContextDispatcher
from invisible_playwright._juggler.variants import to_internal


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
        if command != "Browser.getLocalStorage":
            return {}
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


def test_a_surrogate_alone_reads_as_the_replacement_character():
    lone, pair = chr(0xDA7E), chr(0xD83D) + chr(0xDE00)
    entries = [{"name": "n" + lone, "value": lone + pair}]
    context = _context(["http://open.test/", "http://closed.test/"], [_page("http://open.test/", entries)], {"http://closed.test": entries})

    origins = context.op_storage_state({})["origins"]

    expected = [{"name": "n" + chr(0xFFFD), "value": chr(0xFFFD) + chr(0x1F600)}]
    assert [o["localStorage"] for o in origins] == [expected, expected]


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


def _restoring(visited):
    context = _context(visited, [], {})
    context.browser = SimpleNamespace(conn=SimpleNamespace(
        send=lambda command, params, timeout=None: context.sent.append((command, params))))
    return context


_STATE = {"cookies": [{"name": "c"}], "origins": [{"origin": "http://new.test/", "localStorage": _entry("new")}]}


def test_a_context_just_made_is_written_and_nothing_of_it_is_cleared():
    context = _restoring([])

    context.restore_storage_state(_STATE, initial=True)

    assert context.sent == [
        ("Browser.setCookies", {"cookies": [{"name": "c"}]}),
        ("Browser.setLocalStorage", {"origins": [{"origin": "http://new.test", "localStorage": _entry("new")}]})]
    assert list(context.visited_origins) == ["http://new.test"]


def test_an_existing_context_loses_cache_and_cookies_and_every_visited_origin_is_restored():
    # A file, a data: document and about:blank are never visited origins: only http(s) is, as stock's Frame.origin()
    # (server/frames.ts:997-1001, 1.61). The engine is never asked for a principal of "file:", "data:" or "null".
    context = _restoring(["http://old.test/", "file:///c/x.html", "data:text/html,x", "about:blank"])

    context.op_set_storage_state({"storageState": _STATE})

    assert context.sent == [
        ("Browser.clearCache", {}),
        ("Browser.clearCookies", {}),
        ("Browser.setCookies", {"cookies": [{"name": "c"}]}),
        ("Browser.setLocalStorage", {"origins": [
            {"origin": "http://old.test", "localStorage": []},
            {"origin": "http://new.test", "localStorage": _entry("new")}]})]
    assert list(context.visited_origins) == ["http://new.test"]


def test_an_empty_state_on_a_context_that_visited_nothing_only_clears():
    context = _restoring([])

    context.restore_storage_state({}, initial=False)

    assert [command for command, _ in context.sent] == ["Browser.clearCache", "Browser.clearCookies"]


@pytest.mark.parametrize("method", ["setStorageState", "newContext"])
def test_a_state_with_an_indexed_db_is_refused(method):
    state = {"origins": [{"origin": "http://a.test", "localStorage": [], "indexedDB": [{"name": "db"}]}]}

    with pytest.raises(ProtocolException, match="IndexedDB"):
        to_internal(method, {"storageState": state}, {})
    state["origins"][0]["indexedDB"] = []
    assert to_internal(method, {"storageState": state}, {})["storageState"] == state
