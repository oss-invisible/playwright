"""Profile P4 of ci-release-18: a user journey over a small multi-page fake site, driven by the stock Playwright client.

One context, one page, 17 steps a person would make: click, hover, scroll, back, forward, a popstate filter, a
`target=_blank` tab, a download, a keyboard search, a sign-in with a wrong then the right password, sign out, "load more".
After every step the natural wait of the action runs, then the page declares its noise done, and then the step is decided by what the client hears,
never by a time: idle when the client reports `networkidle`; busy when a request held until a later step has started and not ended and every request
the site closed in the step has ended for the client too (`busy_now`); hung, and red, when neither comes within the hang guard (`decide`).
Every page also runs a deterministic ad noise (tests/fakeweb/journey_site.py), on timers after `load`. The walk leaves a page
(a click or a key that navigates, back or forward, closing a tab, the end of the walk) from one point, `Journey.leave`, and only
once the page has declared its noise done (`window.__noiseDone`): a page left halfway sends a different set of requests in every
run, for stock and for us alike. The verdict is "same outcome as stock
Firefox, step by step": ok, url, title, marker, cookie names, history length, open pages, idle and the step's own values,
with stock Firefox run by the same client in the same invocation. Chromium is not part of the verdict. Time is never compared.

Two pages stay "not idle" on purpose (a request held until the walk moves on, one of them a keepalive fetch): the client
must count every request that stock counts. Which steps those are is declared in tests/fakeweb/pages.json.
"""
from __future__ import annotations

import asyncio
import os
import pathlib
import re
import tempfile
import calendar
import collections
import contextlib
import time
from urllib.parse import parse_qs, urlsplit

from fakeweb import journey_site
import _reference_profile

BLOCKED = ("image", "media")
#: The guard against a HANG, not a measure of the speed of the machine: the deadline of every wait of the walk that has no time of its own
#: (the default of the context for actions and navigations, `expect_navigation`, hover, click, the wait for the noise, `wait_for_load_state`).
#: Such a wait exists only to find out that the browser has stopped; the walk's verdict never depends on how long a healthy browser takes.
#: Run 45176061220 (gate, Windows, network oracle): the runner was 3 to 4 times slower for about 100 s, and from the click to `load` the walk took
#: 15.7, 18.9 and 22.1 s in that launch (4.5 to 10.2 s on 480 pages in 6 runs), more than the 15 s this guard had: steps 2 and 3 of the
#: second round ended with "Timeout 15000ms exceeded", and a deadline meant for a hang became a leaf of the comparison (`steps/NN/ok`
#: and `error`). 120 s is far above anything a slow runner takes and far below the time the job has, so only a browser that has stopped reaches it.
#: The only wait of the walk that keeps its own time is the pause of the scroll (`s3_scroll_next`). The outcome of a step (idle, busy or hung) has no time of its own: it is decided
#: by events (`decide`), and a step that is neither is hung when this guard is reached. A press of back or forward waits for the client's answer (`_press`) and the requests a
#: page sends as it is left are waited for on the site's own events (`wait_for_pagehide_requests`), and each of them is red when this guard is reached, never gone past.
HANG_GUARD_MS = 120000
#: What a page of the site says once its noise is done (journey_site.DET_JS; at once on a page without noise).
NOISE_DONE = "window.__noiseDone === true"
#: What the walk tells a page before it closes its tab: from its `pagehide` it then sends the keep-alive POST and not the beacon (journey_site.DET_JS, stage 10), so the walk waits
#: for a request that Firefox does carry out. A beacon is opened through the process of the page (`HttpChannelParent::DoAsyncOpen` waits for the background channel of the child,
#: and `ActorDestroy` fails the open), and that process goes with the tab: run 50968541217 (Windows, step 10) had the POST after 11 ms and never the beacon. A keep-alive fetch
#: is carried out by the parent process (`FetchService`). A page left with a navigation keeps its process, and
#: sends both: that holds because the walk navigates within one site only (the partner site is opened in a tab of its own).
TAB_CLOSES = "(window.__tabCloses = true)"
FIELDS = ["ok", "url", "title", "marker", "cookies", "history_length", "pages", "idle"]


def pagehide_requests(walk=None, n=None, origin=None):
    """How many requests fired from a `pagehide` handler (`/beacon?t=pagehide`) the site has logged so far, in every walk or, with `walk`, in that walk; with `n` or `origin` ("A"
    the site, "O" the other origin), only the requests of that number that reached that origin."""
    with journey_site.STATE.lock:
        return sum(1 for e in journey_site.STATE.events
                   if e["path"] == "/beacon" and e["id"] == "pagehide" and (walk is None or e["walk"] == walk)
                   and (n is None or e["n"] == n) and (origin is None or e["origin"] == origin))


def wait_for_site(predicate, guard_ms):
    """True when `predicate()`, which reads the site's own record, is true; it waits on the site's condition (`State.cond`), which every event the site logs wakes, so the
    wait ends at the event. The only time is `guard_ms`, the hang guard: False if it was reached with the predicate still false."""
    state = journey_site.STATE
    with state.cond:
        return bool(state.cond.wait_for(predicate, timeout=guard_ms / 1000.0))


def wait_for_pagehide_requests(at_least, guard_ms=HANG_GUARD_MS, what="the pages the walk left", walk=None, n=None, origin=None):
    """Returns when the site has logged `at_least` requests fired from a `pagehide` handler (in `walk`, or in every walk), the event the walk waits for. When the hang guard is
    reached first it raises a StageTimeout that says how many came out of how many were expected, and red is what the walk makes of it, never going on."""
    if not wait_for_site(lambda: pagehide_requests(walk, n, origin) >= at_least, guard_ms):
        raise StageTimeout("the pagehide requests of %s: %d of %d expected reached the site in %g s (hang guard)" % (
            what, pagehide_requests(walk, n, origin), at_least, guard_ms / 1000))


def noisy_documents_left(j, walk):
    """How many documents with the noise the walk has left, from the site's own record of `walk`: the HTML answers to a
    navigation (`journey_site.NAVIGATION`, status 200, `text/html`, no `noise=0`) minus the pages of the context that are still open on the site."""
    state = journey_site.STATE
    with state.lock:
        records = list(state.records)
    served = sum(1 for r in records if r.get("ev") == "request" and r.get("walk") == walk and journey_site.NAVIGATION.match(r["path"])
                 and r.get("status") == 200 and (r.get("ctype") or "").startswith("text/html") and "noise=0" not in r["path"])
    try:
        still_open = sum(1 for p in j.ctx.pages if p.url.startswith((j.a, j.o)) and "noise=0" not in p.url)
    except Exception:
        still_open = 0
    return max(0, served - still_open)


def pagehide_requests_due(j, walk):
    """How many requests the documents with the noise that the walk has left send from their `pagehide`: two for each one left with a navigation (a beacon and a keep-alive POST),
    one for each tab the walk closed (the POST: TAB_CLOSES)."""
    return 2 * noisy_documents_left(j, walk) - j.noisy_tabs_closed


def install_route(context):
    context.route("**/*", lambda route: route.abort() if route.request.resource_type in BLOCKED else route.continue_())


