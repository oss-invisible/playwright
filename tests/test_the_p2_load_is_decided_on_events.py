"""A load of the fake web, profile P2 (tests/fakeweb/profile_p2.py), is idle, unsettled or hung by what the client hears and what the fake server saw, never by a time.

A load was `goto(wait_until="commit", timeout=15000)` and then `wait_for_load_state("networkidle", timeout=10000)`, and a cell that did not make it was recorded "not idle" with the
text of the timeout: on a slow machine a load whose networkidle came at 11 s was a difference from stock, and stock unsettled (the end of a request the page aborted never heard)
was read from the list of requests in flight at the expiry. Now:

* idle: the client reports `networkidle` (its own wait; the commit and that wait have the hang guard, 120 s, as their only time);
* unsettled (`unsettled: True`, `idle: False`), decided on events, and only for a page that pages.json `stock_firefox_may_lose` has an entry for: the only request the client heard start and
  not end is the one that entry names, the fake server saw the browser close the connection of that request, and the client has heard the end of every other request the server closed in
  the load;
* hung (`hung`, the message of what was seen, `idle: False`): neither, and the guard was reached or a wait failed. Red: a stock cell that hung is a broken control, one of ours is a fail.

The page, the context and the server of these tests are fakes, time is virtual (the fake `networkidle` arrives "T ms after the commit", and a wait whose limit is below T raises the client's
timeout), and nothing sleeps. No browser.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import inspect
import itertools
import socket
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from fakeweb import profile_p2, sites

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_fakeweb  # noqa: E402

A, O = "http://127.0.0.1:8011", "http://localhost:8012"
PATTERN = "cancel_among_beacons"
CAB6 = A + "/r?kind=json&delay=2000&id=cab6"
CAK1 = O + "/r?kind=json&id=cak1"
DOC = A + "/p/" + PATTERN
LOAD_SIDE_YIELDS = 10     # how many times a wait that never resolves gives control back before the client's own timeout is raised
HANG = "neither networkidle nor an unsettled request after 120 s (hang guard) on /p/" + PATTERN


def timeout_error(api, ms):
    return Exception("%s: Timeout %dms exceeded." % (api, ms))


class Req:
    """A request of the client: what the driver reads."""

    def __init__(self, url, method="GET", kind="fetch"):
        self.url, self.method, self.resource_type = url, method, kind
        self.frame = SimpleNamespace(url=DOC)


class Impl:
    """The impl object of a page: the coroutine of `wait_for_load_state`. `networkidle` arrives after 3 passes when the page's `idle_after_ms` is within the limit it is given and never
    otherwise (the client's own timeout is raised after LOAD_SIDE_YIELDS passes, `page.guard_reached`); `page.script` maps the number of a pass to what happens in it."""

    def __init__(self, page):
        self.page = page

    async def wait_for_load_state(self, state=None, timeout=None):
        page = self.page
        page.async_waits.append((state, timeout))
        arrives = page.idle_after_ms is not None and timeout >= page.idle_after_ms
        for i in range(3 if arrives else LOAD_SIDE_YIELDS):
            if i in page.script:
                page.script[i]()
            try:
                await asyncio.sleep(0)
            except asyncio.CancelledError:
                page.cancelled_at = i
                raise
        if not arrives:
            page.guard_reached = True
            raise timeout_error("Page.wait_for_load_state", timeout)


class Page:
    """A page of the client with no browser. `scenarios`: one function per load, called as the load commits (it makes the client hear requests and the server record them, and sets
    `page.idle_after_ms` and `page.script`)."""

    def __init__(self, scenarios=(), commit_after_ms=0, goto_error=None):
        self.handlers, self.scenarios = collections.defaultdict(list), list(scenarios)
        self.commit_after_ms, self.goto_error = commit_after_ms, goto_error
        self.goto_calls, self.async_waits, self.sync_waits = [], [], []
        self.guard_reached, self.cancelled_at, self.idle_after_ms, self.script = False, None, 0, {}

    def on(self, event, handler):
        self.handlers[event].append(handler)

    def remove_listener(self, event, handler):
        self.handlers[event].remove(handler)

    def emit(self, event, arg):
        for handler in list(self.handlers[event]):
            handler(arg)

    def goto(self, url, wait_until=None, timeout=None):
        self.goto_calls.append((url, wait_until, timeout))
        if self.goto_error is not None:
            raise self.goto_error
        if timeout < self.commit_after_ms:
            raise timeout_error("Page.goto", timeout)
        self.idle_after_ms, self.script = 0, {}
        if self.scenarios:
            self.scenarios.pop(0)(self)

    def wait_for_load_state(self, state=None, timeout=None):        # the sync wait of the old driver
        self.sync_waits.append((state, timeout))
        if self.idle_after_ms is None or timeout < self.idle_after_ms:
            raise timeout_error("Page.wait_for_load_state", timeout)

    @property
    def _impl_obj(self):
        return Impl(self)

    def _sync(self, coro):
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


class Context:
    def __init__(self, page):
        self.page = page

    def route(self, *args):
        pass

    def new_page(self):
        return self.page

    def close(self):
        pass


@pytest.fixture
def state(monkeypatch):
    st = sites.State()
    st.origins = [A, O]
    monkeypatch.setattr(sites, "STATE", st, raising=False)
    return st


def serve(st, url, closed=True, seen_closed=False):
    """What the fake server records of a request it received: `closed` when its handler has ended, `seen_closed` when it saw the browser close the connection while holding it."""
    site = 0 if url.startswith(A) else 1
    path = url[len(st.origins[site]):]
    st.records.append({"ev": "request", "site": site, "path": path, "m_done": 1.0 if closed else None, "m_peer_closed_seen": 2.0 if seen_closed else None})


def load(state, page, *, lost=CAB6, seen_closed=True, closed=True, also=(), idle_after_ms=None, favicon=False):
    """A load in which the client hears the document, each of `also` (a request that started and ended, and that the server closed) and `lost` (started, never ended), and the
    server records the same, `lost` closed (handler ended) and seen closed by the browser as given."""
    doc = Req(DOC)
    page.emit("request", doc)
    page.emit("requestfinished", doc)
    serve(state, DOC)
    for url in also:
        req = Req(url)
        page.emit("request", req)
        page.emit("requestfinished", req)
        serve(state, url)
    if lost is not None:
        page.emit("request", Req(lost))
        serve(state, lost, closed=closed, seen_closed=seen_closed)
    if favicon:
        serve(state, A + "/favicon.ico")            # the site answered it, the client never reports it
    page.idle_after_ms = idle_after_ms


def cells_of(page, state=None, patterns=(PATTERN,)):
    return profile_p2.drive(SimpleNamespace(new_context=lambda: Context(page)), A, list(patterns), 1)


def the_load(cells):
    return cells[0]


# idle: the commit and the wait for networkidle have only the hang guard ---------------------------------------------------------------------------------------
def test_a_load_whose_commit_and_networkidle_come_after_the_old_limits_is_idle(state):
    page = Page(commit_after_ms=16000, scenarios=[lambda p: load(state, p, lost=None, idle_after_ms=11000)])
    cell = the_load(cells_of(page))
    assert cell["idle"] is True, "the load is %r: %s" % (cell["idle"], cell["err"])
    assert not cell.get("hung") and not cell.get("unsettled")
    assert [call[1:] for call in page.goto_calls[:1]] == [("commit", 120000)], "the commit has the hang guard as its only time: %r" % page.goto_calls
    assert page.async_waits[:1] == [("networkidle", 120000)] and page.sync_waits == []


def test_no_wait_of_the_load_has_a_time_of_its_own():
    for fn in (profile_p2.navigate, profile_p2.drive):
        source = inspect.getsource(fn)
        assert "idle_timeout_ms" not in source and "timeout=15000" not in source and "10000" not in source, fn.__name__
        assert "idle_timeout_ms" not in inspect.signature(fn).parameters
    assert "idle_timeout_ms" not in inspect.signature(profile_p2.run_on_candidate).parameters and "idle_timeout_ms" not in inspect.signature(profile_p2.run_on_stock).parameters


# unsettled: decided on the events of the client and of the site -------------------------------------------------------------------------------------------------
def test_the_only_open_request_a_page_may_lose_that_the_site_closed_and_the_browser_closed_makes_the_load_unsettled_at_once(state):
    page = Page(scenarios=[lambda p: load(state, p, also=[CAK1])])
    cell = the_load(cells_of(page))
    assert cell.get("unsettled") is True and cell["idle"] is False and not cell.get("hung"), cell
    assert [r["url"] for r in cell["in_flight"]] == [CAB6]
    assert cell["err"].startswith("unsettled: the only request open is A/r?kind=json&delay=2000&id=cab6")
    assert page.guard_reached is False, "decided by the events, not by the guard"


def test_the_load_is_unsettled_the_moment_the_site_says_it_closed_the_request_and_not_before(state):
    def scenario(p):
        load(state, p, closed=False, seen_closed=True)

        def closes():
            state.records[-1]["m_done"] = 3.0
            state.notify()                      # the end of the handler, from a server thread
        p.script = {2: closes}

    page = Page(scenarios=[scenario])
    cell = the_load(cells_of(page))
    assert cell.get("unsettled") is True, cell
    assert page.guard_reached is False and 2 <= page.cancelled_at < LOAD_SIDE_YIELDS, "the wait for networkidle was cut after the site's event, which came in pass 2, and not at the guard: %r" % page.cancelled_at


def test_the_site_seeing_the_browser_close_in_the_pass_it_happens_decides_too(state):
    def scenario(p):
        load(state, p, seen_closed=False)

        def sees():
            state.records[-1]["m_peer_closed_seen"] = 3.0
            state.notify()
        p.script = {1: sees}

    page = Page(scenarios=[scenario])
    cell = the_load(cells_of(page))
    assert cell.get("unsettled") is True and page.guard_reached is False and 1 <= page.cancelled_at < LOAD_SIDE_YIELDS, (cell, page.cancelled_at)


def test_a_favicon_the_site_closed_and_the_client_never_reports_does_not_stop_the_decision(state):
    page = Page(scenarios=[lambda p: load(state, p, favicon=True)])
    assert the_load(cells_of(page)).get("unsettled") is True


# hung: neither, with what was seen ---------------------------------------------------------------------------------------------------------------------------
def hung_lines(page, state, **kw):
    page.scenarios = [lambda p: load(state, p, **kw)]
    cell = the_load(cells_of(page))
    assert cell["idle"] is False and not cell.get("unsettled")
    assert cell.get("hung"), "the load is neither idle nor hung: %r" % cell
    assert page.guard_reached is True and cell["err"] == cell["hung"].splitlines()[0]
    return cell["hung"].splitlines()


def test_a_load_whose_connection_the_site_did_not_see_the_browser_close_is_hung_and_the_message_says_so(state):
    lines = hung_lines(Page(), state, seen_closed=False)
    assert lines[0] == HANG
    assert lines[1] == "the wait that ended it: Page.wait_for_load_state: Timeout 120000ms exceeded."
    assert lines[2] == "requests open per the client: A/r?kind=json&delay=2000&id=cab6"
    assert lines[3] == "pages.json stock_firefox_may_lose for this page: [?&]id=cab\\d+(&|$)"
    assert lines[4] == "open requests whose connection the site saw the browser close: none"
    assert lines[5] == "closed by the site in this load, end not heard by the client: A/r?kind=json&delay=2000&id=cab6 (closed 1, ends heard 0)"
    assert lines[6] == "last request event the client heard: request GET A/r?kind=json&delay=2000&id=cab6"


def test_a_load_whose_request_the_handler_has_not_ended_is_hung_at_the_guard(state):
    lines = hung_lines(Page(), state, closed=False)
    assert "closed by the site in this load, end not heard by the client: none" in lines


def test_a_request_the_site_closed_and_the_client_never_heard_start_is_a_closed_request_whose_end_is_missing_and_the_load_is_hung(state):
    page = Page(scenarios=[lambda p: (load(state, p), serve(state, CAK1))])
    cell = the_load(cells_of(page))
    assert cell.get("hung"), "the client has not heard the end of a request the site closed: the load is not unsettled, it is %r" % cell
    assert "O/r?kind=json&id=cak1 (closed 1, ends heard 0)" in cell["hung"].splitlines()[5]


def test_another_request_open_besides_the_lost_one_is_hung(state):
    def scenario(p):
        load(state, p)
        p.emit("request", Req(A + "/r?kind=json&delay=2000&id=cab8"))
        serve(state, A + "/r?kind=json&delay=2000&id=cab8", seen_closed=True)

    page = Page(scenarios=[scenario])
    cell = the_load(cells_of(page))
    assert cell.get("hung") and cell["hung"].splitlines()[2].count(";") == 1, cell


def test_an_open_request_the_page_has_no_entry_for_is_hung(state):
    lines = hung_lines(Page(), state, lost=O + "/r?kind=json&id=cak9", seen_closed=True)
    assert lines[3] == "pages.json stock_firefox_may_lose for this page: [?&]id=cab\\d+(&|$)"


def test_a_page_with_no_entry_in_pages_json_is_never_unsettled_whatever_the_facts(state):
    page = Page(scenarios=[lambda p: load(state, p)])
    cell = the_load(cells_of(page, patterns=("leaving_beacons",)))
    assert cell["idle"] is False and cell.get("hung"), cell
    assert "pages.json stock_firefox_may_lose for this page: no entry" in cell["hung"].splitlines()


def test_an_error_of_a_wait_that_is_not_the_guard_is_hung_with_what_it_said(state):
    page = Page(goto_error=Exception("Page.goto: net::ERR_ABORTED"))
    cell = the_load(cells_of(page))
    assert cell["idle"] is False and cell.get("hung"), cell
    assert "the wait that ended it: Page.goto: net::ERR_ABORTED" in cell["hung"].splitlines()
    assert cell["in_flight"] == []


def test_the_first_line_of_a_hung_load_names_the_page_and_nothing_that_changes_from_run_to_run(state):
    firsts = set()
    for _ in range(3):
        page = Page(scenarios=[lambda p: load(state, p, seen_closed=False)])
        state.origins = [A.replace("8011", str(9000 + len(firsts))), O]
        firsts.add((the_load(cells_of(page)).get("hung") or "none").splitlines()[0])
    assert firsts == {HANG}


# the verdict ---------------------------------------------------------------------------------------------------------------------------------------------------
DECLARED = {PATTERN: "idle", "quiet": "idle"}
MAY_LOSE = {PATTERN: {"url": r"[?&]id=cab\d+(&|$)"}}


def cell(idle=True, hung=None, pattern=PATTERN, in_flight=None, round_no=1):
    return {"round": round_no, "pattern": pattern, "canary": False, "after": None, "idle": idle, "err": None if idle else (hung or "x").splitlines()[0],
            "hung": hung, "unsettled": False, "in_flight": in_flight}


LOST = [{"type": "fetch", "method": "GET", "url": CAB6, "frame": DOC, "t": 0.1}]


def test_a_stock_cell_that_hung_is_a_broken_control_even_when_what_it_had_open_is_what_a_page_may_lose():
    fails, broken, unsettled = profile_p2.verdict([cell()], [cell(idle=False, hung=HANG + "\nmore", in_flight=LOST)], DECLARED, MAY_LOSE)
    assert [key for key, _err in broken] == [(1, PATTERN, False, None)] and unsettled == [] and fails == []


# a hung stock load that is the client's lost networkidle event --------------------------------------------------------------
def lost_facts(**more):
    facts = {"committed": True, "timed_out": True, "open": [], "unheard": [], "silence_s": 119.0}
    facts.update(more)
    return facts


def lost_cell(facts=None, **more):
    c = cell(idle=False, hung=HANG + "\nmore", **more)
    c["hung_facts"] = lost_facts() if facts is None else facts
    return c


def test_a_hung_stock_load_that_lost_its_networkidle_event_is_unsettled_and_ours_is_judged_against_the_declared():
    stock = [lost_cell(), cell(round_no=2)]
    fails, broken, unsettled = profile_p2.verdict([cell(), cell(round_no=2)], stock, DECLARED, MAY_LOSE, 0.5)
    assert broken == [] and fails == []
    assert unsettled == [((1, PATTERN, False, None), "the stock client lost its networkidle event: 0 open requests, 119.0 s of silence "
                          "(the client waits 0.5 s); not a difference of ours")]
    fails, broken, _unsettled = profile_p2.verdict([cell(idle=False), cell(round_no=2)], stock, DECLARED, MAY_LOSE, 0.5)
    assert [key for key, _err in fails] == [(1, PATTERN, False, None)] and broken == []
    fails, _broken, _unsettled = profile_p2.verdict([cell(idle=False, hung=HANG + "\nmore"), cell(round_no=2)], stock, DECLARED, MAY_LOSE, 0.5)
    assert [key for key, _err in fails] == [(1, PATTERN, False, None)], "ours hung is always a fail"


@pytest.mark.parametrize("stock, declared, quiet_s", [
    ([lost_cell(lost_facts(committed=False)), cell(round_no=2)], DECLARED, 0.5),
    ([lost_cell(lost_facts(timed_out=False)), cell(round_no=2)], DECLARED, 0.5),
    ([lost_cell(lost_facts(open=[CAB6])), cell(round_no=2)], DECLARED, 0.5),
    ([lost_cell(lost_facts(unheard=[[CAB6, 1, 0]])), cell(round_no=2)], DECLARED, 0.5),
    ([lost_cell(lost_facts(silence_s=0.4)), cell(round_no=2)], DECLARED, 0.5),
    ([lost_cell(lost_facts(silence_s=None)), cell(round_no=2)], DECLARED, 0.5),
    ([lost_cell({}), cell(round_no=2)], DECLARED, 0.5),
    ([lost_cell()], DECLARED, 0.5),
    ([lost_cell(), cell(idle=False, round_no=2)], DECLARED, 0.5),
    ([lost_cell(), cell(round_no=2, pattern="quiet")], DECLARED, 0.5),
    ([lost_cell(), cell(round_no=2)], {"quiet": "idle"}, 0.5),
    ([lost_cell(), cell(round_no=2)], DECLARED, None),
], ids=["not committed", "not the guard", "open request", "end not heard", "short silence", "nothing heard", "no facts", "no other load",
        "other load not idle", "other load of another page", "page not declared idle", "wait not known"])
def test_a_hung_stock_load_that_lacks_a_condition_stays_a_broken_control(stock, declared, quiet_s):
    fails, broken, unsettled = profile_p2.verdict([cell()], stock, declared, MAY_LOSE, quiet_s)
    assert (1, PATTERN, False, None) in [key for key, _err in broken] and unsettled == [], (broken, unsettled)


def test_the_run_reads_the_wait_of_the_client_and_prints_the_lost_event(monkeypatch, capsys):
    stock = [lost_cell(), cell(round_no=2)]
    stop = lambda: None  # noqa: E731
    stop.state = None
    monkeypatch.setattr(run_fakeweb.sites, "start", lambda *a: (A, O, stop))
    monkeypatch.setattr(profile_p2, "run_on_stock", lambda *a, **kw: stock)
    monkeypatch.setattr(profile_p2, "run_on_candidate", lambda *a, **kw: [cell(), cell(round_no=2)])
    monkeypatch.setattr(run_fakeweb.profile_p4, "read_stock_idle_quiet_s", lambda *a: 0.5)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(sync_playwright=None))
    code = run_fakeweb.main(["--binary", "x", "--patterns", PATTERN])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "STOCK UNSETTLED  %s round 1: the stock client lost its networkidle event: " % PATTERN in out


