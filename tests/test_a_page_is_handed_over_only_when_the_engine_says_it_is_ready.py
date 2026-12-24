"""A page is handed over to the client only once the engine says Page.ready.

NO BROWSER HERE: the real dispatchers over a scripted Juggler connection (the one of the registry test) whose pages announce their
frame at birth and say `Page.ready` only when the test tells them to, as the real engine does after its transient about:blank
navigations.

⛔ THE KNOWN-BAD INPUT. The engine commits the page's initial about:blank AFTER it announces the frame; a `goto` sent in between is
'interrupted by another navigation to about:blank'. A wrapper that hands the page over on the main frame alone (no wait for
Page.ready) returns `new_page()` while the engine is still in that window; so does the adoption of a popup.

Known-bad: with the wait for Page.ready removed (a21e1de), the first two tests fail - the page is delivered before Page.ready; with
the wait INSIDE the constructor (7db28e4..6a60dce), the last two fail - a popup opened by a link has its first request held by a
route until its page answers, so a page that is only built once it is ready never becomes ready, and what the engine says between
the commit and the ready (the commit itself, the `load`) is said to a page that does not exist yet and is lost; the client's popup
then has no `load` to wait for. The page is BUILT at once and ANNOUNCED when ready.
"""
from __future__ import annotations

import threading
import time

import pytest

from invisible_playwright._juggler import remote
from invisible_playwright._juggler.server import FrameDispatcher, LocalUtilsDispatcher

from _waits import wait_until
from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler

pytestmark = pytest.mark.unit

#: how long a page that must NOT be delivered yet is watched
WATCH = 0.4


class LateReadyJuggler(ScriptedJuggler):
    """The engine of the registry test, except that Page.ready is held back until `say_ready(session)`."""

    def __init__(self):
        super().__init__()
        self.held = {}
        self.released = set()
        self.queued = []
        # what the engine says before it answers the removal of a context (the real one detaches the targets first)
        self.on_remove_context = None

    def dispatch_event(self, method, params, session=None):
        if method == "Page.ready" and session not in self.released:
            self.held[session] = (method, params)
            return None
        return super().dispatch_event(method, params, session)

    def send(self, method, params=None, session=None, timeout=30):
        if method == "Browser.getInfo":
            # a reply comes after everything the engine sent before it: the events queued as "sent with the ready" arrive first
            queued, self.queued = self.queued, []
            for event, event_params, event_session in queued:
                super().dispatch_event(event, event_params, event_session)
            return {}
        if method == "Browser.removeBrowserContext" and self.on_remove_context is not None:
            self.on_remove_context()
        return super().send(method, params, session, timeout)

    def say_ready(self, session):
        self.released = set(self.released) | {session}
        method, params = self.held.pop(session)
        super().dispatch_event(method, params, session)

    def popup_born(self, opener_target, context_id, n):
        """A target the opener opened: attached and framed, but not ready."""
        target, session = "p%d" % n, "ps%d" % n
        self.sessions[target] = session
        self.dispatch_event("Browser.attachedToTarget", {
            "sessionId": session,
            "targetInfo": {"targetId": target, "type": "page", "openerId": opener_target,
                           "browserContextId": context_id}}, None)
        self.dispatch_event("Page.frameAttached", {"frameId": "f" + target, "parentFrameId": None}, session)
        for world in ("", "utility"):
            self.dispatch_event("Runtime.executionContextCreated", {
                "executionContextId": "e%s%s" % (target, world),
                "auxData": {"frameId": "f" + target, "name": world}}, session)
        self.dispatch_event("Page.ready", {}, session)
        return target, session


@pytest.fixture
def late_browser():
    server = remote._SharedServer()
    browser_type = remote.SharedBrowserType(server)
    LocalUtilsDispatcher(server)
    conn = LateReadyJuggler()
    browser = remote.SharedBrowserDispatcher(server, browser_type, conn, "firefox/1")
    yield browser
    for session in list(conn.held):
        conn.say_ready(session)
    time.sleep(0.1)
    for context in list(browser.contexts):
        try:
            server.handle({"guid": context.guid, "method": "close", "params": {}})
        except Exception:
            pass
    server.shutdown()