class Tracer:
    """The requests the client has heard of and not yet heard the end of (kept for the report; never compared). With
    `events` (the runner's --trace) it also keeps every request event the client reports, per step, for the request-type check.
    With `log` (a list; a test that saves evidence when it fails gives it) it keeps, apart from that, one entry per event the client
    hears (request, response, requestfinished, requestfailed, and the page's own framenavigated / domcontentloaded / load), each with
    the step the walk is in (`self.step`, set by the walk), its wall time `t` and `time.perf_counter()` as `m`; it only listens.
    What the decision of a step reads (`busy_now`, `decide`): `heard`, the full URL of each request started and not ended; `ended`, how many ends of
    each URL were heard in each step (`(step, url)`); `last`, the last request event heard (kind, method, URL); `listeners`, zero-argument functions
    called after every request, requestfinished and requestfailed, once the state above is updated."""

    def __init__(self, context, events=False, log=None):
        self.open = {}
        self.heard = {}
        self.ended = collections.Counter()
        self.last = None
        self.listeners = []
        self.events = [] if events else None
        self.t0 = time.monotonic()
        self.log = log
        self.step = 0
        self.detail = {}
        context.on("request", self._started)
        context.on("requestfinished", lambda r: self._ended(r, "finished"))
        context.on("requestfailed", lambda r: self._ended(r, "failed"))
        if log is not None:
            context.on("response", self._answered)
            context.on("page", self._page_opened)

    def _started(self, r):
        self.open[r] = "%s %s" % (r.resource_type, r.url.split("/", 3)[-1][:70])
        self._event(r, "request")
        entry = self._logged(r, "request")
        if entry is not None:
            self.detail[r] = {k: entry[k] for k in ("step", "m", "type", "method", "url", "frame")}
        self.heard[r] = r.url
        self.last = ("request", r.method, r.url)
        self._notify()

    def _notify(self):
        for listener in list(self.listeners):
            listener()

    def _ended(self, r, kind):
        self.open.pop(r, None)
        self.detail.pop(r, None)
        self._event(r, kind)
        url = self.heard.pop(r, None) or r.url
        self.ended[(self.step, url)] += 1
        self.last = ("requestfinished" if kind == "finished" else "requestfailed", r.method, url)
        more = {}
        if kind == "failed" and self.log is not None:
            try:
                more["failure"] = str(r.failure)[:200]
            except Exception:
                more["failure"] = None
        self._logged(r, "requestfinished" if kind == "finished" else "requestfailed", **more)
        self._notify()

    def _event(self, r, kind):
        if self.events is not None:
            self.events.append({"ev": kind, "type": r.resource_type, "method": r.method,
                                "url": "/" + r.url.split("/", 3)[-1][:90], "t": round(time.monotonic() - self.t0, 3)})

    def _logged(self, r, kind, **more):
        """One entry of the log; a failure of the recording is never the client's (the walk goes on, the entry is missing)."""
        if self.log is None:
            return None
        try:
            try:
                frame = r.frame.url[:160]
            except Exception:
                frame = None
            entry = {"ev": kind, "step": self.step, "t": round(time.time(), 4), "m": round(time.perf_counter(), 6), "req": id(r),
                     "type": r.resource_type, "method": r.method, "url": r.url[:200], "frame": frame}
            entry.update(more)
            self.log.append(entry)
            return entry
        except Exception:
            return None

    def _answered(self, response):
        try:
            self._logged(response.request, "response", status=response.status)
        except Exception:
            pass

    def _page_opened(self, page):
        try:
            for name in ("framenavigated", "domcontentloaded", "load"):
                page.on(name, lambda arg, name=name: self._page_event(page, name, arg))
            self._page_event(page, "page", None)
        except Exception:
            pass

    def _page_event(self, page, name, arg):
        try:
            url = (arg.url if name == "framenavigated" else page.url)[:200]
        except Exception:
            url = None
        try:
            self.log.append({"ev": name, "step": self.step, "t": round(time.time(), 4), "m": round(time.perf_counter(), 6), "page": id(page), "url": url})
        except Exception:
            pass

    def snapshot(self):
        return sorted(self.open.values())[:12]

    def in_flight(self):
        """What the client counts as in flight now, with how long (`age_s`) and from which step (`step`); `log` only."""
        now = time.perf_counter()
        return [dict(d, age_s=round(now - d["m"], 3)) for d in sorted(self.detail.values(), key=lambda d: d["m"])]

    def take_events(self):
        taken, self.events = self.events, []
        return taken


class StageTimeout(Exception):
    """A wait of the walk reached the hang guard. Its first line (the one the verdict compares, `first_line`) names the wait and the page and
    the guard, and nothing that changes from run to run: two rounds that stop at the same place say the same words. The second line has
    the last request the site saw and when (seconds from the start of the wait, rounded): for the report, never compared."""


def is_playwright_timeout(exc):
    """A timeout of the Playwright client: its own class, or an error whose message says `Timeout Nms exceeded` (the fork's guard forbids importing the class)."""
    if type(exc).__name__ == "TimeoutError" and type(exc).__module__.startswith("playwright"):
        return True
    return re.search(r"\bTimeout \d+ms exceeded", str(exc)[:300]) is not None


def last_request_seen(began):
    """The last request the site logged, as `GET A/path, +2 s from the start of the wait`: the seconds from `began` (`time.time()` of the start of the wait), rounded; `none` before any."""
    state = journey_site.STATE
    if state is None:
        return "none"
    with state.lock:
        last = state.events[-1] if state.events else None
        t0 = state.t0
    if last is None:
        return "none"
    return "%s %s%s, %+d s from the start of the wait" % (last["method"], last["origin"], last["path"], round(t0 + last["t"] - began))