def test_the_cell_behind_a_double_excuses_the_lost_event_and_prints_it(monkeypatch, capsys):
    import test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e as behind
    monkeypatch.setattr(behind.profile_p4, "read_stock_idle_quiet_s", lambda *a: 0.5)
    assert behind._p2_problems([cell(), cell(round_no=2)], [lost_cell(), cell(round_no=2)], MAY_LOSE) == []
    assert "STOCK UNSETTLED  %s round 1: the stock client lost its networkidle event: " % PATTERN in capsys.readouterr().out


def test_a_hung_load_keeps_what_it_saw_as_data(state, monkeypatch):
    ticks = itertools.count()
    monkeypatch.setattr(profile_p2, "time", SimpleNamespace(perf_counter=lambda: float(next(ticks)), monotonic=lambda: 0.0, time=lambda: 0.0))
    page = Page(scenarios=[lambda p: load(state, p, lost=None)])
    the = the_load(cells_of(page))
    assert the.get("hung_facts") == {"committed": True, "timed_out": True, "open": [], "unheard": [], "received": None, "silence_s": 1.0, "aborted": None}, the
    page = Page(goto_error=Exception("Page.goto: net::ERR_ABORTED"))
    assert the_load(cells_of(page)).get("hung_facts") == {"committed": False, "timed_out": False, "open": [], "unheard": [], "received": None, "silence_s": None}


