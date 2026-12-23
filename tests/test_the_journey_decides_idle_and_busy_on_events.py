"""The outcome of a step of the user journey (tests/fakeweb/profile_p4.py), idle or busy, is decided by what the client hears and never by a time.

Run 50251737475, step 13 of round 1: stock Firefox, driven by the stock client, stalled, and `networkidle` came 0.15 s after the 15 s that the walk waited from `load`
(`pg.wait_for_load_state("networkidle", timeout=15000)`). The step was recorded as busy, stock was not as pages.json declares, and the gate was red because of a limit
that is a guess about the speed of a machine. The step is now decided by events, after the page has declared its noise done:

* idle: the client reports `networkidle` (its own wait, whose only time is the hang guard of the walk);
* busy: the client has heard the start of a request held until a later step (`/hold?...&until=K`, K above the step) and not its end, AND every request the site closed
  during the step has had its end heard by the client (`profile_p4.busy_now`);
* hung: neither comes within the guard, or the noise is never declared done, or a wait fails. Never idle, never busy, and red as a row of its own.

The page, the context and the site of these tests are fakes, and time is virtual: the fake `networkidle` arrives "T ms after load" and a wait whose limit is below T raises
the client's timeout, with no sleep and no clock. The browser is not needed; the case that the old fixed wait made red is the first one.
"""
from __future__ import annotations

import asyncio
import collections
import gc
import inspect
import json
import sys
import types
from pathlib import Path

import pytest

from fakeweb import journey_site, profile_p4

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fakeweb_p4_report as report  # noqa: E402
import run_fakeweb as runner  # noqa: E402

A, O = "http://127.0.0.1:8001", "http://localhost:8002"
GUARD = profile_p4.HANG_GUARD_MS
LOAD_SIDE_YIELDS = 10     # how many times a wait that never resolves gives control back before the client's timeout is raised


def timeout_error(ms):
    return Exception("Page.wait_for_load_state: Timeout %dms exceeded." % ms)


class Req:
    """A request of the client: only what the Tracer reads."""

    def __init__(self, url, method="GET", kind="fetch"):
        self.url, self.method, self.resource_type = url, method, kind


class Context:
    """A context of the client without a browser: it keeps the handlers the Tracer registers and `emit` calls them, as the client does for an event."""

    def __init__(self, page_url="%s/article/2?noise=0" % A, idle_after_ms=None, noise_done=True):
        self.handlers = collections.defaultdict(list)
        self.page = Page(page_url, idle_after_ms, noise_done)
        self.pages = []
        self.closed = False

    def on(self, event, handler):
        self.handlers[event].append(handler)

    def emit(self, event, arg):
        for handler in list(self.handlers[event]):
            handler(arg)

    def route(self, *args):
        pass

    def set_default_timeout(self, ms):
        pass

    def set_default_navigation_timeout(self, ms):
        pass

    def new_page(self):
        self.pages = [self.page]
        return self.page

    def close(self):
        self.closed = True

    def request(self, req):
        self.emit("request", req)

    def end(self, req, event="requestfinished"):
        self.emit(event, req)


class Impl:
    """The impl object of a page (`page._impl_obj`): the coroutine of `wait_for_load_state`. `idle_at` is how many times it gives control back before `networkidle`
    arrives (None: never, and the client's own timeout is raised after LOAD_SIDE_YIELDS, recorded in `page.guard_reached`); `script` maps the number of a pass to a function run in
    that pass: what the client hears while the walk waits."""

    def __init__(self, page, idle_at, script):
        self.page, self.idle_at, self.script = page, idle_at, script or {}

    async def wait_for_load_state(self, state=None, timeout=None):
        self.page.async_waits.append((state, timeout))
        arrives = self.idle_at is not None and (self.page.idle_after_ms is None or timeout >= self.page.idle_after_ms)
        for i in range(self.idle_at if arrives else LOAD_SIDE_YIELDS):
            if i in self.script:
                self.script[i]()
            await asyncio.sleep(0)
        if not arrives:
            self.page.guard_reached = True
            raise timeout_error(timeout)


class Page:
    """A page of the client. `idle_after_ms`: when its `networkidle` arrives, in virtual milliseconds after `load` (None: never); the sync `wait_for_load_state` of the old walk
    (a fixed limit) and the async one of the new walk (the guard) both raise the client's timeout when their limit is below it."""

    def __init__(self, url, idle_after_ms=None, noise_done=True):
        self.url, self.idle_after_ms, self.noise_done = url, idle_after_ms, noise_done
        self.async_waits, self.sync_waits, self.guard_reached, self.noise_waits = [], [], False, 0
        self.script = {}

    def evaluate(self, expression):
        return None

    def wait_for_function(self, expression, timeout=None):
        self.noise_waits += 1
        if not self.noise_done:
            raise Exception("Page.wait_for_function: Timeout %dms exceeded." % timeout)

    def wait_for_load_state(self, state=None, timeout=None):
        self.sync_waits.append((state, timeout))
        if self.idle_after_ms is None or timeout < self.idle_after_ms:
            raise timeout_error(timeout)

    @property
    def _impl_obj(self):
        return Impl(self, None if self.idle_after_ms is None else 3, self.script)

    def _sync(self, coro):
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