class Journey:
    #: The deadline of every wait without a time of its own (HANG_GUARD_MS); a test that makes a hang cheap gives a smaller one.
    hang_guard_ms = HANG_GUARD_MS
    #: How many tabs with the noise the walk has closed (`pagehide_requests_due`).
    noisy_tabs_closed = 0

    def __init__(self, context, page, a, o, hang_guard_ms=HANG_GUARD_MS):
        self.ctx, self.page, self.a, self.o = context, page, a, o
        self.hang_guard_ms = hang_guard_ms
        self.extra = {}

    def norm(self, url):
        return (url or "").replace(self.a, "A").replace(self.o, "O")

    # helpers -----------------------------------------------------------------
    def stage(self, name, fn, page=None):
        """Runs `fn` (a wait of the walk) and, if the client times out, raises a StageTimeout that says which wait (`name`), on which page
        (`page`, default the walk's page; normalized with `norm`) and the last request the site saw, in place of the client's "Timeout Nms exceeded".
        Any other error, and the StageTimeout of a wait inside this one, goes through unchanged."""
        began = time.time()
        try:
            return fn()
        except Exception as exc:
            explained = self.explain(exc, name, page, began)
            if explained is exc:
                raise
            raise explained from exc

    def explain(self, exc, name, page, began):
        """`exc` itself, or the StageTimeout that replaces it when it is a timeout of the client (see `stage`)."""
        if isinstance(exc, StageTimeout) or not is_playwright_timeout(exc):
            return exc
        try:
            url = (page or self.page).url
        except Exception:
            url = None
        return StageTimeout("%s did not finish in %g s (hang guard) on %s\nlast request the site saw: %s"
                            % (name, self.hang_guard_ms / 1000, self.norm(url) or "a page that is gone", last_request_seen(began)))

    def leave(self, act, page=None, closes=False):
        """The one point from which the walk leaves a page (`page`, default the walk's page): it waits until the page has declared its
        noise done (NOISE_DONE), then runs `act`, the click, the key, the back or forward, the close that leaves it. With `closes`, `act` closes the
        tab: the page is told so in the same wait, once its noise is done (TAB_CLOSES)."""
        pg = page or self.page
        ready = NOISE_DONE + " && " + TAB_CLOSES if closes else NOISE_DONE
        self.stage("noise done", lambda: pg.wait_for_function(ready, timeout=self.hang_guard_ms), page=pg)
        return act()

    def navigate(self, act, what="click", **expect):
        """Leave the page with `act` (a click, a key: `what` names it in a timeout) and wait for the navigation it starts (`expect`: of expect_navigation)."""
        def go():
            with self.page.expect_navigation(**{"timeout": self.hang_guard_ms, **expect}):
                self.stage(what, act)
        self.leave(lambda: self.stage("navigation to load", go))

    def nav_click(self, selector, hover_first=False):
        loc = self.page.locator(selector).first      # hover and click wait for the context's default: the hang guard (`drive`)
        if hover_first:
            self.stage("hover", loc.hover)
        self.navigate(loc.click, what="click")

    def expect_path(self, pattern):
        path = re.sub(r"^[A-Z]", "", self.norm(self.page.url))
        if not re.search(pattern, path):
            raise AssertionError("expected path %s, got %s" % (pattern, self.norm(self.page.url)))

    def keep_mark(self):
        self.page.evaluate("window.__keep = 1")

    def keep_check(self):
        if self.page.evaluate("window.__keep") != 1:
            raise AssertionError("the page navigated but should not have")

    def history_step(self, direction, max_presses=4, required=True):
        """Press back or forward like a person; if the client answered and the URL did not change, press again (up to `max_presses` times, a count and not a time). A press
        has no time of its own: it ends with the client's answer (`_press`), and one that never comes is a StageTimeout at the hang guard, which is the error of the step."""
        p = self.page
        before = p.url
        presses = 0
        for _ in range(max_presses):
            presses += 1
            self.leave(lambda: self._press(direction))
            if p.url != before:
                break
        self.extra["presses"] = presses
        if p.url == before:
            if required:
                raise AssertionError("%s did not change the URL after %d presses" % (direction, presses))
            return False
        self.stage("load state", lambda: p.wait_for_load_state("load", timeout=self.hang_guard_ms))
        return True

    def _press(self, direction):
        """One press of back or forward. It waits for the client's own answer, a navigation that committed or None (no history entry in that direction), and its only time is the
        hang guard: a client that does not answer is a StageTimeout (a step that fails), never a press that is given up and repeated, which would move the history again."""
        go = self.page.go_back if direction == "back" else self.page.go_forward
        return self.stage("%s press" % direction, lambda: go(wait_until="commit", timeout=self.hang_guard_ms))

    def type_in(self, selector, text):
        self.page.locator(selector).click()
        self.page.keyboard.type(text, delay=30)

    # steps: each returns (page_to_observe, cleanup or None) -----------------
    def s1_open_home(self):
        self.page.goto(self.a + "/")
        self.expect_path(r"^/")
        return self.page, None

    def s2_hover_click_teaser(self):
        self.nav_click("a.teaser >> nth=1", hover_first=True)
        self.expect_path(r"^/article/2")
        return self.page, None

    def s3_scroll_next(self):
        p = self.page
        p.mouse.move(640, 400)
        for _ in range(80):
            if p.evaluate("window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2"):
                break
            p.mouse.wheel(0, 600)
            p.wait_for_timeout(60)
        self.extra["scrolled"] = bool(p.evaluate("window.scrollY > 0"))
        self.nav_click("#next")
        self.expect_path(r"^/article/3")
        return p, None

    def s4_back(self):
        self.history_step("back")
        self.expect_path(r"^/article/2")
        return self.page, None

    def s5_back_home(self):
        self.history_step("back")
        self.expect_path(r"^/($|\?)")
        return self.page, None

    def s6_forward(self):
        if not self.history_step("forward", max_presses=2, required=False):
            self.extra["forward_available"] = False
            self.nav_click("a.teaser >> nth=1")
        self.expect_path(r"^/article/2")
        return self.page, None

    def s7_nav_category(self):
        self.nav_click("#nav-category")
        self.expect_path(r"^/category/world")
        return self.page, None

    def s8_filter_popstate(self):
        p = self.page
        self.keep_mark()
        p.click("#sort-new")
        p.wait_for_selector("#list[data-sort=new]")
        p.click("#sort-top")
        p.wait_for_selector("#list[data-sort=top]")
        self.extra["top_first"] = p.inner_text("#list a.item >> nth=0")
        p.go_back()
        p.wait_for_selector("#list[data-sort=new]")
        self.keep_check()
        self.extra["new_first"] = p.inner_text("#list a.item >> nth=0")
        if "sort=new" not in p.url:
            raise AssertionError("popstate did not restore the URL: " + self.norm(p.url))
        return p, None

    def s9_category_article(self):
        self.nav_click("#list a.item >> nth=0")
        self.expect_path(r"^/article/")
        return self.page, None

    def s10_blank_tab(self):
        with self.ctx.expect_page() as info:
            self.page.click("#partner")
        tab = info.value
        self.stage("load state", lambda: tab.wait_for_load_state("load", timeout=self.hang_guard_ms), page=tab)
        tab.wait_for_selector("#marker")
        self.extra["pages_when_open"] = len(self.ctx.pages)
        if "Partner" not in tab.inner_text("#marker"):
            raise AssertionError("unexpected marker in the new tab")

        noisy = "noise=0" not in tab.url

        def cleanup():
            # The POST of the closed tab alone: its page is on the other origin, so its pagehide sends to the site (origin "A"), with n=2. A request another page sends late is not it.
            before = pagehide_requests(n="2", origin="A")
            self.leave(tab.close, page=tab, closes=True)
            if noisy:
                # The closed tab's pagehide sends one request, the keep-alive POST (TAB_CLOSES), that reaches the server after close() has returned. The walk goes on to the
                # next step when the server has it, so it is a request of THIS step: with no wait what the tab sent landed in the next step in most walks and in this one in
                # some (A/A run 44982522362, Windows seed 6). An event of the site, not a delay; the guard reached is a red step ("cleanup: ...").
                self.noisy_tabs_closed += 1
                wait_for_pagehide_requests(before + 1, self.hang_guard_ms, "the closed tab", n="2", origin="A")
            self.extra["pages_after_close"] = len(self.ctx.pages)

        return tab, cleanup

    def s11_download(self):
        with self.page.expect_download() as info:
            self.page.click("#download")
        dl = info.value
        fd, path = tempfile.mkstemp(suffix=".txt", prefix="journey_dl_")
        os.close(fd)
        try:
            dl.save_as(path)
            size = os.path.getsize(path)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        self.extra["download_name"] = dl.suggested_filename
        self.extra["download_size"] = size
        if size <= 0:
            raise AssertionError("empty download")
        return self.page, None

    def s12_search(self):
        p = self.page
        self.nav_click("#nav-search")
        self.expect_path(r"^/search")
        self.keep_mark()
        p.click("#search-submit")
        p.wait_for_selector("#msg")
        self.keep_check()
        self.type_in("#q", "quiet morning")
        self.navigate(lambda: p.keyboard.press("Enter"), what="key press")
        p.wait_for_selector("#qshow")
        self.extra["qshow"] = p.inner_text("#qshow")
        self.extra["results"] = p.locator("a.result").count()
        if self.extra["qshow"] != "quiet morning" or self.extra["results"] < 1:
            raise AssertionError("bad search results page")
        return p, None

    def s13_click_result(self):
        self.nav_click("a.result >> nth=0")
        self.expect_path(r"^/article/")
        return self.page, None

    def s14_signin(self):
        p = self.page
        self.nav_click("#nav-signin")
        self.expect_path(r"^/signin")
        self.type_in("#user", journey_site.USER)
        self.type_in("#pass", "not-the-password")
        self.navigate(lambda: p.keyboard.press("Enter"), what="key press")
        p.wait_for_selector("#error")
        self.extra["error"] = p.inner_text("#error")
        self.type_in("#pass", journey_site.PASSWORD)
        self.navigate(lambda: p.keyboard.press("Enter"), what="key press", url=re.compile(r"/account"))
        self.expect_path(r"^/account")
        self.extra["user"] = p.inner_text("#user")
        return p, None

    def s15_logo_account(self):
        self.nav_click("#logo")
        self.expect_path(r"^/($|\?)")
        self.nav_click("#nav-account")
        self.expect_path(r"^/account")
        self.extra["user"] = self.page.inner_text("#user")
        return self.page, None

    def s16_signout(self):
        self.nav_click("#signout")
        self.expect_path(r"^/($|\?)")
        self.nav_click("#nav-account")
        self.expect_path(r"^/signin")
        return self.page, None

    def s17_load_more(self):
        p = self.page
        self.nav_click("#logo")
        self.expect_path(r"^/($|\?)")
        before = p.locator("a.teaser").count()
        self.keep_mark()
        p.click("#loadmore")
        p.wait_for_function("document.querySelectorAll('a.teaser').length >= %d" % (before + 3))
        self.keep_check()
        self.extra["teasers"] = [before, p.locator("a.teaser").count()]
        return p, None


