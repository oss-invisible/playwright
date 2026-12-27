"""The engine sends the requests of a page only while somebody listens for them, so the client's subscriptions have to reach the core.

The core's `Lifecycle.listen(holder, events)` takes the whole set a holder listens for and tells the engine when the union changes;
`Lifecycle.context_listens(events)` keeps what the context listens for, which the engine is told by `Browser.setListenedEvents`. What
came before a listener arrives with `late`, and is kept for `page.requests()` and told to nobody. A client in this process also says
when it waits for `networkidle`; a remote standard client does not, so the pages of a served browser observe it from their birth.
The same holds for the events only the agents of a document say (`pageError`, `webSocket`): the engine makes the agents with the
document only for a client that declares them, so the client of this process declares what it listens for, and the server of a
remote client declares them for it.

NO BROWSER HERE: the dispatchers over the scripted engine of `test_a_closed_context_leaves_nothing_in_the_registry`, and the client's
own `Frame` wait over stand-ins.

Known-bad: on the code that never said what it listens for, the tests of what is said, of what is kept and of what is listed fail.
The test of a live end after a late start and the two of a wait that needs no requests are guards: they say what must not change.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import textwrap
from types import SimpleNamespace

import pytest

import test_a_closed_context_leaves_nothing_in_the_registry as _registry
import test_a_request_nobody_listens_for_costs_no_message as _quiet
from invisible_core.juggler.lifecycle import Lifecycle
from invisible_playwright._juggler.server import (
    BrowserDispatcher, BrowserTypeDispatcher, JugglerServer, LocalUtilsDispatcher, PageDispatcher)
from invisible_playwright._pw._impl._browser_context import BrowserContext
from invisible_playwright._pw._impl._connection import ChannelOwner
from invisible_playwright._pw._impl._frame import Frame
from invisible_playwright._pw._impl._page import Page

#: the fixture of the other module, under its own name
browser = _registry.browser

pytestmark = pytest.mark.unit


@pytest.fixture
def in_process():
    """The server of a client in this process, not the one a remote client connects to."""
    server = JugglerServer()
    LocalUtilsDispatcher(server)
    engine = _registry.ScriptedJuggler()
    yield BrowserDispatcher(server, BrowserTypeDispatcher(server), engine, "firefox/1")
    server.shutdown()


@pytest.fixture(autouse=True)
def core_calls(monkeypatch):
    """What every `Lifecycle` is told, from its birth: (lifecycle, method, arguments). The core's own method still runs."""
    said = []
    for name in ("listen", "context_listens"):
        real = getattr(Lifecycle, name, None)

        def spy(self, *args, _name=name, _real=real):
            said.append((self, _name, args))
            return _real(self, *args) if _real else None

        monkeypatch.setattr(Lifecycle, name, spy, raising=False)
    return said


def held(said, page, holder):
    """The sets one holder said on this page, in order."""
    return [frozenset(args[1]) for who, name, args in said if who is page.lifecycle and name == "listen" and args[0] == holder]


def of_context(said, page):
    """What this page was told last that its context listens for."""
    return [frozenset(args[0]) for who, name, args in said if who is page.lifecycle and name == "context_listens"][-1]


def asked(browser, method):
    """The commands the engine gets from here on, of one method: (params, session)."""
    out = []
    real = browser.conn.send

    def send(name, params=None, session=None, timeout=30):
        if name == method:
            out.append((dict(params or {}), session))
        return real(name, params, session, timeout)

    browser.conn.send = send
    return out


def subscribe(browser, target, event, enabled):
    browser.server.handle({"guid": target.guid, "method": "updateSubscription", "params": {"event": event, "enabled": enabled}})


def late(page, event, rid, age, **params):
    _quiet.engine(page, event, rid, late=True, age=age, **params)


def late_start(page, rid, age):
    late(page, "requestWillBeSent", rid, age, url="https://example.com/" + rid, method="GET", headers=_quiet.HEADERS,
         frameId=None, navigationId=None, resourceType="Script")


def test_a_page_says_the_whole_set_it_listens_for_to_the_core(browser, core_calls):
    context, page = _quiet.quiet_page(browser)
    for event, enabled in (("request", True), ("response", True), ("request", False), ("response", False)):
        subscribe(browser, page, event, enabled)
    assert held(core_calls, page, "client") == [
        frozenset({"request"}), frozenset({"request", "response"}), frozenset({"response"}), frozenset()]