@pytest.fixture
def state(monkeypatch):
    st = journey_site.State()
    st.origins = [A, O]
    monkeypatch.setattr(journey_site, "STATE", st)
    return st


def served(st, path, site=0, closed=True, step=None, walk=None):
    """What the site records of a request it received now: closed when `closed` (the handler has ended: `m_done` is set), held otherwise."""
    st.records.append({"ev": "request", "site": site, "path": path, "walk": st.walk if walk is None else walk, "step": st.step if step is None else step,
                       "m_done": 1.0 if closed else None})


def tracer_of(ctx=None, step=1):
    tracer = profile_p4.Tracer(ctx or Context())
    tracer.step = step
    return tracer


def walk_one_step(monkeypatch, state, ctx, step, **drive_args):
    """`profile_p4.drive` over one step (number 1, `step` is what the walk does in it) with a browser that is `ctx`."""
    monkeypatch.setattr(profile_p4, "STEPS", [("click a result", "s13_click_result")])
    monkeypatch.setattr(profile_p4.Journey, "s13_click_result", step)
    browser = types.SimpleNamespace(new_context=lambda: ctx)
    return profile_p4.drive(browser, A, O, rounds=1, **drive_args)


# (a) a stock whose networkidle comes after the 15 s that the old walk gave it is idle -----------------------------------------------------------------------
def test_a_stock_whose_networkidle_arrives_16000_ms_after_load_is_idle(state, monkeypatch):
    """Run 50251737475: networkidle 0.15 s after the 15 s limit. The wait of the walk has no limit of its own: its only time is the guard of the walk (120 s)."""
    ctx = Context(idle_after_ms=16000)
    log = []
    records = walk_one_step(monkeypatch, state, ctx, lambda self: (self.page, None), step_log=log)
    assert records[0]["idle"] is True, "the step is %r: %s" % (records[0]["idle"], records[0].get("hung"))
    assert "hung" not in records[0]
    assert ctx.page.async_waits == [("networkidle", GUARD)], "the wait is the client's own, with the hang guard as its only time"
    assert ctx.page.sync_waits == [] and log[0]["idle"] is True


def test_the_page_declares_its_noise_done_before_the_step_is_decided(state, monkeypatch):
    ctx = Context(idle_after_ms=16000)
    order = []
    page = ctx.page
    page.wait_for_function = lambda expression, timeout=None: order.append(("noise", expression, timeout))
    original = Impl.wait_for_load_state

    async def traced(self, state=None, timeout=None):
        order.append("idle wait")
        await original(self, state, timeout)

    monkeypatch.setattr(Impl, "wait_for_load_state", traced)
    walk_one_step(monkeypatch, state, ctx, lambda self: (order.append("step"), (self.page, None))[1])
    assert order[:3] == ["step", ("noise", profile_p4.NOISE_DONE, GUARD), "idle wait"]


# (b) busy: a hold open until a later step, and the end of every request the site closed in the step heard ------------------------------------------------------
def a_step_with(held, closed, heard):
    """A step in which the client hears the start of `held` (a request held until step 2) and of each request of `closed`, the site closes each of them, and the client
    hears the end of those in `heard` only."""
    def step(self):
        st = journey_site.STATE
        reqs = {}
        for path in closed:
            reqs[path] = Req(A + path)
            self.ctx.request(reqs[path])
            served(st, path)
        for path in heard:
            self.ctx.end(reqs[path])
        if held:
            self.ctx.request(Req(A + "/hold?id=park1&until=2"))
            served(st, "/hold?id=park1&until=2", closed=False)
        return self.page, None
    return step


def test_a_hold_until_a_later_step_with_every_closed_request_heard_ended_is_busy_at_once(state, monkeypatch):
    ctx = Context(idle_after_ms=None)
    paths = ["/r?kind=json&id=a", "/r?kind=json&id=b", "/favicon.ico"]
    records = walk_one_step(monkeypatch, state, ctx, a_step_with(True, paths, paths[:2]))
    assert records[0]["idle"] is False and "hung" not in records[0], records[0].get("hung")
    assert ctx.page.guard_reached is False, "busy was decided before the idle wait reached its guard"