def test_a_candidate_cell_that_hung_is_a_fail_whether_stock_idled_hung_or_was_unsettled():
    ours = cell(idle=False, hung=HANG + "\nmore")
    for stock in (cell(), cell(idle=False, hung=HANG + "\nmore"), cell(idle=False, in_flight=LOST)):
        fails, _broken, _unsettled = profile_p2.verdict([ours], [stock], DECLARED, MAY_LOSE)
        assert [key for key, _err in fails] == [(1, PATTERN, False, None)], stock


def test_the_run_prints_what_the_client_heard_and_the_site_saw_under_a_hung_cell_and_is_red(capsys):
    hung = HANG + "\nthe wait that ended it: x\nrequests open per the client: none"
    stock, ours = [cell(idle=False, hung=hung)], [cell(idle=False, hung=hung)]
    fails, broken, unsettled = profile_p2.verdict(ours, stock, DECLARED, MAY_LOSE)
    args = argparse.Namespace(profile="p2", repetitions=1, out=None)
    code = run_fakeweb.finish_p2(args, [PATTERN], ours, stock, fails, broken, unsettled, MAY_LOSE)
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert "FAIL  round 1  %s: %s" % (PATTERN, HANG) in out and "BROKEN CONTROL  stock did not idle on %s round 1: %s" % (PATTERN, HANG) in out
    assert out.count("    the wait that ended it: x") == 2 and out.count("    requests open per the client: none") == 2