def test_a_context_tells_the_engine_and_the_core_of_each_of_its_pages(in_process, core_calls):
    browser = in_process
    context, page = _quiet.quiet_page(browser)
    commands = asked(browser, "Browser.setListenedEvents")
    subscribe(browser, context, "request", True)
    subscribe(browser, context, "request", True)
    later = browser.server.object(browser.server.handle(
        {"guid": context.guid, "method": "newPage", "params": {"pageNumber": 0}})["page"]["guid"])
    assert commands == [({"events": ["request"], "browserContextId": context.context_id}, None)]
    assert of_context(core_calls, page) == of_context(core_calls, later) == frozenset({"request"})
    subscribe(browser, context, "request", False)
    assert commands[-1] == ({"events": [], "browserContextId": context.context_id}, None)
    assert of_context(core_calls, page) == of_context(core_calls, later) == frozenset()


def test_a_served_page_observes_network_idle_from_its_birth_and_an_in_process_one_does_not(browser, in_process, core_calls):
    told = asked(browser, "Browser.setListenedEvents")
    to_pages = asked(browser, "Page.setListenedEvents")
    context, served = _quiet.quiet_page(browser)
    _, local = _quiet.quiet_page(in_process)
    of_served = {"browserContextId": context.context_id}
    always = frozenset({"networkIdle", "pageError", "webSocket"})
    assert told == [(dict(of_served, events=sorted(always)), None)] and to_pages == []
    assert of_context(core_calls, served) == always and of_context(core_calls, local) == frozenset()
    # what the client listens for is added to it, and taken away from it alone
    subscribe(browser, context, "request", True)
    later = browser.server.object(browser.server.handle(
        {"guid": context.guid, "method": "newPage", "params": {"pageNumber": 0}})["page"]["guid"])
    assert told[-1] == (dict(of_served, events=sorted(always | {"request"})), None) and to_pages == []
    assert of_context(core_calls, served) == of_context(core_calls, later) == always | {"request"}
    subscribe(browser, context, "request", False)
    assert told[-1] == (dict(of_served, events=sorted(always)), None)
    assert of_context(core_calls, served) == of_context(core_calls, later) == always
    # also when the client declares one of them itself and then stops listening
    subscribe(browser, context, "pageError", True)
    subscribe(browser, context, "pageError", False)
    assert told[-1] == (dict(of_served, events=sorted(always)), None)
    assert of_context(core_calls, served) == of_context(core_calls, later) == always


# ── what each event of a page and of a context asks of the client ─────────
#: said only by the agents of a document: declared, under the name the engine makes the agents for
AGENTS = "agents"
#: said by the parent process, told (or answered) only for a listener: declared
ASKED = "asked"
#: said without the agents and without a listener: nothing to declare
ALWAYS = "always"
#: this product never sends it
NEVER = "never"

#: The names of `juggler/content/main.js`, EVENTS_OF_THE_AGENTS: a document is born with its agents when one of them is declared.
OF_THE_AGENTS = frozenset({"console", "fileChooser", "pageError", "webSocket", "worker"})

_REQUESTS = {"request": (ASKED, "request"), "response": (ASKED, "response"), "requestfinished": (ASKED, "requestFinished"),
             "requestfailed": (ASKED, "requestFailed")}

#: Every event the client offers, and where it comes from. An event left out of this table, or an event of the agents that the client
#: does not declare, is one that the first lines of a new page never tell.
SOURCES = {
    Page: dict(_REQUESTS, **{
        "console": (AGENTS, "console"), "pageerror": (AGENTS, "pageError"), "filechooser": (AGENTS, "fileChooser"),
        "websocket": (AGENTS, "webSocket"), "worker": (NEVER,), "dialog": (ASKED, "dialog"),
        "close": (ALWAYS,), "crash": (ALWAYS,), "download": (ALWAYS,), "popup": (ALWAYS,), "load": (ALWAYS,),
        "domcontentloaded": (ALWAYS,), "frameattached": (ALWAYS,), "framedetached": (ALWAYS,), "framenavigated": (ALWAYS,),
    }),
    BrowserContext: dict(_REQUESTS, **{
        "console": (AGENTS, "console"), "weberror": (AGENTS, "pageError"), "dialog": (ASKED, "dialog"),
        "backgroundpage": (NEVER,), "serviceworker": (NEVER,),
        "close": (ALWAYS,), "download": (ALWAYS,), "page": (ALWAYS,), "pageclose": (ALWAYS,), "pageload": (ALWAYS,),
        "frameattached": (ALWAYS,), "framedetached": (ALWAYS,), "framenavigated": (ALWAYS,),
    }),
}