def test_a_closed_request_whose_end_the_client_never_hears_makes_the_step_hung_and_the_message_names_it(state, monkeypatch):
    ctx = Context(idle_after_ms=None)
    records = walk_one_step(monkeypatch, state, ctx, a_step_with(True, ["/r?kind=json&id=a", "/r?kind=json&id=b"], ["/r?kind=json&id=a"]))
    rec = records[0]
    assert rec["idle"] is None and ctx.page.guard_reached is True
    lines = rec["hung"].splitlines()
    assert lines[0] == "neither networkidle nor a held request after 120 s (hang guard) on A/article/2?noise=0"
    assert "closed by the site in this step, end not heard by the client: A/r?kind=json&id=b (closed 1, ends heard 0)" in lines
    assert "holds open until a later step: A/hold?id=park1&until=2" in lines


def test_a_step_with_no_hold_is_not_busy_when_every_closed_request_was_heard(state, monkeypatch):
    ctx = Context(idle_after_ms=None)
    records = walk_one_step(monkeypatch, state, ctx, a_step_with(False, ["/r?kind=json&id=a"], ["/r?kind=json&id=a"]))
    assert records[0]["idle"] is None and "holds open until a later step: none" in records[0]["hung"].splitlines()


def test_a_hung_step_keeps_what_its_message_says_as_data(state, monkeypatch):
    records = walk_one_step(monkeypatch, state, Context(idle_after_ms=None), a_step_with(False, ["/api/items"], []))
    facts = records[0].get("hung_facts")
    assert facts == {"noise_done": True, "timed_out": True, "open": ["fetch api/items"], "holds": [], "unheard": [["A/api/items", 1, 0]],
                     "at_site": ["at the site, A/api/items: received 1, ended by its handler 1, closed by the browser 0"]}, records[0]
    assert "closed by the site in this step, end not heard by the client: A/api/items (closed 1, ends heard 0)" in records[0]["hung"].splitlines()


# (c) nothing in the guard is hung ------------------------------------------------------------------------------------------------------------------------------
def test_nothing_within_the_guard_is_hung_and_the_message_says_what_the_client_saw(state, monkeypatch):
    ctx = Context(idle_after_ms=None)
    log = []

    def step(self):
        self.ctx.request(Req(A + "/r?kind=json&id=late7"))
        return self.page, None

    rec = walk_one_step(monkeypatch, state, ctx, step, step_log=log)[0]
    assert rec["idle"] is None and rec["ok"] is True and ctx.page.guard_reached is True
    lines = rec["hung"].splitlines()
    assert lines[0] == "neither networkidle nor a held request after 120 s (hang guard) on A/article/2?noise=0"
    assert lines[1:] == [
        "window.__noiseDone seen true: yes",
        "the wait that ended it: Page.wait_for_load_state: Timeout 120000ms exceeded.",
        "requests open per the client: fetch r?kind=json&id=late7",
        "holds open until a later step: none",
        "closed by the site in this step, end not heard by the client: none",
        "last request event the client heard: request GET A/r?kind=json&id=late7",
        "at the site, A/r?kind=json&id=late7: received 0, ended by its handler 0, closed by the browser 0",
    ]
    assert log[0]["idle_error"] == lines[0] and log[0]["open_at_idle_end"] == ["fetch r?kind=json&id=late7"]
    assert {"m_action_end", "m_idle_end", "t_idle_end", "in_flight_at_idle_end"} <= set(log[0])


def test_a_noise_that_is_never_declared_done_is_hung_and_the_message_says_so(state, monkeypatch):
    ctx = Context(idle_after_ms=16000, noise_done=False)
    rec = walk_one_step(monkeypatch, state, ctx, lambda self: (self.page, None))[0]
    assert rec["idle"] is None
    lines = rec["hung"].splitlines()
    assert lines[0] == "neither networkidle nor a held request after 120 s (hang guard) on A/article/2?noise=0"
    assert lines[1] == "window.__noiseDone seen true: no"
    assert lines[2] == "the wait that ended it: noise done did not finish in 120 s (hang guard) on A/article/2?noise=0"
    assert ctx.page.async_waits == [], "the step is not decided on a page that has not declared its noise done"


def test_an_error_of_the_idle_wait_is_hung_never_idle_and_never_busy(state, monkeypatch):
    ctx = Context(idle_after_ms=16000)

    async def closed(self, state=None, timeout=None):
        raise Exception("Target page, context or browser has been closed")

    monkeypatch.setattr(Impl, "wait_for_load_state", closed)
    rec = walk_one_step(monkeypatch, state, ctx, lambda self: (self.page, None))[0]
    assert rec["idle"] is None and "the wait that ended it: Target page, context or browser has been closed" in rec["hung"].splitlines()