STEPS = [
    ("open home", "s1_open_home"),
    ("hover and click a teaser", "s2_hover_click_teaser"),
    ("scroll to the bottom, next article", "s3_scroll_next"),
    ("back", "s4_back"),
    ("back to home", "s5_back_home"),
    ("forward", "s6_forward"),
    ("nav Category", "s7_nav_category"),
    ("filter twice, back (popstate)", "s8_filter_popstate"),
    ("click an article from the category", "s9_category_article"),
    ("target=_blank link, new tab", "s10_blank_tab"),
    ("download summary", "s11_download"),
    ("search: empty, then keyboard + Enter", "s12_search"),
    ("click a result", "s13_click_result"),
    ("sign in: wrong then right password", "s14_signin"),
    ("logo, then Account (cookie kept)", "s15_logo_account"),
    ("sign out, then Account lands on sign in", "s16_signout"),
    ("load more on home", "s17_load_more"),
]


def first_line(exc):
    text = str(exc).strip()
    return (text.splitlines()[0] if text else repr(exc))[:300]


def snapshot(j, pg, rec):
    for key, expr in (
        ("title", "document.title"),
        ("marker", "(document.getElementById('marker') || {}).textContent || null"),
        ("cookies", "document.cookie.split(';').map((s) => s.trim().split('=')[0]).filter(Boolean).sort()"),
        ("history_length", "history.length"),
    ):
        try:
            rec[key] = pg.evaluate(expr)
        except Exception as exc:
            rec[key] = None
            rec.setdefault("snapshot_error", first_line(exc))
    rec["url"] = j.norm(pg.url)


def _hold_until(url):
    """K of a request whose URL path is `/hold` with the query `until=K` (the site holds it until the walk reaches step K); None for any other URL."""
    try:
        parts = urlsplit(url)
        if parts.path != "/hold":
            return None
        return int(parse_qs(parts.query).get("until", [""])[0])
    except ValueError:
        return None


def busy_now(tracer, n, walk, state):
    """Whether step `n` of `walk` is busy by what the client has heard so far. Returns `(busy, detail)`. Busy is both of:

    (a) the client has heard the start of a request held until a later step (`/hold?...&until=K`, K > n) and has not heard its end;
    (b) every request the site CLOSED during this step of this walk (`state.records`, `ev == "request"`, `m_done` set, the same `walk` and `step`) has had its end heard by the
        client during this step, URL by URL as a multiset: for each URL, the closed count is at most the ends heard (`tracer.ended[(n, url)]`).

    A URL that ends with `/favicon.ico` is left out of (b): Playwright never counts a favicon request (driver 1.61.0, `coreBundle.js`: `_isFavicon = url.endsWith("/favicon.ico") ||
    redirectedFrom?._isFavicon`), so its end is never part of what the client's `networkidle` waits for, and the site's record of it must not be either.
    `detail` is `{"holds": URLs of (a), "unheard": [(URL, closed, ends heard)] of (b)}`; it is what a hung step reports."""
    holds = sorted(url for url in tracer.heard.values() if (_hold_until(url) or 0) > n)
    with state.lock:
        records = list(state.records)
    closed = collections.Counter()
    for rec in records:
        if rec.get("ev") == "request" and rec.get("walk") == walk and rec.get("step") == n and rec.get("m_done") is not None:
            url = state.origins[rec["site"]] + rec["path"]
            if not url.endswith("/favicon.ico"):
                closed[url] += 1
    unheard = sorted((url, count, tracer.ended[(n, url)]) for url, count in closed.items() if count > tracer.ended[(n, url)])
    return bool(holds) and not unheard, {"holds": holds, "unheard": unheard}


async def _race(page_impl, tracer, n, walk, state, guard_ms):
    """Idle or busy, whichever becomes true first: `"idle"` when `networkidle` arrives, `"busy"` when `busy_now`. `page_impl` is the impl object of the client page
    (`page._impl_obj`, the way tests/_goto_progress.py reaches it). The busy arm is evaluated at the start and then after every request event the Tracer hears, and the idle arm is
    the client's own wait, whose only time is the hang guard. An error of the idle wait (the guard included) is raised unless busy was first."""
    loop = asyncio.get_running_loop()
    busy = loop.create_future()
    order = []

    def check():
        if busy.done():
            return
        try:
            yes, _detail = busy_now(tracer, n, walk, state)
        except Exception as exc:
            busy.set_exception(exc)
            return
        if yes:
            busy.set_result(True)

    idle = asyncio.ensure_future(page_impl.wait_for_load_state(state="networkidle", timeout=guard_ms))
    idle.add_done_callback(lambda _f: order.append("idle"))
    busy.add_done_callback(lambda _f: order.append("busy"))
    tracer.listeners.append(check)
    try:
        check()
        await asyncio.wait({idle, busy}, return_when=asyncio.FIRST_COMPLETED)
        first = order[0] if order else ("busy" if busy.done() else "idle")
        if first == "busy":
            busy.result()
            return "busy"
        idle.result()
        return "idle"
    finally:
        tracer.listeners.remove(check)
        if not idle.done():
            idle.cancel()
            await asyncio.wait({idle})
        if not idle.cancelled():
            idle.exception()                # read, so that it is never reported as lost
        if busy.done() and not busy.cancelled():
            busy.exception()
        else:
            busy.cancel()


def timed_out(exc):
    """True when a wait ended because its time ran out (the hang guard), as the client words it."""
    return bool(re.search(r"Timeout \d+ms exceeded", first_line(exc)))