def _declared(cls):
    """{event: name on the wire} of the table `cls.__init__` gives `_set_event_to_subscription_mapping`."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(cls.__init__)))
    (call,) = [node for node in ast.walk(tree)
               if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "_set_event_to_subscription_mapping"]
    table = call.args[0]
    return {getattr(cls.Events, key.attr): value.value for key, value in zip(table.keys, table.values)}


@pytest.mark.parametrize("cls", [Page, BrowserContext], ids=["page", "context"])
def test_every_event_of_the_client_has_a_source_and_the_ones_that_ask_are_declared(cls):
    sources = SOURCES[cls]
    assert sorted(vars(cls.Events).values()) == sorted(sources)
    assert _declared(cls) == {event: source[1] for event, source in sources.items() if source[0] in (AGENTS, ASKED)}
    for event, source in sources.items():
        if source[0] in (AGENTS, ASKED):
            assert (source[1] in OF_THE_AGENTS) == (source[0] == AGENTS), event


@pytest.mark.parametrize("on_the_page", [False, True])
def test_what_came_before_a_listener_is_kept_and_told_to_nobody(browser, on_the_page):
    context, page = _quiet.quiet_page(browser)
    _quiet.listen(browser, page if on_the_page else context, "request", "response", "requestFinished", "requestFailed")
    sent = _quiet.wire(browser)
    late_start(page, "R1", 300)
    late(page, "responseReceived", "R1", 250, status=200, statusText="OK", headers=_quiet.HEADERS)
    late(page, "requestFinished", "R1", 200, protocolVersion="h2", responseEndTime=12.5)
    late_start(page, "R2", 100)
    late(page, "requestFailed", "R2", 90, errorCode="NS_ERROR_CONNECTION_REFUSED", responseEndTime=9.0)
    assert _quiet.told(sent) == []
    assert [r.outcome["responseEndTiming"] for r in page._request_log] == [12.5, 9.0]


def test_an_end_that_comes_live_after_a_late_start_is_told_and_names_the_request(browser):
    context, page = _quiet.quiet_page(browser)
    _quiet.listen(browser, page, "response", "requestFinished")
    sent = _quiet.wire(browser)
    late_start(page, "R1", 500)
    _quiet.answers(page, "R1")
    _quiet.finishes(page, "R1")
    assert _quiet.told(sent) == ["new Request", "new Response", "response", "requestFinished"]


def test_the_requests_of_a_page_are_asked_of_the_engine_and_listed_in_the_order_they_went_out(browser):
    context, page = _quiet.quiet_page(browser)
    _quiet.starts(page, "live")
    real = browser.conn.send
    taken = []

    def send(method, params=None, session=None, timeout=30):
        if method == "Page.takePastRequests":
            # The engine hands the requests over before it answers: an older one, then a younger one.
            taken.append(session)
            late_start(page, "old", 60000)
            late_start(page, "newer", 0)
        return real(method, params, session, timeout)

    browser.conn.send = send
    sent = _quiet.wire(browser)
    listed = browser.server.handle({"guid": page.guid, "method": "requests", "params": {}})["requests"]
    urls = {m["params"]["guid"]: m["params"]["initializer"]["url"] for m in sent
            if m["method"] == "__create__" and m["params"]["type"] == "Request"}
    assert taken == [page.session]
    assert [urls[c["guid"]].rsplit("/", 1)[1] for c in listed] == ["old", "live", "newer"]


def test_a_past_request_handed_over_late_never_pushes_a_younger_one_out_of_the_log(browser):
    context, page = _quiet.quiet_page(browser)
    _quiet.starts(page, "live")
    total = PageDispatcher.LOG_LIMIT + 20
    for n in range(total):
        late_start(page, "R%d" % n, total - n + 60000)
    listed = browser.server.handle({"guid": page.guid, "method": "requests", "params": {}})["requests"]
    assert len(listed) == PageDispatcher.LOG_LIMIT >= 100
    names = [r.url.rsplit("/", 1)[1] for r in page._request_log]
    assert names[-100:] == ["R%d" % n for n in range(total - 99, total)] + ["live"]


def test_what_is_listened_to_is_said_before_the_navigation_that_follows(browser, core_calls):
    context, page = _quiet.quiet_page(browser)
    real = browser.conn.send
    order = []

    def send(method, params=None, session=None, timeout=30):
        if method == "Browser.setListenedEvents":
            order.append("context")
        if method == "Page.navigate":
            order.append("page" if held(core_calls, page, "client") else "no page")
            order.append("navigate")
            raise RuntimeError("the test stops the navigation here")
        return real(method, params, session, timeout)

    browser.conn.send = send
    subscribe(browser, context, "response", True)
    subscribe(browser, page, "request", True)
    with pytest.raises(Exception, match="stops the navigation"):
        browser.server.handle({"guid": page.frame.guid, "method": "goto",
                               "params": {"url": "https://example.com/", "timeout": 5000}})
    assert order == ["context", "page", "navigate"]


def test_a_wait_for_a_request_reaches_the_core_through_the_client_subscription(browser, core_calls):
    """`expect_request` and its like add a listener through `on`: the client says `updateSubscription`, and the core hears it."""
    context, page = _quiet.quiet_page(browser)

    async def run():
        connection = SimpleNamespace(_loop=asyncio.get_running_loop(), _dispatcher_fiber=None, _objects={},
                                     wrap_api_call_sync=lambda call, internal: call())
        owner = ChannelOwner(connection, "Page", "page@client", {})
        owner._set_event_to_subscription_mapping({"request": "request"})
        owner._channel = SimpleNamespace(send_no_reply=lambda method, timeout, params: browser.server.handle(
            {"guid": page.guid, "method": method, "params": params}))

        def listener(request):
            pass

        owner.on("request", listener)
        owner.remove_listener("request", listener)

    asyncio.run(run())
    assert held(core_calls, page, "client") == [frozenset({"request"}), frozenset()]


class _Waiting:
    """The navigation waiter of a wait that the test ends by hand."""

    def __init__(self):
        self.done = asyncio.get_running_loop().create_future()

    def log(self, message):
        pass

    def wait_for_event(self, emitter, event, predicate):
        pass

    def _fulfill(self, value):
        self.done.set_result(value)

    async def result(self):
        return await self.done


def _client():
    """A page and its main frame as far as `wait_for_load_state` goes, with what the page says to the server."""
    said, waiters = [], []
    page = SimpleNamespace(_network_idle_waits=0)
    page._connection = SimpleNamespace(wrap_api_call_sync=lambda call, internal: call())
    page._channel = SimpleNamespace(send_no_reply=lambda method, timeout, params: said.append((method, params["enabled"])))
    page._count_network_idle_wait = lambda step: Page._count_network_idle_wait(page, step)

    def waiter(name, timeout):
        waiters.append(_Waiting())
        return waiters[-1]

    frame = SimpleNamespace(_page=page, _load_states=set(), _detached=False, _event_emitter=None,
                            _setup_navigation_waiter=waiter)
    return frame, said, waiters


def test_the_client_says_it_waits_for_network_idle_once_while_any_wait_lasts():
    async def run():
        frame, said, waiters = _client()
        first = asyncio.ensure_future(Frame._wait_for_load_state_impl(frame, "networkidle"))
        second = asyncio.ensure_future(Frame._wait_for_load_state_impl(frame, "networkidle"))
        await asyncio.sleep(0)
        assert said == [("updateSubscription", True)]
        waiters[0].done.set_result(None)
        await first
        assert said == [("updateSubscription", True)]
        waiters[1].done.set_exception(TimeoutError("timed out"))
        with pytest.raises(TimeoutError):
            await second
        assert said == [("updateSubscription", True), ("updateSubscription", False)]

    asyncio.run(run())


@pytest.mark.parametrize("state,already", [("load", False), ("networkidle", True)])
def test_the_client_says_nothing_for_a_wait_that_needs_no_requests(state, already):
    async def run():
        frame, said, waiters = _client()
        if already:
            frame._load_states.add(state)
        waiting = asyncio.ensure_future(Frame._wait_for_load_state_impl(frame, state))
        await asyncio.sleep(0)
        if not already:
            waiters[0].done.set_result(None)
        await waiting
        assert said == []

    asyncio.run(run())
