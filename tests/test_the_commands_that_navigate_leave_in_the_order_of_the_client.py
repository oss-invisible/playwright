"""The commands of a page that navigate reach the engine in the order the client sent them (F514).

⛔ WHAT WENT WRONG. Two `goto` made together were written in either order: each was handed to a thread of the pool, and the two threads
raced to the pipe. With the second written first, the first one navigated last: nothing told it that it had been replaced, the engine had
nothing more to say of it, and it waited out its timeout. The same race was open between any command that navigates (`goto`, `setContent`,
`reload`, `goBack`, `goForward`) and the next one, a `close`, a route, a cookie or an init script sent before or after it.

The order on the wire is the client's: `Server.admit`, on the thread that reads the client's messages, gives each such command its turn, and
a command waits for the turns before it on a thread of the pool. A turn is given up when its command has written what makes it, and at the
end of its call at the latest.

Each case admits the messages in the client's order and then hands them to `Server.handle` in the OTHER order, as two workers may. Nothing is
slept on: the test goes on when the command it handed over has written, or says that it is going to wait.

Known-bad: a server that writes each command when its thread gets there.
"""
from __future__ import annotations

import contextlib
import threading
from types import SimpleNamespace

import pytest
from invisible_core.juggler import waiting
from invisible_core.juggler.connection import EventListeners
from invisible_core.juggler.lifecycle import Lifecycle
from test_an_answer_leaves_before_the_close_sent_after_it import _Wire
from test_page_close_is_written_by_the_thread_that_took_it import _page, _Written

from invisible_playwright._juggler.dispatcher import Deferred, Dispatcher, current_call, may_answer_later
from invisible_playwright._juggler.server import (BrowserContextDispatcher, BrowserDispatcher, FrameDispatcher,
                                                PageDispatcher)

pytestmark = pytest.mark.unit

#: The bound of every wait of this file: its expiry is the failure, never a condition.
BOUND_S = 20.0
FIRST, SECOND = "https://site.test/first", "https://site.test/second"


class _Engine(_Wire):
    """The engine connection: every command written, with the call that wrote it, answered at once."""

    def __init__(self, scene) -> None:
        super().__init__()
        self.scene = scene

    def send_async(self, method, params=None, session=None, **kwargs):
        self.scene.wrote(current_call().title, method, params or {})
        reply = _Written()
        reply.answered.set()
        if kwargs.get("on_done") is not None:
            kwargs["on_done"](reply)
        return reply