def at_the_site(urls, records, origins, norm):
    """One line per URL of `urls`: how many times the site received it, how many of those its handler ended and on how many it saw the browser close the connection. A URL the site never
    received says 0: the request is between the browser and the site, not at the site."""
    lines = []
    for url in sorted(set(urls)):
        same = [r for r in records if r.get("ev") == "request" and origins[r["site"]] + r["path"] == url]
        lines.append("at the site, %s: received %d, ended by its handler %d, closed by the browser %d" % (
            norm(url), len(same), sum(r.get("m_done") is not None for r in same), sum(r.get("m_peer_closed_seen") is not None for r in same)))
    return lines


def hung_facts(j, n, tracer, walk, state, noise_seen, exc):
    """What a hung step saw, as data: `hung_message` prints it and `judge` reads it (never compared, not in FIELDS)."""
    try:
        _busy, detail = busy_now(tracer, n, walk, state)
    except Exception as problem:
        detail = {"holds": ["not readable: %s" % first_line(problem)], "unheard": []}
    with state.lock:
        records = [r for r in state.records if r.get("walk") == walk]
    at_site = at_the_site(list(tracer.heard.values()) + [u for u, _c, _e in detail["unheard"]], records, state.origins, j.norm)
    return {"noise_done": noise_seen, "timed_out": timed_out(exc), "open": list(tracer.snapshot()), "at_site": at_site,
            "holds": [j.norm(u) for u in detail["holds"]], "unheard": [[j.norm(u), c, e] for u, c, e in detail["unheard"]]}


def hung_message(j, pg, n, tracer, facts, exc):
    """The report of a hung step. The first line names the step's page and the guard and nothing that changes between runs; the others say what the client saw
    (`facts`, `hung_facts`)."""
    try:
        url = pg.url
    except Exception:
        url = None
    lines = ["neither networkidle nor a held request after %g s (hang guard) on %s" % (j.hang_guard_ms / 1000, j.norm(url) or "a page that is gone")]
    last = tracer.last
    lines += [
        "window.__noiseDone seen true: %s" % ("yes" if facts["noise_done"] else "no"),
        "the wait that ended it: %s" % first_line(exc),
        "requests open per the client: %s" % ("; ".join(facts["open"]) or "none"),
        "holds open until a later step: %s" % ("; ".join(facts["holds"]) or "none"),
        "closed by the site in this step, end not heard by the client: %s" % (
            "; ".join("%s (closed %d, ends heard %d)" % (u, c, e) for u, c, e in facts["unheard"]) or "none"),
        "last request event the client heard: %s" % ("none" if last is None else "%s %s %s" % (last[0], last[1], j.norm(last[2]))),
        *facts.get("at_site", []),
    ]
    return "\n".join(lines)


def decide(j, tracer, pg, n, walk, state):
    """The outcome of step `n`: `("idle" | "busy", None, None)`, or `(None, message, facts)` when the step is hung. It waits for the page's noise to be declared done (as `Journey.leave`
    does), then races idle against busy (`_race`); a failure of either wait, or of the race, is a hung step with the message of `hung_message`."""
    noise_seen = False
    try:
        j.stage("noise done", lambda: pg.wait_for_function(NOISE_DONE, timeout=j.hang_guard_ms), page=pg)
        noise_seen = True
        return pg._sync(_race(pg._impl_obj, tracer, n, walk, state, j.hang_guard_ms)), None, None
    except Exception as exc:
        facts = hung_facts(j, n, tracer, walk, state, noise_seen, exc)
        return None, hung_message(j, pg, n, tracer, facts, exc), facts


def outcome_word(rec):
    """`idle`, `busy`, `hung` or `not measured` (the action failed, nothing was decided): how a step's record is printed."""
    if rec.get("hung"):
        return "hung"
    if rec.get("idle") is None:
        return "not measured"
    return "idle" if rec["idle"] else "busy"


def run_round(j, tracer, round_no, step_log=None):
    """`step_log`, a list (default None: nothing kept), receives each step's record as soon as it is done, with the moments of the step
    (`m_*`: time.perf_counter(), the scale of the client log and of the site's record) and what the client counted as in flight when
    the step was decided: for a test that saves evidence when it fails. Never compared."""
    out = []
    walk = journey_site.STATE.begin_walk()      # the site tags what it sees with the walk, stock and ours both use steps 1..N
    for n, (name, method) in enumerate(STEPS, 1):
        j.extra = {}
        tracer.step = n
        m_before_set_step = time.perf_counter()
        journey_site.STATE.set_step(n)      # a held response of the site is released when the walk reaches its step
        rec = {"round": round_no, "n": n, "name": name, "ok": False, "error": None}
        if step_log is not None:
            rec["m_step_start"], rec["t_step_start"] = round(m_before_set_step, 6), round(time.time(), 4)
        t0 = time.monotonic()
        pg, cleanup = j.page, None
        began = time.time()
        try:
            pg, cleanup = getattr(j, method)()
            rec["ok"] = True
        except Exception as exc:
            # a wait that has no stage of its own (a selector, a download, a tab) is named by the client's call: `Page.wait_for_selector`
            exc = j.explain(exc, first_line(exc).split(": Timeout", 1)[0][:60], None, began)
            rec["error"] = first_line(exc)
            if isinstance(exc, StageTimeout):
                rec["error_detail"] = str(exc)
        if step_log is not None:
            rec["m_action_end"] = round(time.perf_counter(), 6)
        if not rec["ok"]:       # the action failed: there is no page to wait on, so nothing is decided and nothing is waited for (not a hang either: the row is red by its `error`)
            rec["idle"], rec["not_measured"] = None, "not measured: the action failed: " + rec["error"]
            if step_log is not None:
                rec["idle_error"] = rec["not_measured"]
        else:
            outcome, message, facts = decide(j, tracer, pg, n, walk, journey_site.STATE)
            if outcome is None:       # neither idle nor busy: never one of them, and red (`verdict`)
                rec["idle"], rec["hung"], rec["hung_facts"] = None, message, facts
                if step_log is not None:
                    rec["idle_error"] = message.splitlines()[0]
            else:
                rec["idle"] = outcome == "idle"
        rec["open_at_idle_end"] = tracer.snapshot()      # for the report, not compared
        if step_log is not None:
            rec["m_idle_end"], rec["t_idle_end"] = round(time.perf_counter(), 6), round(time.time(), 4)
            rec["in_flight_at_idle_end"] = tracer.in_flight()
        if tracer.events is not None:
            rec["client_events"] = tracer.take_events()
        snapshot(j, pg, rec)
        rec["pages"] = len(j.ctx.pages)
        rec["extra"] = dict(j.extra)
        if cleanup:
            try:
                cleanup()
            except Exception as exc:
                rec["ok"] = False
                rec["error"] = rec["error"] or ("cleanup: " + first_line(exc))
        rec["seconds"] = round(time.monotonic() - t0, 2)
        out.append(rec)
        if step_log is not None:
            step_log.append(rec)
    # The walk ends: the context then closes its last page, which is left like every other one, once its noise is done.
    if out and out[-1]["ok"]:
        try:
            j.leave(lambda: None)
        except Exception as exc:
            out[-1]["ok"] = False
            out[-1]["error"] = "end of the walk: " + first_line(exc)
    if tracer.events is not None:
        # read once, at the end: a request fired on pagehide reaches the server after its step's own work is done. The walk waits for the event: the site has the requests
        # that each document it left sends (`pagehide_requests_due`, from the site's own record). The guard reached is red, with how many came out of how many.
        try:
            wait_for_pagehide_requests(pagehide_requests_due(j, walk), j.hang_guard_ms, "the documents the walk left", walk=walk)
        except StageTimeout as exc:
            if out:
                out[-1]["ok"] = False
                out[-1]["error"] = out[-1]["error"] or ("end of the walk: " + first_line(exc))
        for rec in out:
            rec["server_events"] = journey_site.STATE.events_of(walk, rec["n"])
    return out