def _new_context(browser):
    server = browser.server
    return server.object(server.handle(
        {"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])


def test_new_page_returns_only_after_page_ready(late_browser):
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    answer = {}

    def new_page():
        answer["reply"] = server.handle(
            {"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})

    worker = threading.Thread(target=new_page, daemon=True)
    worker.start()
    deadline = time.monotonic() + 5
    while not conn.held and time.monotonic() < deadline:
        time.sleep(0.01)
    assert conn.held, "the page was never born in the scripted engine"
    worker.join(WATCH)
    assert worker.is_alive() and "reply" not in answer, (
        "new_page() returned before the engine said Page.ready: the page would be handed over inside the window where a goto is "
        "interrupted by the engine's own about:blank")
    assert not context.pages, "the page was registered before it was ready"
    (session,) = conn.held
    conn.say_ready(session)
    worker.join(5)
    assert not worker.is_alive() and "reply" in answer, "new_page() did not return after Page.ready"
    assert len(context.pages) == 1


def test_a_popup_is_announced_only_after_page_ready(late_browser):
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    # the opener: ready at once
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    assert len(context.pages) == 1
    opener_target = next(iter(conn.sessions))
    announced = []
    original = context.emit

    def spy(event, params=None):
        if event == "page":
            announced.append(time.monotonic())
        return original(event, params)

    context.emit = spy
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    time.sleep(WATCH)
    assert not announced and len(context.pages) == 1, (
        "the popup was announced before the engine said Page.ready for it")
    conn.say_ready(session)
    deadline = time.monotonic() + 5
    while not announced and time.monotonic() < deadline:
        time.sleep(0.01)
    assert announced, "the popup was never announced after Page.ready"
    assert len(context.pages) == 2


def _unannounced_page(browser, session):
    return next(o for o in browser.server._objects.values()
                if o.TYPE == "Page" and getattr(o, "session", None) == session)


def test_a_popup_exists_and_listens_while_it_waits_for_its_ready(late_browser):
    """The first request of a popup opened by a link is held by a route until its page answers: the page must be built to answer."""
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    deadline = time.monotonic() + 5
    page = None
    while page is None and time.monotonic() < deadline:
        try:
            page = _unannounced_page(late_browser, session)
        except StopIteration:
            time.sleep(0.01)
    assert page is not None, "the popup was not built while the engine had not said Page.ready: nothing answers its first request"
    # A condition with a deadline: the page listens once its first round of held events has been delivered, whenever the machine gets there.
    assert wait_until(lambda: page._held is None, 30, lambda: time.sleep(0.01)), (
        "the popup is built but does not listen: the events of its birth are held")
    assert len(context.pages) == 1, "and it was announced before it was ready"


def test_what_a_popup_does_before_its_ready_reaches_its_frame(late_browser, monkeypatch):
    """The engine says Page.ready at the commit of the popup's first document; the `load` follows at once. Both reach the client."""
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    said = []
    original = FrameDispatcher.emit

    def spy(self, event, params=None):
        said.append((self.frame_id, event, params))
        return original(self, event, params)

    monkeypatch.setattr(FrameDispatcher, "emit", spy)
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    frame_id = "f" + target
    url = "http://127.0.0.1/popup"
    conn.dispatch_event("Page.navigationStarted", {"frameId": frame_id, "navigationId": "n1", "url": url}, session)
    conn.dispatch_event("Page.navigationCommitted", {"frameId": frame_id, "navigationId": "n1", "url": url, "name": ""}, session)
    conn.dispatch_event("Page.eventFired", {"frameId": frame_id, "name": "DOMContentLoaded"}, session)
    conn.dispatch_event("Page.eventFired", {"frameId": frame_id, "name": "load"}, session)
    conn.say_ready(session)
    deadline = time.monotonic() + 5
    while len(context.pages) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(context.pages) == 2, "the popup was never announced"
    popup = context.pages[1]
    assert popup.frame.url == url, "the frame of the popup was told about:blank: its commit was said to a page that did not exist"
    heard = set(popup.frame.initializer["loadStates"])
    heard |= {params["add"] for fid, event, params in said
              if fid == frame_id and event == "loadstate" and params and "add" in params}
    assert "load" in heard, ("the client's frame never heard `load` of the popup (heard %s): wait_for_url(until=load) would wait for ever"
                             % sorted(heard))


def test_a_popup_waits_for_its_ready_without_a_limit_and_a_requested_page_for_twenty_seconds(late_browser, monkeypatch):
    """Playwright's popup is reported on Page.ready with no limit (a destination that answers after 25 s gives the event at 25 s); the
    page a caller asked for waits 20 s and fails."""
    from invisible_playwright._juggler.server import PageDispatcher
    waited = []
    original = PageDispatcher.wait_until_ready

    def spy(self, timeout=20.0):
        waited.append(timeout)
        return original(self, timeout)

    monkeypatch.setattr(PageDispatcher, "wait_until_ready", spy)
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    conn.popup_born(opener_target, context.context_id, 1)
    deadline = time.monotonic() + 5
    while len(waited) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert waited == [20.0, None], "a requested page waits 20 s, a popup without a limit: %r" % (waited,)


def test_a_popup_that_never_gets_its_ready_ends_with_its_context_and_says_nothing(late_browser):
    """204, a server that never answers: no ready, no `page` event, no warning; closing the context ends the wait."""
    import warnings
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    announced = []
    original = context.emit
    context.emit = lambda event, params=None: (announced.append(event) if event == "page" else None, original(event, params))[1]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        conn.popup_born(opener_target, context.context_id, 1)
        # The state "waiting" is reached when the page is built, whenever the machine gets there; the window after it is the one in which an announcement would show.
        assert wait_until(lambda: any(a.state == "waiting" for a in list(late_browser._adoptions.values())), 30, lambda: time.sleep(0.01)), "the popup is not waiting"
        time.sleep(0.5)
        assert not announced, "a popup with no ready was announced"
        assert any(a.state == "waiting" for a in late_browser._adoptions.values()), "the popup is not waiting"
        server.handle({"guid": context.guid, "method": "close", "params": {}})
        deadline = time.monotonic() + 5
        while late_browser._adoptions and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not late_browser._adoptions, "closing the context did not end the wait of the popup"
        time.sleep(0.2)
    assert not announced, "a popup of a closed context was announced"
    assert not [w for w in caught if "adoption" in str(w.message)], [str(w.message) for w in caught]


def _a_popup_waiting_for_its_ready(browser):
    """A context with its opener, and a popup whose page is built and whose ready has not come."""
    server, conn = browser.server, browser.conn
    context = _new_context(browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    announced = []
    original = context.emit

    def spy(event, params=None):
        if event == "page":
            announced.append(event)
        return original(event, params)

    context.emit = spy
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    assert wait_until(lambda: any(a.state == "waiting" for a in list(browser._adoptions.values())), 30,
                      lambda: time.sleep(0.01)), "the popup is not waiting"
    return context, target, session, announced


def _detach(conn, target, session):
    del conn.sessions[target]
    conn.dispatch_event("Browser.detachedFromTarget", {"sessionId": session, "targetId": target}, None)


def test_a_popup_detached_by_the_close_of_its_context_is_not_announced(late_browser):
    """The close detaches the targets before it answers: the adoption reads its wake before the context is disposed."""
    server, conn = late_browser.server, late_browser.conn
    context, target, session, announced = _a_popup_waiting_for_its_ready(late_browser)
    finished = []

    def the_engine_detaches_and_the_adoption_ends_before_the_answer():
        _detach(conn, target, session)
        finished.append(wait_until(lambda: not late_browser._adoptions, 30, lambda: time.sleep(0.01)))

    conn.on_remove_context = the_engine_detaches_and_the_adoption_ends_before_the_answer
    server.handle({"guid": context.guid, "method": "close", "params": {}})
    assert finished == [True], "blocked: the adoption did not end while the context was closing"
    assert not announced, "a popup of a closing context was announced"


def _hold_the_wake_of_the_popup(monkeypatch):
    """The adoption of a popup does not read its wake until the returned event is set."""
    from invisible_playwright._juggler.server import PageDispatcher
    release = threading.Event()
    original = PageDispatcher.wait_until_ready

    def held(self, timeout=20.0):
        try:
            return original(self, timeout)
        finally:
            if timeout is None:
                release.wait(30)

    monkeypatch.setattr(PageDispatcher, "wait_until_ready", held)
    return release


def test_a_second_close_does_not_turn_a_target_of_the_first_into_one_that_went_by_itself(late_browser, monkeypatch):
    """The served browser closes a context a second time while the first close still waits for the engine."""
    release = _hold_the_wake_of_the_popup(monkeypatch)
    server, conn = late_browser.server, late_browser.conn
    context, target, session, announced = _a_popup_waiting_for_its_ready(late_browser)
    finished = []

    def the_engine_detaches_and_a_second_close_comes():
        _detach(conn, target, session)
        late_browser.begin_closing(context)
        release.set()
        finished.append(wait_until(lambda: not late_browser._adoptions, 30, lambda: time.sleep(0.01)))

    conn.on_remove_context = the_engine_detaches_and_a_second_close_comes
    server.handle({"guid": context.guid, "method": "close", "params": {}})
    assert finished == [True], "blocked: the adoption did not end while the context was closing"
    assert not announced, "a popup of a closing context was announced after a second close"


def test_a_popup_gone_before_its_context_closes_is_announced(late_browser, monkeypatch):
    """A target that went away by itself is announced even when the close starts before the adoption reads its wake."""
    closing = _hold_the_wake_of_the_popup(monkeypatch)
    server, conn = late_browser.server, late_browser.conn
    context, target, session, announced = _a_popup_waiting_for_its_ready(late_browser)
    finished = []

    def the_adoption_reads_its_wake_during_the_close():
        closing.set()
        finished.append(wait_until(lambda: not late_browser._adoptions, 30, lambda: time.sleep(0.01)))

    conn.on_remove_context = the_adoption_reads_its_wake_during_the_close
    _detach(conn, target, session)
    server.handle({"guid": context.guid, "method": "close", "params": {}})
    assert finished == [True], "blocked: the adoption did not end while the context was closing"
    assert announced == ["page"], "a popup that went away by itself before the close was not announced: %r" % (announced,)


def test_a_popup_is_announced_with_the_address_of_the_commit_that_came_with_its_ready(late_browser):
    """The engine says Page.ready and, in the same turn, the commit of the document: the client is told the page after the commit, so
    the url it reads at the `page` event is the destination, as Playwright's is (3 of 4 popups said about:blank)."""
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    urls = []
    original = context.emit

    def spy(event, params=None):
        if event == "page":
            page = next(o for o in server._objects.values() if o.TYPE == "Page" and o.channel == params["page"])
            urls.append(page.frame.url)
        return original(event, params)

    context.emit = spy
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    frame_id = "f" + target
    url = "http://127.0.0.1/slow"
    deadline = time.monotonic() + 5
    while not any(o.TYPE == "Page" and getattr(o, "session", None) == session for o in server._objects.values())             and time.monotonic() < deadline:
        time.sleep(0.01)
    conn.queued.append(("Page.navigationStarted", {"frameId": frame_id, "navigationId": "n1", "url": url}, session))
    conn.queued.append(("Page.navigationCommitted", {"frameId": frame_id, "navigationId": "n1", "url": url, "name": ""}, session))
    conn.say_ready(session)           # the commit follows in the stream: it is delivered with the round trip that comes back after it
    deadline = time.monotonic() + 5
    while not urls and time.monotonic() < deadline:
        time.sleep(0.01)
    assert urls == [url], "the popup was announced with %r, not with the address of the commit that came with its ready" % (urls,)


def test_a_download_started_by_a_popup_that_is_not_announced_is_reported_on_its_opener_after_the_popup(late_browser):
    """`<a target=_blank href=file>` with `Content-Disposition: attachment`: the new tab never gets a Page.ready and the engine closes it at
    once. Playwright reports the download on the OPENER (ffBrowser._onDownloadCreated) and the popup before it; looking only among the
    announced pages lost the download, and saying it at once put it before the popup (a client that read the popup the moment the
    download arrived found none on a loaded machine)."""
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    opener = next(o for o in server._objects.values() if o.TYPE == "Page" and o.target_id == opener_target)
    order = []
    original_opener = opener.emit
    opener.emit = lambda event, params=None: (order.append(event), original_opener(event, params))[1]
    original_context = context.emit
    context.emit = lambda event, params=None: (order.append("context:" + event), original_context(event, params))[1]
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    deadline = time.monotonic() + 5
    while not (target in late_browser._adoptions and late_browser._adoptions[target].state == "waiting") and time.monotonic() < deadline:
        time.sleep(0.01)
    conn.dispatch_event("Browser.downloadCreated", {
        "uuid": "u1", "browserContextId": context.context_id, "pageTargetId": target, "frameId": "f" + target,
        "url": "http://127.0.0.1/file", "suggestedFileName": "f.bin"}, None)
    assert "download" not in order, "the download was said before the popup it came from: %r" % (order,)
    conn.dispatch_event("Browser.detachedFromTarget", {"targetId": target, "sessionId": session}, None)   # the tab is closed
    deadline = time.monotonic() + 5
    while "download" not in order and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "download" in order, "the download of the popup was not reported on its opener: %r" % (order,)
    assert order.index("context:page") < order.index("download"), "the download came before the popup: %r" % (order,)



def test_the_load_of_a_popup_said_before_its_announcement_is_said_again_right_after_it(late_browser, monkeypatch):
    """A listener registered in the handler of the `page` event (`page.on("load")`) hears the load of a popup in Playwright, because the
    page is reported after its ready and the load follows. Here the document may have loaded before the client hears of the page: the
    two states are said again after the announcement, in order, and the first time they already set the state `wait_for_load_state`
    reads."""
    from invisible_playwright._juggler import dispatcher as base

    trace = []
    original = base.Dispatcher.emit

    def spy(self, method, params=None):
        if method == "page":
            trace.append("page")
        elif getattr(self, "TYPE", "") == "Frame" and method == "loadstate" and params and "add" in params:
            trace.append(params["add"])
        return original(self, method, params)

    monkeypatch.setattr(base.Dispatcher, "emit", spy)
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    deadline = time.monotonic() + 5
    while not (target in late_browser._adoptions and late_browser._adoptions[target].state == "waiting") and time.monotonic() < deadline:
        time.sleep(0.01)
    frame_id, url = "f" + target, "http://127.0.0.1/slow"
    conn.dispatch_event("Page.navigationStarted", {"frameId": frame_id, "navigationId": "n1", "url": url}, session)
    conn.dispatch_event("Page.navigationCommitted", {"frameId": frame_id, "navigationId": "n1", "url": url, "name": ""}, session)
    conn.dispatch_event("Page.eventFired", {"frameId": frame_id, "name": "DOMContentLoaded"}, session)
    conn.dispatch_event("Page.eventFired", {"frameId": frame_id, "name": "load"}, session)
    del trace[:]            # what is said from here on: the ready, the announcement, the replay
    conn.say_ready(session)
    # The announcement and, after it, the replay of the two states: wait for them as a condition, then leave the window in which a duplicate would show.
    wait_until(lambda: "page" in trace and "load" in trace[trace.index("page") + 1:], 30, lambda: time.sleep(0.01))
    time.sleep(0.2)
    assert "page" in trace, trace
    after = trace[trace.index("page") + 1:]
    assert after == ["domcontentloaded", "load"], "after the announcement the client heard %r" % (after,)


def test_a_popup_whose_target_goes_away_while_its_page_is_being_built_is_announced_and_closed(late_browser, monkeypatch):
    """A download's empty tab closes within milliseconds; on a loaded machine the page of the popup is still being built when the engine
    detaches it. That detach went by with nobody to tell, and the wait for a ready that never comes went on for ever: the popup was never
    announced (the full suite failed once on it)."""
    from invisible_playwright._juggler.server import PageDispatcher
    original_init = PageDispatcher.__init__

    def slow_init(self, *args, **kwargs):
        time.sleep(0.4)             # the build is slower than the detach
        return original_init(self, *args, **kwargs)

    monkeypatch.setattr(PageDispatcher, "__init__", slow_init)
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    monkeypatch.undo()              # the opener is built at normal speed
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    monkeypatch.setattr(PageDispatcher, "__init__", slow_init)
    opener_target = next(iter(conn.sessions))
    announced, closed = [], []
    original = context.emit
    context.emit = lambda event, params=None: (announced.append(event) if event == "page" else None, original(event, params))[1]
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    conn.dispatch_event("Browser.detachedFromTarget", {"targetId": target, "sessionId": session}, None)
    deadline = time.monotonic() + 5
    while "page" not in announced and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "page" in announced, "the popup that went away while its page was being built was never announced"


@pytest.mark.parametrize("command", ["Browser.getInfo"])
def test_a_command_of_the_adoption_that_finds_the_session_gone_announces_and_closes_the_popup(late_browser, command, monkeypatch):
    """The tab goes away WHILE the adoption initializes it: the engine answers 'cannot find session' to a command of the adoption. Like a
    detach before the ready, that ends in the page announced and closed (Playwright's does), never in a discard with a warning: the
    download of a link into a new tab was lost one time in a hundred (independent run, quiet machine)."""
    import warnings
    from invisible_core.juggler.connection import ProtocolError

    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    original_send = conn.send

    def send(method, params=None, session=None, timeout=30):
        if method == command and session not in (None, "s1"):
            raise ProtocolError('%s: ERROR: cannot find session with id "%s"' % (method, session))
        return original_send(method, params, session, timeout)

    monkeypatch.setattr(conn, "send", send)
    announced = []
    original = context.emit
    context.emit = lambda event, params=None: (announced.append(event) if event == "page" else None, original(event, params))[1]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        target, session = conn.popup_born(opener_target, context.context_id, 1)
        conn.say_ready(session)           # this one is asked once the page is ready
        deadline = time.monotonic() + 5
        while "page" not in announced and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.2)
    assert "page" in announced, "the popup whose session was gone was discarded instead of announced"
    assert not [w for w in caught if "adoption" in str(w.message)], [str(w.message) for w in caught]


def test_a_popup_that_is_dropped_or_fails_leaves_the_trace_of_what_the_engine_said(late_browser, monkeypatch):
    """The log of a red run on a machine nobody can look at does not say in which order the events came: the adoption keeps a short trace
    per target and writes it in the warning of a failed adoption and in the record of the dropped ones."""
    import warnings
    from invisible_playwright._juggler.server import PageDispatcher
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    # 1. dropped with its context
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    deadline = time.monotonic() + 5
    while not (target in late_browser._adoptions and late_browser._adoptions[target].state == "waiting") and time.monotonic() < deadline:
        time.sleep(0.01)
    server.handle({"guid": context.guid, "method": "close", "params": {}})
    deadline = time.monotonic() + 5
    while not late_browser._dropped and time.monotonic() < deadline:
        time.sleep(0.01)
    assert late_browser._dropped, "a popup dropped with its context left no trace"
    dropped_target, text = late_browser._dropped[-1]
    assert dropped_target == target
    for word in ("attached", "frameAttached", "building", "waiting", "dropped: its context closed"):
        assert word in text, "the trace of the dropped popup lacks %r: %s" % (word, text)
    # 2. a failed adoption writes it in its warning
    context2 = _new_context(late_browser)

    def boom(self, *args, **kwargs):
        raise ValueError("boom")

    conn.released = {"s1", "s2"}
    monkeypatch.setattr(PageDispatcher, "__init__", boom)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        conn.popup_born(opener_target, context2.context_id, 2)
        deadline = time.monotonic() + 5
        while not [w for w in caught if "adoption" in str(w.message)] and time.monotonic() < deadline:
            time.sleep(0.01)
    messages = [str(w.message) for w in caught if "adoption" in str(w.message)]
    assert messages and "events of the target" in messages[0] and "attached" in messages[0], messages


def test_a_download_that_comes_while_the_adoption_fails_is_said_once_on_the_opener(late_browser, monkeypatch):
    """The adoption of a popup fails; the engine says the download of that tab in the step between the moment the adoption looks for its
    pending downloads and the moment it removes its record (forced here: right after the first time the adoption thread lets go of the
    browser's lock once it has failed). The download queued on a record that is about to vanish was said by nobody. It is said, once, on the
    opener: taking the pending ones and removing the record are ONE step, and the opener of a target not announced is remembered."""
    import warnings
    from invisible_playwright._juggler.server import PageDispatcher

    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    opener = next(o for o in server._objects.values() if o.TYPE == "Page" and o.target_id == opener_target)
    said = []
    original_emit = opener.emit
    opener.emit = lambda event, params=None: (said.append(event), original_emit(event, params))[1]

    state = {"failing": False, "delivered": False}
    target = "p1"

    def deliver():
        state["delivered"] = True
        late_browser._on_download_created({
            "uuid": "u9", "browserContextId": context.context_id, "pageTargetId": target, "frameId": "f" + target,
            "url": "http://127.0.0.1/file", "suggestedFileName": "f.bin"})

    class Tracked:
        def __init__(self, inner):
            self.inner = inner

        def __enter__(self):
            self.inner.acquire()
            return self

        def __exit__(self, *exc):
            self.inner.release()
            if state["failing"] and not state["delivered"] and threading.current_thread().name.startswith("invpw-adopt-p1"):
                deliver()

        def acquire(self, *a, **k):
            return self.inner.acquire(*a, **k)

        def release(self):
            return self.inner.release()

        def locked(self):
            # The whole protocol of the lock it stands for (Python 3.14's threading.Condition reads `locked` of its lock).
            return self.inner.locked()

        acquire_lock = acquire
        release_lock = release
        locked_lock = locked

    def boom(self, *args, **kwargs):
        state["failing"] = True
        raise ValueError("boom")

    monkeypatch.setattr(PageDispatcher, "__init__", boom)
    monkeypatch.setattr(late_browser, "_targets_lock", Tracked(late_browser._targets_lock))
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        conn.popup_born(opener_target, context.context_id, 1)
        deadline = time.monotonic() + 5
        while not state["delivered"] and time.monotonic() < deadline:
            time.sleep(0.01)
        # The download is said when the failed adoption has handed it over; the window after it is the one in which a second copy would show.
        wait_until(lambda: said.count("download") >= 1, 30, lambda: time.sleep(0.01))
        time.sleep(0.2)
    assert state["delivered"], "the adoption never failed"
    assert said.count("download") == 1, "the download that came while the adoption failed was said %d times: %r" % (said.count("download"), said)


def test_the_opener_of_a_target_the_engine_already_took_away_is_not_remembered(late_browser):
    """A download cannot come from a target that is detached: no entry is made for it (the table of openers is for the targets the
    engine still has when their adoption ends without announcing them)."""
    from types import SimpleNamespace

    gone = SimpleNamespace(target_id="t-gone", opener="o-1", gone=True)
    with late_browser._targets_lock:
        late_browser._remember_opener(gone)
    assert "t-gone" not in late_browser._gone_openers


def test_the_opener_of_a_failed_adoption_lives_until_the_target_detaches_and_the_cap_holds(late_browser):
    from types import SimpleNamespace

    alive = SimpleNamespace(target_id="t-alive", opener="o-2", gone=False)
    with late_browser._targets_lock:
        late_browser._remember_opener(alive)
    assert late_browser._gone_openers.get("t-alive") == "o-2", "the opener of a failed adoption was not remembered"
    late_browser._handle_detach("t-alive", "s-alive")
    assert "t-alive" not in late_browser._gone_openers, "the entry outlived the detach of its target"
    for number in range(20):
        with late_browser._targets_lock:
            late_browser._remember_opener(SimpleNamespace(target_id="t%d" % number, opener="o", gone=False))
    assert len(late_browser._gone_openers) == 16 and "t0" not in late_browser._gone_openers and "t19" in late_browser._gone_openers


def test_the_adoption_of_a_popup_sends_nothing_to_its_session(late_browser, monkeypatch):
    """A popup whose script opened a prompt answers no command until the client, told of the page, closes it."""
    server, conn = late_browser.server, late_browser.conn
    context = _new_context(late_browser)
    conn.released = {"s1"}
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    opener_target = next(iter(conn.sessions))
    to_sessions = []
    original_send = conn.send

    def send(method, params=None, session=None, timeout=30):
        if session not in (None, "s1"):
            to_sessions.append(method)
        return original_send(method, params, session, timeout)

    monkeypatch.setattr(conn, "send", send)
    announced = []
    original = context.emit
    context.emit = lambda event, params=None: (announced.append(event) if event == "page" else None, original(event, params))[1]
    target, session = conn.popup_born(opener_target, context.context_id, 1)
    conn.say_ready(session)
    deadline = time.monotonic() + 5
    while "page" not in announced and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "page" in announced, "the popup was never announced"
    assert to_sessions == [], "asked of the popup before it was announced: %r" % (to_sessions,)