class Scene:
    """A page with two frames and its context, whose writes are noted as a browser's are (`BrowserDispatcher`)."""

    def __init__(self, monkeypatch) -> None:
        self.state = threading.Condition()
        #: (call, command, params), in the order of the wire.
        self.written: list = []
        #: The calls that have said they are going to wait for something that is not the reply of a command.
        self.waits: set = set()
        #: call -> (result, failure).
        self.replies: dict = {}
        self.calls = 0
        previous = waiting.about_to_wait

        def said(for_reply):
            if not for_reply:
                with self.state:
                    self.waits.add(current_call().title)
                    self.state.notify_all()
            previous(for_reply)

        monkeypatch.setattr(waiting, "about_to_wait", said)
        engine = _Engine(self)
        self.server, _unused, page, _said = _page(engine)
        self.server._starter = None    # real threads for the pool
        BrowserDispatcher(self.server, None, engine, "151.0")
        context = object.__new__(BrowserContextDispatcher)
        context.options, context._exposed, context.browser = {}, {}, page.context.browser
        Dispatcher.__init__(context, self.server, None)
        page.context = context
        page._dialogs_open = {}
        page._set_content_markers = {}
        page._ended.set()              # a close has nothing to wait for
        page.lifecycle = Lifecycle(EventListeners(), "session-1")
        page.lifecycle.goto = lambda url, **kwargs: (page.conn.send_async("Page.navigate", {"url": url}), {"navigationId": "N"})[1]
        page.navigation_response = lambda navigation_id: None

        @contextlib.contextmanager
        def state_wait(*args, **kwargs):
            yield SimpleNamespace(arm=lambda reply: None, look=lambda: None, result=lambda: None)

        def evaluate_in_caller(frame_id, script, **kwargs):
            page.conn.send_async("Runtime.evaluate", {"expression": script})
            for _frame, opened in list(page._set_content_markers.values()):
                opened.set()

        page.lifecycle.state_wait = state_wait
        page.injected = SimpleNamespace(evaluate_in_caller=evaluate_in_caller)
        self.page, self.context = page, context
        self.frame = FrameDispatcher(self.server, page, "main")
        self.child = FrameDispatcher(self.server, page, "child")
        for frame in (self.frame, self.child):
            frame._navigation_url = lambda url: url
        page.op_reload = lambda params: page.conn.send_async("Page.reload") and None
        page.op_set_interception = lambda params: page.conn.send_async("Network.setRequestInterception") and None
        context.op_add_cookies = lambda params: page.conn.send_async("Browser.setCookies") and None

    def wrote(self, call, command, params) -> None:
        with self.state:
            self.written.append((call, command, params))
            self.state.notify_all()

    def message(self, target, method, **params) -> dict:
        self.calls += 1
        if method in ("goto", "setContent", "reload"):
            params.setdefault("timeout", 30000)
        return {"id": self.calls, "guid": target.guid, "method": method, "params": params,
                "metadata": {"title": "call %d" % self.calls}}

    def admit(self, *messages) -> None:
        """The thread that reads the client's messages: in the client's order."""
        for message in messages:
            self.server.admit(message)

    def hand(self, message) -> None:
        """A worker takes `message`."""
        call = message["metadata"]["title"]

        def done(result, failure) -> None:
            with self.state:
                self.replies[call] = (result, failure)
                self.state.notify_all()

        with may_answer_later():
            answer = self.server.handle(message)
        if isinstance(answer, Deferred):
            answer.begin(done)
        else:
            done(answer, None)

    def take(self, message) -> None:
        """`hand`, and go on once that call has written, has said it waits, or has ended."""
        call = message["metadata"]["title"]
        self.hand(message)
        self.until(lambda: call in self.waits or call in self.replies or any(c == call for c, _, _ in self.written))

    def until(self, condition) -> None:
        with self.state:
            assert self.state.wait_for(condition, BOUND_S), (self.written, self.waits, self.replies)

    def replied(self, *messages) -> None:
        self.until(lambda: all(m["metadata"]["title"] in self.replies for m in messages))

    def commands(self) -> list:
        return [command for _, command, _ in self.written]

    def urls(self) -> list:
        return [params["url"] for _, command, params in self.written if command == "Page.navigate"]


@pytest.fixture
def scene(monkeypatch):
    made = Scene(monkeypatch)
    yield made
    made.server.shutdown()


def _sent_in_order_taken_backwards(scene, first, second) -> None:
    scene.admit(first, second)
    scene.take(second)
    scene.take(first)
    scene.until(lambda: len(scene.written) >= 2)
    scene.replied(first, second)


def test_two_gotos_made_together_are_written_in_the_order_of_the_client(scene):
    _sent_in_order_taken_backwards(scene, scene.message(scene.frame, "goto", url=FIRST),
                                   scene.message(scene.frame, "goto", url=SECOND))
    assert scene.urls() == [FIRST, SECOND]


def test_a_goto_of_a_frame_and_one_of_the_main_frame_keep_the_order_of_the_client(scene):
    _sent_in_order_taken_backwards(scene, scene.message(scene.child, "goto", url=FIRST),
                                   scene.message(scene.frame, "goto", url=SECOND))
    assert scene.urls() == [FIRST, SECOND]


def test_a_goto_does_not_overtake_the_content_set_before_it(scene):
    _sent_in_order_taken_backwards(scene, scene.message(scene.frame, "setContent", html="<p>x</p>"),
                                   scene.message(scene.frame, "goto", url=SECOND))
    assert scene.commands() == ["Runtime.evaluate", "Page.navigate"]