def test_a_step_whose_action_failed_is_not_decided_and_nothing_is_waited_for(state, monkeypatch):
    """The action of the step raised: there is no page to wait on. `decide` (the wait for the noise, then the race up to the hang guard) is never called; the step is `not measured`, with the
    error of the action in its text, and is not a hang."""
    ctx = Context(idle_after_ms=16000)
    decided = []
    monkeypatch.setattr(profile_p4, "decide", lambda *args: (decided.append(args), ("idle", None))[1])

    def fails(self):
        raise RuntimeError("the click found no result")

    log = []
    rec = walk_one_step(monkeypatch, state, ctx, fails, step_log=log)[0]
    assert decided == [], "decide was called for a step whose action failed"
    assert rec["ok"] is False and "the click found no result" in rec["error"]
    assert rec["idle"] is None and "hung" not in rec
    assert rec["not_measured"].startswith("not measured: the action failed: ") and rec["error"] in rec["not_measured"]
    assert log[0]["idle_error"] == rec["not_measured"]
    assert ctx.page.noise_waits == 0 and ctx.page.async_waits == [] and ctx.page.sync_waits == []
    assert profile_p4.outcome_word(rec) == "not measured"
    assert [profile_p4.outcome_word(r) for r in (dict(rec, idle=True), dict(rec, idle=False), dict(rec, hung="m"))] == ["idle", "busy", "hung"]


# the decision is made of events: the race ---------------------------------------------------------------------------------------------------------------------
def race(page_impl, tracer, state, n=1):
    """`profile_p4._race` on a loop of its own; also returns what the loop's exception handler heard (a lost exception is reported there when the future is collected)."""
    loop = asyncio.new_event_loop()
    heard = []
    loop.set_exception_handler(lambda _loop, context: heard.append(context.get("message")))
    try:
        try:
            result = loop.run_until_complete(profile_p4._race(page_impl, tracer, n, state.walk, state, GUARD))
        except Exception as exc:
            result = exc
        gc.collect()
        return result, heard
    finally:
        loop.close()


def test_busy_that_becomes_true_before_networkidle_decides_even_if_networkidle_comes_later(state):
    ctx = Context()
    tracer = tracer_of(ctx)
    page = Page(A + "/x", idle_after_ms=1)
    page.script = {1: lambda: ctx.request(Req(A + "/hold?id=p&until=3"))}      # the client hears the hold while the idle wait is still going
    result, heard = race(Impl(page, 3, page.script), tracer, state)
    assert result == "busy" and heard == [] and tracer.listeners == []


def test_networkidle_that_comes_first_decides_and_the_listener_is_removed(state):
    tracer = tracer_of()
    result, heard = race(Impl(Page(A + "/x"), 2, {}), tracer, state)
    assert result == "idle" and heard == [] and tracer.listeners == []


def test_busy_decides_at_the_start_when_what_the_client_heard_before_already_says_so(state):
    ctx = Context()
    tracer = tracer_of(ctx)
    ctx.request(Req(A + "/hold?id=p&until=2"))
    page = Page(A + "/x")
    result, heard = race(Impl(page, None, {}), tracer, state)
    assert result == "busy" and page.guard_reached is False and heard == []


def test_an_error_of_the_idle_wait_that_comes_after_busy_is_read_and_never_reported_as_lost(state):
    ctx = Context()
    tracer = tracer_of(ctx)
    page = Page(A + "/x")
    # in pass 1 the client hears the hold (busy is decided) and in the same pass the idle wait fails
    impl = Impl(page, None, {1: lambda: ctx.request(Req(A + "/hold?id=p&until=2"))})

    async def fails_at_once(state=None, timeout=None):
        impl.script[1]()
        await asyncio.sleep(0)
        raise timeout_error(timeout)

    impl.wait_for_load_state = fails_at_once
    result, heard = race(impl, tracer, state)
    assert result == "busy" and heard == [] and tracer.listeners == []


def test_an_error_of_the_idle_wait_with_busy_never_true_is_raised(state):
    tracer = tracer_of()
    result, heard = race(Impl(Page(A + "/x"), None, {}), tracer, state)
    assert isinstance(result, Exception) and "Timeout 120000ms exceeded" in str(result) and heard == [] and tracer.listeners == []