# what the fake server records, no browser -----------------------------------------------------------------------------------------------------------------------
def a_held_request(st, monkeypatch, peer_closes):
    """The handler of a request the page aborts (`delay=2000`), on a real socket pair whose other end is closed or not, with the clock and the delay virtual. Returns (its record, what it slept)."""
    ours, theirs = socket.socketpair()
    if peer_closes:
        theirs.close()
    slept = []
    clock = itertools.count(0.0, 0.001)
    monkeypatch.setattr(sites, "time", SimpleNamespace(time=lambda: 0.0, perf_counter=lambda: 0.0, monotonic=lambda: next(clock), sleep=slept.append))
    if not peer_closes:
        monkeypatch.setattr(sites, "select", SimpleNamespace(select=lambda r, w, x, t=None: ([], [], [])), raising=False)
    handler = object.__new__(sites.Handler)
    handler.headers = SimpleNamespace(get=lambda key, default=None: default)
    handler.client_address, handler.command, handler.path = ("127.0.0.1", 5), "GET", "/r?kind=json&delay=2000&id=cab6"
    handler.server, handler.connection = SimpleNamespace(state=st, idx=0), ours
    handler._send = lambda *args, **kw: None
    q = parse_qs("kind=json&delay=2000&id=cab6")
    try:
        handler._guard(lambda: handler._resource(q, A, O))
    finally:
        ours.close()
        if not peer_closes:
            theirs.close()
    return st.records[-1], slept