def drive(browser, origin_a, origin_o, rounds=1, trace=False, client_log=None, step_log=None, hang_guard_ms=HANG_GUARD_MS):
    """`rounds` walks, each in a fresh context and a fresh page. Returns the step records. `trace`: keep, per step, the request
    events the client reported and the hits the server saw (for the report; never compared). `client_log` and `step_log`, two lists
    (default None: nothing kept), are filled as the walk goes with what the client heard (`Tracer`) and with each step's record
    (`run_round`): for a test that saves evidence when it fails. `hang_guard_ms`: HANG_GUARD_MS; only a test of the guard gives another."""
    records = []
    for r in range(1, rounds + 1):
        context = browser.new_context()
        try:
            context.set_default_timeout(hang_guard_ms)
            context.set_default_navigation_timeout(hang_guard_ms)
            install_route(context)
            tracer = Tracer(context, events=trace, log=client_log)
            page = context.new_page()
            records += run_round(Journey(context, page, origin_a, origin_o, hang_guard_ms), tracer, r, step_log)
        finally:
            # Every page of the site still open with its noise closes with the context: it is told so first (TAB_CLOSES) and sends one request from its pagehide, the
            # keep-alive POST, which reaches the server after close() has returned. The walk returns when the server has one for each page, so they are the requests of the
            # last step: with no wait one of them landed after the walk, in the lab's "end" (run 47209890618, Windows seed 2). An event, not a delay.
            late, leaving = None, 0
            try:
                still_open = [p for p in context.pages if p.url.startswith((origin_a, origin_o)) and "noise=0" not in p.url]
            except Exception:
                still_open = []
            for p in still_open:
                try:
                    p.wait_for_function(TAB_CLOSES, timeout=hang_guard_ms)
                    leaving += 1
                except Exception as exc:        # red and not silent; what such a page sends is not known, so it is not waited for
                    late = late or StageTimeout("a page could not be told that its tab closes: " + first_line(exc))
            before = pagehide_requests() if leaving else 0
            try:
                context.close()
            except Exception:
                leaving = 0
            if leaving:
                try:
                    wait_for_pagehide_requests(before + leaving, hang_guard_ms, "the pages of the context that closed")
                except StageTimeout as exc:
                    late = late or exc
        if late is not None and records:        # red, with how many came out of how many or the page that could not be told (the records are the walk's, in hand only here)
            records[-1]["ok"] = False
            records[-1]["error"] = records[-1]["error"] or ("end of the walk: " + first_line(late))
    return records


#: The engine's own log of where a mouse event goes, the same for stock Firefox and for ours (one file per process): `apz.inputqueue` and
#: `apz.child` say whether the event left the parent for the content process and how the content process took it, `MouseBoundaryEvents`
#: says whether the content process turned it into the page's mouse events. Run 45668588036 lost the first mousemove to a page whose
#: BrowsingContext had just been replaced (no ack in 5 s, the content process alive): with both legs logged, "differs from stock" is read
#: from the two logs side by side. A diagnostic no page reads.
INPUT_LOG = "timestamp,apz.inputqueue:4,apz.child:4,MouseBoundaryEvents:4"

#: The engine's log of each document load the parent opens (`DocumentChannel`, netwerk/ipc/DocumentLoadListener.cpp) and of what session
#: history does with it (`SessionHistory`, docshell/base/nsDocShell.cpp), the same for stock Firefox and for ours, one file per process. A
#: diagnostic no page reads (MOZ_LOG only changes what the engine writes). `nsDocShell` is not used because Firefox logs its loads only in
#: debug builds.
NAVIGATION_LOG = "timestamp,SessionHistory:5,DocumentChannel:5"

#: What the client's driver logs: every call of the client and every protocol message to and from the browser, written by the driver itself
#: to the file named by DEBUG_FILE (playwright 1.61.0 driver, DebugLogger). `DEBUG_COLORS=0` keeps the ISO UTC time at the head of each
#: line, which `split_by_round` reads. A log of the client process, outside the browser.
CLIENT_LOG = "pw:api,pw:protocol"


@contextlib.contextmanager
def _engine_log(leg, moz_log_dir=None, evidence_dir=None):
    """While the browser of `leg` is launched: MOZ_LOG = the modules of INPUT_LOG when `moz_log_dir` is given, plus those of NAVIGATION_LOG
    when `evidence_dir` is given (`timestamp` once), into `<evidence_dir or moz_log_dir>/<leg>/engine%PID` (Firefox writes one file per
    process); nothing when both are None. The environment is put back as it was. Yields the folder, or None."""
    if moz_log_dir is None and evidence_dir is None:
        yield None
        return
    modules = []
    for log in ([INPUT_LOG] if moz_log_dir is not None else []) + ([NAVIGATION_LOG] if evidence_dir is not None else []):
        modules += [m for m in log.split(",") if m not in modules]
    folder = os.path.join(str(evidence_dir if evidence_dir is not None else moz_log_dir), leg)
    os.makedirs(folder, exist_ok=True)
    saved = {name: os.environ.get(name) for name in ("MOZ_LOG", "MOZ_LOG_FILE")}
    os.environ["MOZ_LOG"], os.environ["MOZ_LOG_FILE"] = ",".join(modules), os.path.join(folder, "engine%PID")
    try:
        yield folder
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


@contextlib.contextmanager
def _client_log(evidence_dir, leg):
    """While the driver of the client starts (it copies `os.environ` when it starts): DEBUG = CLIENT_LOG, DEBUG_FILE =
    `<evidence_dir>/<leg>/client.log` and DEBUG_COLORS = 0. Nothing when `evidence_dir` is None. The three names are put back exactly as
    they were, so the browsers launched afterwards never get them."""
    if evidence_dir is None:
        yield None
        return
    folder = os.path.join(str(evidence_dir), leg)
    os.makedirs(folder, exist_ok=True)
    names = ("DEBUG", "DEBUG_FILE", "DEBUG_COLORS")
    saved = {name: os.environ.get(name) for name in names}
    os.environ["DEBUG"], os.environ["DEBUG_FILE"], os.environ["DEBUG_COLORS"] = CLIENT_LOG, os.path.join(folder, "client.log"), "0"
    try:
        yield folder
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def run_on_candidate(sync_playwright, binary, origin_a, origin_o, rounds=1, moz_log_dir=None, evidence_dir=None, **kw):
    """Our engine, served over the Playwright WebSocket and driven by the stock client. `moz_log_dir`: the input log of the engine goes to
    `<moz_log_dir>/candidate/` (INPUT_LOG). `evidence_dir`: the navigation log of the engine (NAVIGATION_LOG) and the log of the client's
    driver (CLIENT_LOG) go to `<evidence_dir>/candidate/` (the folder of `moz_log_dir` when `evidence_dir` is the same)."""
    from invisible_playwright._juggler.remote import launch_server

    with _engine_log("candidate", moz_log_dir, evidence_dir):
        server = launch_server(headless=True, binary_path=binary, locale="en-US", timezone="Europe/Rome")
    try:
        with _client_log(evidence_dir, "candidate"):
            pw = sync_playwright().start()
        try:
            browser = pw.firefox.connect(server.ws_endpoint)
            try:
                return drive(browser, origin_a, origin_o, rounds, **kw)
            finally:
                browser.close()
        finally:
            pw.stop()
    finally:
        server.close()