def test_a_reload_does_not_overtake_the_goto_before_it(scene):
    _sent_in_order_taken_backwards(scene, scene.message(scene.frame, "goto", url=FIRST),
                                   scene.message(scene.page, "reload"))
    assert scene.commands() == ["Page.navigate", "Page.reload"]


def test_a_close_does_not_overtake_the_goto_before_it(scene):
    _sent_in_order_taken_backwards(scene, scene.message(scene.frame, "goto", url=FIRST),
                                   scene.message(scene.page, "close"))
    assert scene.commands() == ["Page.navigate", "Page.close"]


def test_a_goto_does_not_overtake_the_route_set_before_it(scene):
    _sent_in_order_taken_backwards(scene, scene.message(scene.page, "setNetworkInterceptionPatterns", patterns=[]),
                                   scene.message(scene.frame, "goto", url=FIRST))
    assert scene.commands() == ["Network.setRequestInterception", "Page.navigate"]


def test_a_route_does_not_overtake_the_goto_before_it(scene):
    _sent_in_order_taken_backwards(scene, scene.message(scene.frame, "goto", url=FIRST),
                                   scene.message(scene.page, "setNetworkInterceptionPatterns", patterns=[]))
    assert scene.commands() == ["Page.navigate", "Network.setRequestInterception"]


def test_a_goto_does_not_overtake_the_cookies_added_to_its_context_before_it(scene):
    _sent_in_order_taken_backwards(scene, scene.message(scene.context, "addCookies", cookies=[]),
                                   scene.message(scene.frame, "goto", url=FIRST))
    assert scene.commands() == ["Browser.setCookies", "Page.navigate"]


def test_a_goto_that_fails_before_it_writes_holds_nobody(scene):
    def goto(url, **kwargs):
        if url == FIRST:
            raise RuntimeError("Frame was detached")
        scene.page.conn.send_async("Page.navigate", {"url": url})
        return {"navigationId": "N"}

    scene.page.lifecycle.goto = goto
    first, second = scene.message(scene.frame, "goto", url=FIRST), scene.message(scene.frame, "goto", url=SECOND)
    scene.admit(first, second)
    scene.take(second)
    scene.take(first)
    scene.replied(first, second)
    assert scene.urls() == [SECOND]
    assert "Frame was detached" in str(scene.replies[first["metadata"]["title"]][1])


def test_a_call_no_worker_will_handle_holds_nobody(scene):
    """The served browser drops a call that names another client's object before `Server.handle` (`remote.RemoteEndpoint`)."""
    first, second = scene.message(scene.frame, "goto", url=FIRST), scene.message(scene.frame, "goto", url=SECOND)
    scene.admit(first, second)
    scene.take(second)
    scene.server.dismiss(first)
    scene.replied(second)
    assert scene.urls() == [SECOND]
    assert not scene.page.unwritten


def test_the_end_of_the_session_holds_nobody(scene):
    first, second = scene.message(scene.frame, "goto", url=FIRST), scene.message(scene.frame, "goto", url=SECOND)
    scene.admit(first, second)
    scene.take(second)                  # nobody takes the first: the connection ended before a worker did
    scene.server.shutdown()
    scene.replied(second)


def test_a_close_is_not_held_behind_a_goto_that_first_asks_the_page(scene):
    """Against a `baseURL` a `goto` runs a script in the page before it can write, and a page that does not answer would hold its `close`."""
    asked, answered = threading.Event(), threading.Event()

    def resolve(url):
        asked.set()
        waiting.about_to_wait(False)
        assert answered.wait(BOUND_S)
        return url

    scene.context.options = {"baseURL": "https://site.test/"}
    scene.frame._navigation_url = resolve
    goto, close = scene.message(scene.frame, "goto", url="first"), scene.message(scene.page, "close")
    scene.admit(goto, close)
    scene.hand(goto)
    assert asked.wait(BOUND_S)
    scene.take(close)
    try:
        assert scene.commands() == ["Page.close"]
    finally:
        answered.set()
    scene.replied(goto)


