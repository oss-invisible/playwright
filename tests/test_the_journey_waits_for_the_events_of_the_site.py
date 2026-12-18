"""What the user journey (tests/fakeweb/profile_p4.py) waits for from the site, it waits for on the site's own events, and a wait that expires is red.

Three waits read the requests that the pages the walk leaves send from their `pagehide`: the closed tab of step 10, the pages of the context as it closes, and the end of
the walk's read of what the site saw (`server_events`). They were a poll (`time.sleep(0.05)` until a count, a fixed 15 s failsafe that went on silently with what it had) and
a fixed `time.sleep(0.5)`. Now each waits on the site's condition (`journey_site.State.cond`), which every event the site logs wakes, and its only time is the hang guard; at the
guard it is red and says how many came out of how many were expected.

The site, the page and the context are fakes and nothing is timed: a wait that "looks" lets the next batch of requests arrive, which is the losing interleaving built on purpose
(the walk is already waiting when the requests reach the site). No sleep, no clock, no browser.
"""
from __future__ import annotations

import asyncio
import inspect
import threading
from types import SimpleNamespace

import pytest

from fakeweb import journey_site, profile_p4

pytestmark = pytest.mark.unit

A, O = "http://127.0.0.1:8001", "http://localhost:8002"
HTML = "text/html; charset=utf-8"


def pagehide(state, n):
    state.record(1, "POST", "/beacon", {"t": ["pagehide"], "n": [str(n)]})


@pytest.fixture
def site(monkeypatch):
    state = journey_site.State()
    state.origins = [A, O]
    monkeypatch.setattr(journey_site, "STATE", state)
    return state


class Arrivals:
    """Batches of requests that reach the site, one batch per look of a wait: on the site's condition (the new wait) or at a `time.sleep` of the walk (the old one).
    `looks` counts the looks at the site's condition, `slept` the sleeps."""

    def __init__(self, state, monkeypatch, batches):
        self.state, self.batches, self.looks, self.slept = state, list(batches), [], []
        arrivals = self

        class Looking(threading.Condition):
            def wait_for(self, predicate, timeout=None):
                arrivals.looks.append(timeout)
                arrivals.deliver()
                return bool(predicate())          # the guard is reached when the batches are gone and the predicate is still false

        state.cond = Looking()
        clock = iter(range(0, 10 ** 6, 10))

        def sleep(seconds):
            arrivals.slept.append(seconds)
            arrivals.deliver()

        # the clock of the old poll is virtual too: each reading is 10 s later, so that its fixed failsafe ends at once
        monkeypatch.setattr(profile_p4, "time", SimpleNamespace(monotonic=lambda: next(clock), time=lambda: 0.0, sleep=sleep, perf_counter=lambda: 0.0))

    def deliver(self):
        if self.batches:
            for arrive in self.batches.pop(0):
                arrive()


def outcome(fn, *args, **kw):
    try:
        return fn(*args, **kw), None
    except Exception as exc:
        return None, exc


def test_the_wait_for_the_pagehide_requests_is_a_wait_on_the_site_and_not_a_poll(site, monkeypatch):
    arrivals = Arrivals(site, monkeypatch, [[lambda: pagehide(site, 1), lambda: pagehide(site, 2)]])
    _answer, problem = outcome(profile_p4.wait_for_pagehide_requests, 2)
    assert problem is None and profile_p4.pagehide_requests() == 2
    assert arrivals.slept == [], "the walk polled the site: it slept %r" % arrivals.slept
    assert arrivals.looks == [profile_p4.HANG_GUARD_MS / 1000], "the wait on the site's condition, whose only time is the hang guard: %r" % arrivals.looks


def test_a_wait_whose_requests_never_all_come_is_red_and_says_how_many_came_out_of_how_many(site, monkeypatch):
    Arrivals(site, monkeypatch, [[lambda: pagehide(site, 1)]])
    _answer, problem = outcome(profile_p4.wait_for_pagehide_requests, 2)
    assert isinstance(problem, profile_p4.StageTimeout), "the guard reached ended as %r, a silent go-on" % (problem,)
    assert str(problem) == "the pagehide requests of the pages the walk left: 1 of 2 expected reached the site in 120 s (hang guard)"


def test_every_event_the_site_logs_wakes_the_readers_waiting_on_it(site):
    woken = []

    class Counting(threading.Condition):
        def notify_all(self):
            woken.append(1)
            super().notify_all()

    site.cond = Counting()
    pagehide(site, 1)
    site.record(0, "GET", "/r", {"id": ["x"]})
    assert len(woken) == 2, "a reader waiting for a request of the site is woken by %d of the 2 events" % len(woken)