def test_the_decision_has_no_sleep_no_poll_and_no_clock():
    for fn in (profile_p4.busy_now, profile_p4._race, profile_p4.decide, profile_p4.hung_message):
        source = inspect.getsource(fn)
        for word in ("sleep(", "time.", "monotonic", "perf_counter", "wait_for_timeout", "call_later", "timeout=15"):
            assert word not in source, "%s has %r" % (fn.__name__, word)
    assert "idle_timeout_ms" not in inspect.signature(profile_p4.run_round).parameters
    assert "idle_timeout_ms" not in inspect.signature(profile_p4.drive).parameters
    assert list(inspect.signature(profile_p4.run_round).parameters) == ["j", "tracer", "round_no", "step_log"]


# busy_now ------------------------------------------------------------------------------------------------------------------------------------------------------
def heard_start(tracer, ctx, url):
    req = Req(url)
    ctx.request(req)
    return req


def test_busy_now_needs_a_hold_open_until_a_later_step(state):
    ctx = Context()
    tracer = tracer_of(ctx, step=2)
    assert profile_p4.busy_now(tracer, 2, state.walk, state)[0] is False, "nothing heard"
    heard_start(tracer, ctx, A + "/hold?id=park1&until=2")
    assert profile_p4.busy_now(tracer, 2, state.walk, state)[0] is False, "until=K with K equal to the step is not later"
    heard_start(tracer, ctx, A + "/hold?id=park2")
    assert profile_p4.busy_now(tracer, 2, state.walk, state)[0] is False, "no until"
    heard_start(tracer, ctx, A + "/r?kind=json&until=9")
    heard_start(tracer, ctx, A + "/hold?id=park4&until=abc")
    assert profile_p4.busy_now(tracer, 2, state.walk, state)[0] is False, "another path, or an until that is not a number"
    req = heard_start(tracer, ctx, O + "/hold?id=park3&until=5")
    yes, detail = profile_p4.busy_now(tracer, 2, state.walk, state)
    assert yes is True and detail == {"holds": [O + "/hold?id=park3&until=5"], "unheard": []}
    ctx.end(req, "requestfailed")
    assert profile_p4.busy_now(tracer, 2, state.walk, state)[0] is False, "its end was heard"


def test_busy_now_wants_the_end_of_every_request_the_site_closed_in_the_step(state):
    ctx = Context()
    tracer = tracer_of(ctx, step=1)
    state.set_step(1)
    heard_start(tracer, ctx, A + "/hold?id=p&until=2")
    first = heard_start(tracer, ctx, A + "/r?kind=json&id=a")
    served(state, "/r?kind=json&id=a")
    served(state, "/r?kind=json&id=held", closed=False)                  # still open at the site: not closed
    state.records.append({"ev": "accept", "walk": state.walk, "step": 1, "m_done": 1.0})
    yes, detail = profile_p4.busy_now(tracer, 1, state.walk, state)
    assert yes is False and detail["unheard"] == [(A + "/r?kind=json&id=a", 1, 0)]
    ctx.end(first)
    assert profile_p4.busy_now(tracer, 1, state.walk, state)[0] is True


def test_busy_now_counts_each_url_as_a_multiset(state):
    ctx = Context()
    tracer = tracer_of(ctx, step=1)
    state.set_step(1)
    heard_start(tracer, ctx, A + "/hold?id=p&until=2")
    one, two = heard_start(tracer, ctx, A + "/r?kind=json&id=a"), heard_start(tracer, ctx, A + "/r?kind=json&id=a")
    served(state, "/r?kind=json&id=a")
    served(state, "/r?kind=json&id=a")
    ctx.end(one)
    yes, detail = profile_p4.busy_now(tracer, 1, state.walk, state)
    assert yes is False and detail["unheard"] == [(A + "/r?kind=json&id=a", 2, 1)]
    ctx.end(two)
    assert profile_p4.busy_now(tracer, 1, state.walk, state)[0] is True
    other = heard_start(tracer, ctx, O + "/r?kind=json&id=a")           # the same path on the other origin is another URL
    served(state, "/r?kind=json&id=a", site=1)
    assert profile_p4.busy_now(tracer, 1, state.walk, state)[0] is False
    ctx.end(other)
    assert profile_p4.busy_now(tracer, 1, state.walk, state)[0] is True


def test_busy_now_leaves_out_a_favicon_as_the_client_does(state):
    """Playwright 1.61.0 (`coreBundle.js`): `_isFavicon = url.endsWith("/favicon.ico") || redirectedFrom?._isFavicon`, and a favicon request is never counted for networkidle."""
    ctx = Context()
    tracer = tracer_of(ctx, step=1)
    heard_start(tracer, ctx, A + "/hold?id=p&until=2")
    served(state, "/favicon.ico", step=1)
    served(state, "/dir/favicon.ico", step=1, site=1)
    assert profile_p4.busy_now(tracer, 1, state.walk, state)[0] is True
    served(state, "/favicon.ico?v=2", step=1)                              # it does not end with /favicon.ico: the client counts it
    assert profile_p4.busy_now(tracer, 1, state.walk, state)[0] is False