def run_on_stock(sync_playwright, origin_a, origin_o, rounds=1, moz_log_dir=None, evidence_dir=None, **kw):
    """Stock Firefox (the client's own build) driven by the stock client. `moz_log_dir`: its input log goes to `<moz_log_dir>/stock/`
    (INPUT_LOG). `evidence_dir`: its navigation log (NAVIGATION_LOG) and the log of the client's driver (CLIENT_LOG) go to
    `<evidence_dir>/stock/`."""
    with _client_log(evidence_dir, "stock"):
        pw = sync_playwright().start()
    try:
        with _engine_log("stock", moz_log_dir, evidence_dir) as folder:
            # The explicit env carries MOZ_LOG and never DEBUG* (`_client_log` has already put the environment back); without `env` the
            # driver would give the browser the environment it started with, and MOZ_LOG set after that would not reach it.
            browser = pw.firefox.launch(env=dict(os.environ), firefox_user_prefs=_reference_profile.prefs()) if folder else pw.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
        try:
            return drive(browser, origin_a, origin_o, rounds, **kw)
        finally:
            browser.close()
    finally:
        pw.stop()


_LOG_TIME = re.compile(rb"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(\.\d+)?")


def split_by_round(folder, step_records):
    """Cut each log of one leg (every regular file directly in `folder`: the client's `client.log` and the engine's `engine<PID>` files)
    into `<folder>/round<N>/<same name>`. A line goes to the round whose step 1 had started at the line's time (`t_step_start`, epoch
    seconds, of the record with `n == 1` of each `round` in `step_records`), `round0` for the lines before the first round (the launch); a
    line with no time at its head (a continuation) goes with the line before it. The time at the head is read as UTC, either the client's
    `2026-12-17T21:33:02.123Z ...` or the engine's `2026-12-17 21:33:02.123456 UTC - ...`. The files are read and written by line, in bytes. A
    whole file is removed once its pieces are written; a file that cannot be cut stays whole. Never raises. Returns `{name: sorted list
    of the rounds written}`."""
    starts = sorted((rec["t_step_start"], rec["round"]) for rec in step_records
                    if rec.get("n") == 1 and isinstance(rec.get("t_step_start"), (int, float)) and isinstance(rec.get("round"), int))
    out = {}
    if not starts:
        return out
    try:
        names = sorted(e.name for e in os.scandir(folder) if e.is_file(follow_symlinks=False))
    except OSError:
        return out
    for name in names:
        path = os.path.join(folder, name)
        pieces = {}
        try:
            current = 0
            with open(path, "rb") as src:
                for line in src:
                    m = _LOG_TIME.match(line)
                    if m:
                        t = calendar.timegm(tuple(int(g) for g in m.groups()[:6])) + float(m.group(7) or 0)
                        current = 0
                        for began, rnd in starts:
                            if t >= began:
                                current = rnd
                    if current not in pieces:
                        os.makedirs(os.path.join(folder, "round%d" % current), exist_ok=True)
                        pieces[current] = open(os.path.join(folder, "round%d" % current, name), "wb")
                    pieces[current].write(line)
            for piece in pieces.values():
                piece.close()
            os.remove(path)
            out[name] = sorted(pieces)
        except OSError:
            continue
        finally:
            for piece in pieces.values():
                try:
                    piece.close()
                except OSError:
                    pass
    return out


def _flat(rec):
    flat = {f: rec.get(f) for f in FIELDS}
    for k, v in (rec.get("extra") or {}).items():
        flat["extra." + k] = v
    return flat


def synthesize_stock(candidate, not_idle_steps):
    """Stock as pages.json declares it: every step ok, idle everywhere except the declared steps. Only these two fields
    are then compared (the other fields are copied from the candidate, `hung` not: a step that hung on ours says nothing about stock)."""
    return [{k: v for k, v in dict(c, ok=True, idle=c["n"] not in not_idle_steps).items() if k not in ("hung", "hung_facts")} for c in candidate]


def verdict(candidate, stock, not_idle_steps):
    """Returns (fails, broken). fails: (round, step, field, stock value, candidate value) where the candidate differs from
    stock Firefox. broken: where stock is not what pages.json declares (a step failed, or idle is not as declared). The comparison
    alone: `judge` is what both programs call."""
    stock_by = {(s["round"], s["n"]): s for s in stock}
    fails, broken = [], []
    for c in candidate:
        s = stock_by.get((c["round"], c["n"]))
        if c.get("hung"):
            fails.append((c["round"], c["n"], "hung", None, c["hung"]))
        if s is None:
            fails.append((c["round"], c["n"], "step", "missing in stock", None))
            continue
        cf, sf = _flat(c), _flat(s)
        if c.get("hung") or s.get("hung"):
            cf.pop("idle", None), sf.pop("idle", None)      # a step that hung has no idle or busy: its `hung` row says it, and there is no outcome to compare
        for k in sorted(set(cf) | set(sf)):
            if cf.get(k) != sf.get(k):
                fails.append((c["round"], c["n"], k, sf.get(k), cf.get(k)))
    for s in stock:
        if s.get("hung"):       # its own row; `judge` asks `_lost_networkidle` of it too, with the facts of the hung step
            broken.append((s["round"], s["n"], "hung", s["hung"]))
        if not s["ok"]:
            broken.append((s["round"], s["n"], "ok", s["error"]))
        elif s.get("hung"):
            continue
        elif s["idle"] != (s["n"] not in not_idle_steps):
            broken.append((s["round"], s["n"], "idle", "idle=%s, declared %s" % (
                s["idle"], "not idle" if s["n"] in not_idle_steps else "idle")))
    return fails, broken


# The one exception to "stock is what pages.json declares" ------------------------------------------------------------------
# The stock client reports `networkidle` when no request has been open for a while. On a step declared idle it sometimes does not,
# although nothing is open and nothing has happened for many seconds (run 49135577921, step 13: 217 events, no request open, 9.7 s of
# silence before the limit; run 50956850522, step 17: hung for the 120 s of the guard): the client lost the event, which is a fault of
# the control and not of ours. Why, in its driver (`coreBundle.js`, per frame):
# 1. the timer of `_startNetworkIdleTimer` sets `_firedNetworkIdleSelf` and `_recalculateNetworkIdle` adds `networkidle` to `_firedLifecycleEvents`;
# 2. a request of the frame starts: `_inflightRequestStarted` calls `_stopNetworkIdleTimer`, which sets `_firedNetworkIdleSelf` back to false
#    and leaves `networkidle` among the fired events;
# 3. the request ends: `_inflightRequestFinished` calls `_startNetworkIdleTimer`, which returns at once because `networkidle` is already fired: no timer;
# 4. any frame changes state: `_recalculateNetworkIdle` finds `_firedNetworkIdleSelf` false and DELETES `networkidle`. Nothing gives it back until
#    that frame makes another request; if it is a child frame, the whole page is never idle again.