def test_two_routes_set_together_keep_the_order_of_the_client(scene):
    def interception(params):
        scene.page.conn.send_async("Network.setRequestInterception", {"patterns": params["patterns"]})

    scene.page.op_set_interception = interception
    _sent_in_order_taken_backwards(scene, scene.message(scene.page, "setNetworkInterceptionPatterns", patterns=[{"glob": "**"}]),
                                   scene.message(scene.page, "setNetworkInterceptionPatterns", patterns=[]))
    assert [params["patterns"] for _, _, params in scene.written] == [[{"glob": "**"}], []]


def test_a_goto_holds_the_next_one_only_until_it_has_written(scene):
    arrived = threading.Event()

    def goto(url, **kwargs):
        scene.page.conn.send_async("Page.navigate", {"url": url})
        if url == FIRST:
            waiting.about_to_wait(False)     # as the product says before every wait of its own
            assert arrived.wait(BOUND_S)     # the first navigation is still under way
        else:
            arrived.set()
        return {"navigationId": "N"}

    scene.page.lifecycle.goto = goto
    first, second = scene.message(scene.frame, "goto", url=FIRST), scene.message(scene.frame, "goto", url=SECOND)
    _sent_in_order_taken_backwards(scene, first, second)
    assert scene.urls() == [FIRST, SECOND]
    assert scene.replies[first["metadata"]["title"]][1] is None


def test_content_being_set_holds_the_next_goto_only_until_its_script_is_written(scene):
    arrived = threading.Event()

    def evaluate_in_caller(frame_id, script, **kwargs):
        scene.page.conn.send_async("Runtime.evaluate", {"expression": script})
        waiting.about_to_wait(False)
        assert arrived.wait(BOUND_S)     # the page has not answered the script yet
        for _frame, opened in list(scene.page._set_content_markers.values()):
            opened.set()

    def goto(url, **kwargs):
        scene.page.conn.send_async("Page.navigate", {"url": url})
        arrived.set()
        return {"navigationId": "N"}

    scene.page.injected.evaluate_in_caller = evaluate_in_caller
    scene.page.lifecycle.goto = goto
    first, second = scene.message(scene.frame, "setContent", html="<p>x</p>"), scene.message(scene.frame, "goto", url=SECOND)
    _sent_in_order_taken_backwards(scene, first, second)
    assert scene.commands() == ["Runtime.evaluate", "Page.navigate"]
    assert scene.replies[first["metadata"]["title"]][1] is None


def test_a_close_is_not_held_behind_a_setting_the_page_has_not_answered(scene):
    """A route that waits on the page holds the `goto` sent after it, and neither holds the `close`."""
    asked, answered = threading.Event(), threading.Event()

    def interception(params):
        asked.set()
        waiting.about_to_wait(False)
        assert answered.wait(BOUND_S)

    scene.page.op_set_interception = interception
    setting = scene.message(scene.page, "setNetworkInterceptionPatterns", patterns=[])
    goto, close = scene.message(scene.frame, "goto", url=FIRST), scene.message(scene.page, "close")
    scene.admit(setting, goto, close)
    threading.Thread(target=scene.hand, args=(setting,), daemon=True).start()    # answered on the worker that takes it
    assert asked.wait(BOUND_S)
    scene.take(goto)
    scene.take(close)
    try:
        assert scene.commands()[:1] == ["Page.close"]
    finally:
        answered.set()
    scene.replied(setting, goto)


def test_every_call_that_takes_a_turn_is_a_call_of_the_server():
    from invisible_playwright._juggler.client_order import MEMBERS    # here: the rows of the registry run this file on the code before it

    kinds = {cls.TYPE: cls for cls in (FrameDispatcher, PageDispatcher, BrowserContextDispatcher)}
    assert [(type_, method) for type_, method in MEMBERS if method not in kinds[type_].METHODS] == []