def test_the_waits_have_no_sleep_no_poll_and_no_failsafe_of_their_own():
    for name in ("wait_for_pagehide_requests", "wait_for_site", "run_round", "drive"):
        fn = getattr(profile_p4, name, None)
        assert fn is not None, "profile_p4 has no %s: the wait on the site's events" % name
        source = inspect.getsource(fn)
        for word in ("sleep(", "failsafe", "FAILSAFE"):
            assert word not in source, "%s has %r" % (fn.__name__, word)
    assert "monotonic" not in inspect.getsource(profile_p4.wait_for_pagehide_requests)
    assert not hasattr(profile_p4, "LEAVING_FAILSAFE_S")


# the end of the walk and the close of the context, through `drive` ---------------------------------------------------------------------------------------------
class Page:
    """A page that is idle at once and whose noise is done: the step is decided by `decide` with nothing to wait for. The sync `wait_for_load_state` is the old walk's."""

    def __init__(self, url):
        self.url = url

    def evaluate(self, expression):
        return None

    def wait_for_function(self, expression, timeout=None):
        pass

    def wait_for_load_state(self, state=None, timeout=None):
        pass

    @property
    def _impl_obj(self):
        class Impl:
            async def wait_for_load_state(self, state=None, timeout=None):
                return None

        return Impl()

    def _sync(self, coro):
        return asyncio.run(coro)


class Context:
    def __init__(self, page):
        self.page, self.pages, self.closed = page, [], False

    def on(self, event, handler):
        pass

    def route(self, *args):
        pass

    def set_default_timeout(self, ms):
        pass

    def set_default_navigation_timeout(self, ms):
        pass

    def new_page(self):
        return self.page

    def close(self):
        self.closed = True


def served(state, path):
    """What the site records of a navigation it answered in this walk."""
    state.records.append({"ev": "request", "walk": state.walk, "step": state.step, "site": 0, "path": path, "status": 200, "ctype": HTML, "m_done": 1.0})


def walk_that_leaves_one_page(site, monkeypatch, batches):
    """A walk (the second, after an earlier one that left two pagehide requests at the site) of one step that opens two noisy documents (the first is left, the second stays open) and one without noise, traced (`trace=True`, which reads the site's events at the end).
    `batches`: the requests that reach the site at each look of a wait: the first at the end of the walk's read, the second as the context closes."""
    arrivals = Arrivals(site, monkeypatch, batches)
    pagehide(site, 1)       # two requests of an earlier walk (stock's, before ours): the site's record is one for all walks, and the walk counts its own
    pagehide(site, 2)
    page = Page(A + "/article/2")
    ctx = Context(page)

    def step(self):
        served(site, "/")
        served(site, "/article/2")
        served(site, "/article/3?noise=0")
        ctx.pages = [page]
        return page, None

    monkeypatch.setattr(profile_p4, "STEPS", [("open", "s13_click_result")])
    monkeypatch.setattr(profile_p4.Journey, "s13_click_result", step)
    monkeypatch.setattr(profile_p4, "install_route", lambda context: None)
    records = profile_p4.drive(SimpleNamespace(new_context=lambda: ctx), A, O, rounds=1, trace=True)
    return records, arrivals


def both(site):
    return [lambda: pagehide(site, 1), lambda: pagehide(site, 2)]


def test_the_end_of_the_walk_reads_the_site_once_it_has_the_two_requests_of_each_document_the_walk_left(site, monkeypatch):
    """Two noisy documents were served and one page is still open: one was left, and its two requests are what the read of the site waits for."""
    records, arrivals = walk_that_leaves_one_page(site, monkeypatch, [both(site), both(site)])
    assert records[0]["ok"] is True, records[0]["error"]
    assert [e["n"] for e in records[0]["server_events"] if e["id"] == "pagehide"] == ["1", "2"], "the read of the site came before the requests of the page the walk left"
    assert profile_p4.pagehide_requests() == 6, "the earlier walk's two, the page left, and the page of the context that closed"
    assert arrivals.slept == [], "the read of the site waited by a sleep: %r" % arrivals.slept
    assert arrivals.looks == [120.0, 120.0], "one look at the site for the end of the walk, one for the close of the context: %r" % arrivals.looks


def test_a_walk_whose_left_page_never_sends_both_requests_is_red_at_the_guard_with_how_many_came_out_of_how_many(site, monkeypatch):
    records, _arrivals = walk_that_leaves_one_page(site, monkeypatch, [[lambda: pagehide(site, 1)], both(site)])
    assert records[0]["ok"] is False, "the guard was reached with 1 of the 2 requests and the walk went on as if it had them"
    assert records[0]["error"] == ("end of the walk: the pagehide requests of the documents the walk left: 1 of 2 expected reached the site in 120 s (hang guard)")


def test_the_pages_of_the_context_that_closed_are_red_at_the_guard_too(site, monkeypatch):
    records, _arrivals = walk_that_leaves_one_page(site, monkeypatch, [both(site), [lambda: pagehide(site, 1)]])
    assert records[0]["ok"] is False, "the guard was reached as the context closed, and the walk went on"
    assert records[0]["error"] == "end of the walk: the pagehide requests of the pages of the context that closed: 5 of 6 expected reached the site in 120 s (hang guard)"