#: How long the stock client waits with no request in flight before it reports `networkidle`: read from the client's own driver,
#: `_startNetworkIdleTimer` of the frame (playwright 1.61.0: `playwright/driver/package/lib/coreBundle.js`, the `setTimeout(..., 500)` of
#: that method; in the sources `packages/playwright-core/src/server/frames.ts`). Never a number of ours.
#: `_EARLY_RETURN` and `_REMOVES` are the two halves of the fault above: a driver without either of them does not lose the event this
#: way, and `read_stock_idle_quiet_s` then gives no number, which turns the exception off.
_QUIET_TIMER = re.compile(r"_startNetworkIdleTimer\(\)\s*\{.{0,600}?setTimeout\(.{0,300}?\}\s*,\s*(\d+)\s*\)", re.S)
_EARLY_RETURN = re.compile(r'_startNetworkIdleTimer\(\)\s*\{.{0,200}?if\s*\(\s*this\._firedLifecycleEvents\.has\("networkidle"\)[^;{]{0,100}?\)\s*\{?\s*return\b', re.S)
_REMOVES = re.compile(r'_recalculateNetworkIdle\([^)]*\)\s*\{.{0,1000}?this\._firedLifecycleEvents\.delete\("networkidle"\)', re.S)


def read_stock_idle_quiet_s(driver_root=None):
    """The seconds the stock client waits, with no request open, before `networkidle`, read from the installed playwright package
    (`driver_root`, default the `driver` folder of the package); None when it cannot be read, or when the driver no longer has both halves
    of the fault (`_EARLY_RETURN`, `_REMOVES`). A None turns the exception off."""
    try:
        if driver_root is None:
            import importlib.util
            spec = importlib.util.find_spec("playwright")
            driver_root = pathlib.Path(spec.origin).parent / "driver"
        found = set()
        for path in sorted(pathlib.Path(driver_root).rglob("*.js")):
            text = path.read_text(encoding="utf-8", errors="replace")
            if "_startNetworkIdleTimer" in text:
                if _EARLY_RETURN.search(text) and _REMOVES.search(text):
                    found.update(int(m.group(1)) for m in _QUIET_TIMER.finditer(text))
        return found.pop() / 1000.0 if len(found) == 1 else None
    except Exception:
        return None


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _why_not_from_hung_facts(facts):
    """None when the facts of a hung step leave room for a lost `networkidle` event, else what says it is something else."""
    if not isinstance(facts, dict) or not all(isinstance(facts.get(k), list) for k in ("open", "holds", "unheard")) \
            or not all(isinstance(facts.get(k), bool) for k in ("noise_done", "timed_out")):
        return "the record of what the hung step saw is not whole"
    if not facts["noise_done"]:
        return "the noise of the page was never declared done"
    if not facts["timed_out"]:
        return "the wait did not end at the hang guard"
    for key, what in (("open", "request(s) open per the client"), ("holds", "request(s) held until a later step"),
                      ("unheard", "URL(s) closed by the site whose end the client did not hear")):
        if facts[key]:
            return "%d %s" % (len(facts[key]), what)
    return None


def _lost_networkidle(s, stock, evidence, quiet_s, not_idle_steps):
    """(row, why): `row` when the step of `s` (a round of stock that was busy, or hung) is a lost `networkidle` event, else None and what is
    missing. All must hold: the step is declared idle; stock has at least one other round on it and every other round idled; the evidence of this round exists
    and is whole; no request of the stock client was open at the limit; no event of the client in the last `quiet_s` seconds before it. A hung step
    must also have its facts (`hung_facts`): noise declared done, the wait ended at the guard, nothing open, held or unheard."""
    r, n = s["round"], s["n"]
    if n in not_idle_steps:
        return None, "the step is declared not idle"
    if s.get("hung"):
        why = _why_not_from_hung_facts(s.get("hung_facts"))
        if why:
            return None, why
    if not _number(quiet_s) or quiet_s <= 0:
        return None, "how long the client waits for networkidle is not known"
    other_rounds = [o for o in stock if o["n"] == n and o["round"] != r]
    if not other_rounds:
        return None, "stock has no other round on this step to show that it idles"
    busy = sorted(o["round"] for o in other_rounds if o.get("idle") is not True)
    if busy:
        return None, "stock was not idle on this step in round %s too" % ", ".join(map(str, busy))
    try:
        found = [e for e in (evidence or {}).get("stock") or [] if (e["round"], e["n"]) == (r, n)]
        if not found:
            return None, "no evidence for the round"
        step, events = found[0]["step"], found[0]["client"]
        lo, limit, in_flight = step["m_step_start"], step["m_idle_end"], step["in_flight_at_idle_end"]
        if not (_number(lo) and _number(limit) and lo <= limit) or not isinstance(in_flight, list):
            return None, "the clock or the record is not whole"
        if not isinstance(events, list) or not events:
            return None, "no client events recorded"
        clock = [e["m"] for e in events]
        if not all(_number(m) for m in clock):
            return None, "an event has no clock"
        if not isinstance(s.get("open_at_idle_end"), list):
            return None, "the record of the open requests is missing"
        open_requests = len(in_flight) + len(s["open_at_idle_end"])
        silence = limit - max(clock)
    except (KeyError, TypeError, AttributeError):
        return None, "the evidence is not whole"
    if open_requests:
        return None, "%d request(s) open at the limit" % open_requests
    if silence < quiet_s:
        return None, "a client event %.3f s before the limit (the client waits %g s)" % (silence, quiet_s)
    return {"round": r, "n": n, "events": len(events), "open_requests": 0, "silence_s": round(silence, 3), "quiet_s": quiet_s}, ""


def lost_line(row):
    """The line both programs print for a round in which stock lost its networkidle event."""
    return ("stock lost its networkidle event: step %d round %d, %d events, %d open requests, %.1f s of silence "
            "(the client waits %g s); not a difference of ours" % (
                row["n"], row["round"], row["events"], row["open_requests"], row["silence_s"], row["quiet_s"]))


def judge(candidate, stock, not_idle_steps, evidence=None, quiet_s=None):
    """The verdict of the walks, the one `scripts/run_fakeweb.py` and `scripts/fakeweb_p4_report.py` both call. Returns a dict:
    `fails` and `broken_control` as `verdict` gives them; `ours_off_declared`: (round, step, declared idle, ours idle) wherever OUR
    browser is not in the state pages.json declares, in every round, also where stock is as ours; `stock_lost_idle`: the rounds
    in which stock lost its networkidle event, busy or hung (not red; see `_lost_networkidle`), whose broken control and whose "ours idle, stock
    busy" are dropped, nothing else of them. `evidence` is the report's (side: [{round, n, step, client}]); `quiet_s` how long the
    stock client waits (`read_stock_idle_quiet_s`)."""
    fails, broken = verdict(candidate, stock, not_idle_steps)
    stock_by = {(s["round"], s["n"]): s for s in stock}
    kept, lost = [], []
    for row in broken:
        r, n, field, err = row
        if field in ("idle", "hung"):
            found, why = _lost_networkidle(stock_by[(r, n)], stock, evidence, quiet_s, not_idle_steps)
            if found:
                lost.append(found)
                continue
            row = (r, n, field, "%s (not a lost networkidle event: %s)" % (err, why))
        kept.append(row)
    lost_keys = {(row["round"], row["n"]) for row in lost}
    fails = [f for f in fails if not (f[:3] in {(r, n, "idle") for r, n in lost_keys} and f[3] is False and f[4] is True)]
    off = [(c["round"], c["n"], c["n"] not in not_idle_steps, c.get("idle")) for c in candidate
           if c.get("idle") is not (c["n"] not in not_idle_steps)]
    return {"fails": fails, "broken_control": kept, "ours_off_declared": off, "stock_lost_idle": lost}