def test_busy_now_reads_only_this_step_of_this_walk_and_the_ends_heard_in_this_step(state):
    ctx = Context()
    tracer = tracer_of(ctx, step=1)
    heard_start(tracer, ctx, A + "/hold?id=p&until=3")
    served(state, "/r?kind=json&id=a", step=2)                              # arrived in another step
    served(state, "/r?kind=json&id=b", walk=state.walk + 1)                 # another walk
    assert profile_p4.busy_now(tracer, 1, state.walk, state)[0] is True
    served(state, "/r?kind=json&id=c", step=1)
    late = Req(A + "/r?kind=json&id=c")
    tracer.step = 0
    ctx.request(late)
    ctx.end(late)                                                           # its end was heard while the walk was in step 0
    assert profile_p4.busy_now(tracer, 1, state.walk, state)[0] is False


def test_the_tracer_tells_the_listeners_after_each_request_event_and_keeps_the_last_one(state):
    ctx = Context()
    tracer = tracer_of(ctx)
    seen = []
    tracer.listeners.append(lambda: seen.append((tracer.last, dict(tracer.heard))))
    req = Req(A + "/r?kind=json&id=a", method="POST")
    ctx.request(req)
    ctx.end(req, "requestfailed")
    assert seen == [(("request", "POST", A + "/r?kind=json&id=a"), {req: A + "/r?kind=json&id=a"}),
                    (("requestfailed", "POST", A + "/r?kind=json&id=a"), {})]
    assert tracer.ended == collections.Counter({(1, A + "/r?kind=json&id=a"): 1}) and tracer.snapshot() == []


# the verdict of a hung step -------------------------------------------------------------------------------------------------------------------------------------
HUNG = "neither networkidle nor a held request after 120 s (hang guard) on A/\nwindow.__noiseDone seen true: yes"


def rec(round_no, n, idle, ok=True, hung=None, **more):
    r = {"round": round_no, "n": n, "name": "step %d" % n, "ok": ok, "error": None, "idle": idle, "url": "A/", "title": "t", "marker": None, "cookies": [],
         "history_length": 1, "pages": 1, "extra": {}, "open_at_idle_end": []}
    if hung:
        r["hung"] = hung
    r.update(more)
    return r


def lost_evidence(round_no=1, n=13):
    return {"stock": [{"round": round_no, "n": n, "client": [{"m": 12.0}],
                       "step": {"m_step_start": 10.0, "m_idle_end": 30.0, "in_flight_at_idle_end": []}}]}


def hung_facts(**more):
    """What a hung step of stock saw when nothing but the client's lost event is left to explain it."""
    facts = {"noise_done": True, "timed_out": True, "open": [], "holds": [], "unheard": []}
    facts.update(more)
    return facts


def hung_stock(facts, n=13):
    return [rec(1, n, None, hung=HUNG, **({} if facts is None else {"hung_facts": facts})), rec(2, n, True)]


def judged_hung(stock, evidence, quiet_s=0.5, not_idle=(), n=13):
    return profile_p4.judge([rec(1, n, True), rec(2, n, True)], stock, list(not_idle), evidence, quiet_s)


def test_a_hung_stock_step_with_nothing_left_to_wait_for_is_a_lost_networkidle_event():
    """The driver deletes `networkidle` and never gives it back (`_recalculateNetworkIdle`): since the walk has no limit of its own, the client
    that lost it hangs at the guard instead of being recorded busy, and the exception has to hold for that row too."""
    judged = judged_hung(hung_stock(hung_facts()), lost_evidence())
    assert judged["broken_control"] == [] and judged["fails"] == [] and judged["ours_off_declared"] == []
    assert [(row["round"], row["n"], row["open_requests"], row["silence_s"]) for row in judged["stock_lost_idle"]] == [(1, 13, 0, 18.0)]
    fails, broken = profile_p4.verdict([rec(1, 13, True)], [rec(1, 13, None, hung=HUNG)], [])
    assert broken == [(1, 13, "hung", HUNG)] and fails == [], "the comparison alone still reports it: the excuse is the judge's"


def _other_round_busy(case):
    case["stock"][1]["idle"] = False


def _short_silence(case):
    case["evidence"]["stock"][0]["client"] = [{"m": 29.9}]


def _open_at_the_limit(case):
    case["evidence"]["stock"][0]["step"]["in_flight_at_idle_end"] = [{"url": "A/x"}]


