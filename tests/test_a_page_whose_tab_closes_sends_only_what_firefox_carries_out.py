"""A page whose tab the walk closes sends from its `pagehide` only the request that Firefox does carry out, and the walk waits for that one alone.

Run 50968541217 (`e2e (windows, part 3)`, step 10 of the user journey, tests/fakeweb/profile_p4.py): the walk closed the partner tab, the keep-alive POST of its `pagehide`
reached the site after 11 ms and the beacon never did, so the walk waited for it until the hang guard and was red ("15 of 16 expected reached the site in 120 s"). Firefox opens
the channel of a beacon through the process of the page: `HttpChannelParent::DoAsyncOpen` waits for the background channel of the child, and when the process is gone first
`ActorDestroy` fails the open and nothing is sent. The process of a page goes with its tab. A keep-alive fetch is carried out by the parent process (`FetchService`), and a page left
with a navigation still has its process, so there both requests are waited for as before.

The script of the site is run as it is served, in node, over a document that accepts everything. The tab, the context and the browser are fakes that lose the beacon of every page
whose tab closes: the losing case, built on purpose. Nothing is timed: a wait looks once at what the site has, and what is not there never comes.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import threading
from types import SimpleNamespace

import pytest

from fakeweb import journey_site, profile_p4

pytestmark = pytest.mark.unit

A, O = "http://127.0.0.1:8001", "http://localhost:8002"
HTML = "text/html; charset=utf-8"

#: Runs the noise of a page and reads what its `pagehide` sends, left with a navigation and then with its tab closed.
READ_THE_PAGEHIDE = """
const sent = [], listeners = {};
const any = new Proxy(function () {}, {
  get: (target, key) => key === Symbol.toPrimitive ? () => 'x' : any, set: () => true, apply: () => any, construct: () => any});