def test_the_server_notes_the_moment_it_saw_the_browser_close_the_connection_of_a_request_it_holds(state, monkeypatch):
    heard = []
    state.listeners = [lambda: heard.append(1)]
    rec, slept = a_held_request(state, monkeypatch, peer_closes=True)
    assert rec.get("m_peer_closed_seen") is not None, "the site did not note that the browser closed the connection it was holding"
    assert rec["m_done"] is not None and len(heard) >= 2, "the readers were told of the close and of the end of the handler: %d calls" % len(heard)
    assert slept and slept[0] > 0, "the answer still goes out after the whole delay of the page: %r" % slept


def test_the_server_notes_nothing_when_the_browser_keeps_its_end_open(state, monkeypatch):
    rec, _slept = a_held_request(state, monkeypatch, peer_closes=False)
    assert rec.get("m_peer_closed_seen") is None and rec["m_done"] is not None


def test_start_keeps_the_state_of_the_running_server_for_the_driver():
    origin, _other, stop = sites.start((0, 0))
    try:
        assert getattr(sites, "STATE", None) is stop.state
    finally:
        stop()


# the report of a hung load says what the site got of every request that is still open, and the cell behind a double prints it -------------------------------------
def test_the_message_of_a_hung_load_says_that_the_site_never_received_the_open_request(state):
    def never_reaches_the_site(page):
        load(state, page, lost=None)
        page.emit("request", Req(CAB6))

    page = Page(scenarios=[never_reaches_the_site])
    lines = the_load(cells_of(page))["hung"].splitlines()
    assert lines[7:] == ["at the site, %s: received 0, ended by its handler 0, closed by the browser 0" % CAB6.replace(O, "O").replace(A, "A")], lines


def test_the_cell_behind_a_double_prints_what_a_hung_load_saw():
    import test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e as behind
    hung = dict(cell(), idle=False, hung="neither\nthe wait that ended it: x\nat the site, O/cab: received 0", err="neither")
    ours = behind._p2_problems([hung], [cell()], MAY_LOSE)
    control = behind._p2_problems([cell()], [hung], MAY_LOSE)
    for row in (ours[0], control[0]):
        assert row.endswith("neither\n    the wait that ended it: x\n    at the site, O/cab: received 0"), row