@pytest.mark.parametrize("change, why", [
    (dict(facts=hung_facts(noise_done=False)), "the noise of the page was never declared done"),
    (dict(facts=hung_facts(timed_out=False)), "the wait did not end at the hang guard"),
    (dict(facts=hung_facts(open=["GET A/x"])), "1 request(s) open per the client"),
    (dict(facts=hung_facts(holds=["A/hold?until=20"])), "1 request(s) held until a later step"),
    (dict(facts=hung_facts(unheard=[["A/x", 1, 0]])), "1 URL(s) closed by the site whose end the client did not hear"),
    (dict(edit=_open_at_the_limit), "1 request(s) open at the limit"),
    (dict(edit=_other_round_busy), "stock was not idle on this step in round 2 too"),
    (dict(not_idle=[13]), "the step is declared not idle"),
    (dict(edit=_short_silence), "a client event 0.100 s before the limit (the client waits 0.5 s)"),
    (dict(evidence=None), "no evidence for the round"),
    (dict(facts=None), "the record of what the hung step saw is not whole"),
    (dict(facts={"noise_done": True, "open": [], "holds": []}), "the record of what the hung step saw is not whole"),
    (dict(quiet_s=None), "how long the client waits for networkidle is not known"),
], ids=["noise not done", "not the guard", "open request", "held request", "end not heard", "open at the limit", "other round busy",
        "declared not idle", "short silence", "no evidence", "no facts", "facts not whole", "wait not known"])
def test_a_hung_stock_step_that_lacks_a_condition_is_a_broken_control_that_says_why(change, why):
    case = {"stock": hung_stock(change.get("facts", hung_facts())), "evidence": change.get("evidence", lost_evidence())}
    if "edit" in change:
        change["edit"](case)
    judged = judged_hung(case["stock"], case["evidence"], change.get("quiet_s", 0.5), change.get("not_idle", ()))
    assert judged["stock_lost_idle"] == []
    rows = [row for row in judged["broken_control"] if row[:3] == (1, 13, "hung")]
    assert rows == [(1, 13, "hung", "%s (not a lost networkidle event: %s)" % (HUNG, why))], judged["broken_control"]


def lost_logs(open_requests=()):
    """The logs `finish_p4` builds its evidence from: the stock round 1 of step 13, one client event, then 18 s of silence."""
    step = {"round": 1, "n": 13, "m_step_start": 10.0, "m_idle_end": 30.0, "in_flight_at_idle_end": list(open_requests)}
    return {"stock": ([{"m": 12.0}], [step]), "candidate": ([], [])}


@pytest.mark.parametrize("open_requests, code, reader_code", [((), 0, 0), (({"url": "A/x"},), 1, 2)], ids=["lost event", "a request open"])
def test_finish_p4_and_the_report_reader_on_a_hung_stock_step(open_requests, code, reader_code, capsys, tmp_path):
    out_file = tmp_path / "p4.json"
    candidate = [rec(1, 13, True), rec(2, 13, True)]
    facts = hung_facts(open=["GET A/x"]) if open_requests else hung_facts()
    got = runner.finish_p4(types.SimpleNamespace(out=str(out_file)), 2, candidate, hung_stock(facts), lost_logs(open_requests), [], [], quiet_s=0.5)
    out = capsys.readouterr().out
    text, rcode = report.journey(json.loads(out_file.read_text(encoding="utf-8")))
    line = "stock lost its networkidle event: step 13 round 1, 1 events, 0 open requests, 18.0 s of silence"
    assert (got, rcode) == (code, reader_code), out + text
    assert (line in out, line in text) == (not open_requests, not open_requests), out + text
    assert ("BROKEN CONTROL  stock step 13 round 1 (hung): " in out) == bool(open_requests)


def test_the_cell_behind_a_double_excuses_the_hung_step_of_run_50956850522_and_prints_it(monkeypatch, capsys):
    """Run 50956850522: the control hung on step 17 of walk 2 of 2 with no request open, the noise done and every end heard."""
    import test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e as cell
    monkeypatch.setattr(profile_p4, "read_stock_idle_quiet_s", lambda *a: 0.5)
    candidate = [rec(1, 17, True), rec(2, 17, True)]
    stock = [rec(1, 17, True), rec(2, 17, None, hung=HUNG, hung_facts=hung_facts())]
    logs_of_cell = lost_logs()
    logs_of_cell["stock"][1][0].update(round=2, n=17)
    assert cell._p4_problems(candidate, stock, logs_of_cell, []) == []
    assert "stock lost its networkidle event: step 17 round 2, " in capsys.readouterr().out