for (const [name, value] of Object.entries({
  window: globalThis, document: any, Image: any, setTimeout: () => 0, navigator: {sendBeacon: (url) => { sent.push('beacon ' + url); return true; }},
  addEventListener: (name, listener) => { (listeners[name] = listeners[name] || []).push(listener); },
  fetch: (url, options) => { sent.push(((options || {}).keepalive ? 'keepalive ' : 'fetch ') + url); return new Promise(() => {}); },
})) Object.defineProperty(globalThis, name, {value, configurable: true, writable: true});
%s
const leave = () => { sent.length = 0; (listeners.pagehide || []).forEach((listener) => listener({})); return [...sent]; };
const navigated = leave();
%s;
console.log(JSON.stringify({navigated, closed: leave()}));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_a_page_that_is_told_that_its_tab_closes_sends_the_keepalive_post_alone_and_any_other_sends_both():
    page = SimpleNamespace(noise=True, own=A, other=O, last_ms=600)
    script = journey_site.noise_script(page).replace("<script>", "").replace("</script>", "")
    told = getattr(profile_p4, "TAB_CLOSES", "(window.__tabCloses = true)")
    out = subprocess.run(["node", "-"], input=READ_THE_PAGEHIDE % (script, told), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    left = json.loads(out.stdout)
    beacon, post = "beacon %s/beacon?t=pagehide&n=1" % O, "keepalive %s/beacon?t=pagehide&n=2" % O
    assert left["navigated"] == [beacon, post]
    assert left["closed"] == [post], "a page whose tab closes sends a beacon, which goes out through a process that goes with the tab"


# the walk, with a browser that loses the beacon of every page whose tab closes -------------------------------------------------------------------------------
@pytest.fixture
def site(monkeypatch):
    state = journey_site.State()
    state.origins = [A, O]

    class LooksOnce(threading.Condition):
        """The wait of the walk on the site's events: a request that is not at the site when the walk looks never comes, so the guard is reached at once."""

        def wait_for(self, predicate, timeout=None):
            return bool(predicate())

    state.cond = LooksOnce()
    monkeypatch.setattr(journey_site, "STATE", state)
    monkeypatch.setattr(profile_p4, "install_route", lambda context: None)
    return state


def pagehide(state, *numbers):
    for n in numbers:
        state.record(0, "POST", "/beacon", {"t": ["pagehide"], "n": [str(n)]})


def served(state, path):
    """What the site records of a navigation it answered in this walk."""
    state.records.append({"ev": "request", "walk": state.walk, "step": state.step, "site": 0, "path": path, "status": 200, "ctype": HTML, "m_done": 1.0})


class Page:
    """A page that is idle at once and whose noise is done. `closes()`: its tab goes, and Firefox carries out the keep-alive POST of its `pagehide` and not the beacon."""

    def __init__(self, state, url, deaf=False):
        self.state, self.url, self.deaf, self.context = state, url, deaf, None

    def closes(self):
        if "noise=0" not in self.url:
            pagehide(self.state, 2)

    def close(self):
        self.context.pages.remove(self)
        self.closes()

    def click(self, selector):
        served(self.state, "/partner/8")

    def evaluate(self, expression):
        return None

    def inner_text(self, selector):
        return "Partner 8 (other origin)"

    def wait_for_selector(self, selector):
        pass

    def wait_for_load_state(self, state=None, timeout=None):
        pass

    def wait_for_function(self, expression, timeout=None):
        if self.deaf and "__tabCloses" in expression:
            raise Exception("Page.wait_for_function: Timeout %dms exceeded." % timeout)

    @property
    def _impl_obj(self):
        class Impl:
            async def wait_for_load_state(self, state=None, timeout=None):
                return None

        return Impl()

    def _sync(self, coro):
        return asyncio.run(coro)


class Context:
    def __init__(self, page, tab=None):
        self.page, self.tab, self.pages = page, tab, [page]
        page.context = self
        if tab is not None:
            tab.context = self

    def on(self, event, handler):
        pass

    def set_default_timeout(self, ms):
        pass

    def set_default_navigation_timeout(self, ms):
        pass

    def new_page(self):
        return self.page

    def expect_page(self):
        context = self

        class Opened:
            value = context.tab

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                context.pages.append(context.tab)
                return False

        return Opened()

    def close(self):
        for page in self.pages:
            page.closes()


def walk(monkeypatch, site, context, left_sends=(1, 2)):
    """A traced walk of two steps: the first opens two pages in the same tab (the first is left with a navigation, and `left_sends` is what it sends), the second is step 10, which opens the
    partner page in a new tab and closes it. Then the context closes with the second page."""
    def opened(journey):
        served(site, "/")
        pagehide(site, *left_sends)
        served(site, "/article/2")
        return journey.page, None

    monkeypatch.setattr(profile_p4, "STEPS", [("open", "s13_click_result"), ("target=_blank link, new tab", "s10_blank_tab")])
    monkeypatch.setattr(profile_p4.Journey, "s13_click_result", opened)
    return profile_p4.drive(SimpleNamespace(new_context=lambda: context), A, O, rounds=1, trace=True)


def test_the_walk_goes_on_when_the_browser_never_sends_the_beacon_of_the_tab_it_closed(site):
    tab = Page(site, O + "/partner/8")
    context = Context(Page(site, A + "/article/8"), tab)
    _tab, cleanup = profile_p4.Journey(context, context.page, A, O).s10_blank_tab()
    try:
        cleanup()
    except profile_p4.StageTimeout as exc:
        pytest.fail("the walk waits for a request that Firefox does not promise to send: %s" % exc)
    assert context.pages == [context.page] and [e["n"] for e in site.events] == ["2"]


def test_a_traced_walk_is_red_neither_for_the_beacon_of_the_tab_it_closed_nor_for_that_of_the_page_that_closes_with_the_context(site, monkeypatch):
    records = walk(monkeypatch, site, Context(Page(site, A + "/article/2"), Page(site, O + "/partner/8")))
    assert [(r["ok"], r["error"]) for r in records] == [(True, None)] * 2
    assert [e["n"] for e in site.events] == ["1", "2", "2", "2"], "the page left with a navigation, the closed tab, the page that closed with the context"


def test_the_wait_of_the_closed_tab_is_not_ended_by_a_request_another_page_sends_late(site):
    """The walk counts the request of the tab it closed (the site's origin, n=2), not any request that a `pagehide` sends: here the closed tab sends nothing and another page does."""

    class Late(Page):
        def closes(self):
            self.state.record(1, "POST", "/beacon", {"t": ["pagehide"], "n": ["2"]})       # reaches the other origin: a page of the site left earlier
            self.state.record(0, "POST", "/beacon", {"t": ["pagehide"], "n": ["1"]})       # a beacon of a page left earlier

    tab = Late(site, O + "/partner/8")
    context = Context(Page(site, A + "/article/8"), tab)
    _tab, cleanup = profile_p4.Journey(context, context.page, A, O).s10_blank_tab()
    with pytest.raises(profile_p4.StageTimeout, match="the closed tab: 0 of 1"):
        cleanup()


def test_a_walk_still_waits_for_both_requests_of_a_page_it_left_with_a_navigation(site, monkeypatch):
    """The tab that closes sends one request less; the page left with a navigation still has its process, and its beacon is still owed."""
    records = walk(monkeypatch, site, Context(Page(site, A + "/article/2"), Page(site, O + "/partner/8")), left_sends=(2,))
    assert records[-1]["ok"] is False and records[-1]["error"] == (
        "end of the walk: the pagehide requests of the documents the walk left: 2 of 3 expected reached the site in 120 s (hang guard)")


def test_a_page_that_could_not_be_told_that_it_closes_with_the_context_is_red(site, monkeypatch):
    records = walk(monkeypatch, site, Context(Page(site, A + "/article/2", deaf=True), Page(site, O + "/partner/8")))
    assert records[-1]["ok"] is False and records[-1]["error"] == (
        "end of the walk: a page could not be told that its tab closes: Page.wait_for_function: Timeout 120000ms exceeded.")