def test_a_hung_candidate_step_is_a_fail_and_is_not_as_declared():
    fails, broken = profile_p4.verdict([rec(1, 2, None, hung=HUNG)], [rec(1, 2, True)], [])
    assert fails == [(1, 2, "hung", None, HUNG)] and broken == []
    judged = profile_p4.judge([rec(1, 2, None, hung=HUNG)], [rec(1, 2, True)], [])
    assert judged["fails"] == [(1, 2, "hung", None, HUNG)] and judged["ours_off_declared"] == [(1, 2, True, None)]
    other = profile_p4.judge([rec(1, 2, None, hung=HUNG)], [rec(1, 2, False)], [2])
    assert other["ours_off_declared"] == [(1, 2, False, None)], "a step declared not idle on which ours hung is not as declared either"


def test_synthesized_stock_does_not_copy_the_hung_message_of_the_candidate():
    stock = profile_p4.synthesize_stock([rec(1, 1, None, hung=HUNG), rec(1, 2, True)], [2])
    assert [("hung" in s, s["idle"], s["ok"]) for s in stock] == [(False, True, True), (False, False, True)]


def logs():
    return {"stock": ([], []), "candidate": ([], [])}


def finished(candidate, stock, capsys, not_idle=()):
    args = types.SimpleNamespace(out=None)
    code = runner.finish_p4(args, 1, candidate, stock, logs(), [], list(not_idle), quiet_s=0.5)
    return code, capsys.readouterr().out


def test_finish_p4_prints_hung_for_a_hung_step_and_exits_1(capsys):
    code, out = finished([rec(1, 1, True), rec(1, 2, None, hung=HUNG)], [rec(1, 1, True), rec(1, 2, True)], capsys)
    table = [line for line in out.splitlines() if line.startswith("1.2 ")]
    assert code == 1 and len(table) == 1 and "idle/hung" in table[0], out
    assert "FAIL  round 1 step 2 hung: stock=None candidate=" in out and "ours not as declared: 1" in out
    code, out = finished([rec(1, 2, True)], [rec(1, 2, None, hung=HUNG)], capsys)
    assert code == 1 and "hung/idle" in out and "BROKEN CONTROL  stock step 2 round 1 (hung): " in out


def a_report(candidate, stock, not_idle=()):
    return {"profile": "p4", "candidate": candidate, "stock": stock, "not_idle_steps": list(not_idle), "fails": [], "broken_control": []}


def test_the_report_reader_exits_2_for_a_hung_stock_and_1_for_a_hung_candidate():
    text, code = report.journey(a_report([rec(1, 2, True)], [rec(1, 2, None, hung=HUNG)]))
    assert code == 2 and "| ok / hung |" in text and "BROKEN CONTROL  stock step 2 round 1 (hung)" in text
    text, code = report.journey(a_report([rec(1, 2, None, hung=HUNG)], [rec(1, 2, True)]))
    assert code == 1 and "| ok / hung |" in text and "FAIL  round 1 step 2 hung: stock=None" in text and "ours not as declared" in text
    text, code = report.journey(a_report([rec(1, 2, None, hung=HUNG)], [rec(1, 2, None, hung=HUNG)]))
    assert code == 3, "both hung: a broken control and ours"


# the runner and the option that no profile has any more -----------------------------------------------------------------------------------------------------------
def test_run_p4_gives_the_walk_no_idle_limit_and_the_runner_has_no_option_for_one(monkeypatch, capsys):
    seen = {}

    def fake_run(side):
        def run(sync_playwright, origin_a, origin_o, rounds, **kw):
            seen[side] = kw
            return []
        return run

    stop = lambda: None  # noqa: E731
    stop.state = types.SimpleNamespace(records=[])
    monkeypatch.setattr(profile_p4, "run_on_stock", fake_run("stock"))
    monkeypatch.setattr(profile_p4, "run_on_candidate", lambda sync_playwright, binary, *a, **kw: fake_run("candidate")(sync_playwright, *a, **kw))
    monkeypatch.setattr(runner.journey_site, "start", lambda *a: ("A", "O", stop))
    args = types.SimpleNamespace(repetitions=1, trace=False, no_stock=False, binary="x", moz_log_dir=None, out=None)
    assert runner.run_p4(args, None, []) == 0
    capsys.readouterr()
    assert set(seen) == {"stock", "candidate"}
    assert all("idle_timeout_ms" not in kw and kw["trace"] is False for kw in seen.values()), seen
    with pytest.raises(SystemExit):
        runner.main(["--binary", "x", "--help"])
    help_text = " ".join(capsys.readouterr().out.split())
    assert "idle-timeout" not in help_text, "no profile decides a page by a limit of its own: the option is gone"
    with pytest.raises(SystemExit) as refused:
        runner.main(["--binary", "x", "--idle-timeout-ms", "5000"])
    assert refused.value.code == 2
