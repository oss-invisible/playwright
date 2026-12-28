"""The reader of the profile P4 report (scripts/fakeweb_p4_report.py) and the shape of the workflow that runs it.

The verdict of the job is made here, so it is tested here: a difference on a sound walk is red, a broken control is red with
another message and is not counted as a difference of ours, a clean run is green, and a sendBeacon reported with another
resource type than `beacon` is red. With a traced stock walk the trace verdict is "same as stock" per kind of request.
"""
from __future__ import annotations

import json
import os
import re
import sys
import types
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fakeweb_p4_report as report  # noqa: E402
import run_fakeweb as runner  # noqa: E402


def _walk(rounds=2, steps=3):
    cand, stock = [], []
    for r in range(1, rounds + 1):
        for n in range(1, steps + 1):
            rec = {"round": r, "n": n, "name": "step %d" % n, "ok": True, "idle": n != 2}
            cand.append(dict(rec))
            stock.append(dict(rec))
    return {"profile": "p4", "candidate": cand, "stock": stock, "fails": [], "broken_control": []}


def test_a_clean_run_is_green_and_every_step_is_equal():
    text, code = report.journey(_walk())
    assert code == 0
    assert text.count("| equal |") == 6
    assert "Verdict: green" in text and "sound" in text


def test_a_difference_on_a_sound_walk_is_red():
    data = _walk()
    data["candidate"][1]["idle"] = True      # step 2 of walk 1: stock is busy, ours idles
    data["fails"] = [(1, 2, "idle", False, True)]
    text, code = report.journey(data)
    assert code == 1
    assert "different (idle)" in text
    assert "FAIL  round 1 step 2 idle: stock=False candidate=True" in text
    assert "RED, ours differs from stock" in text


def test_a_broken_control_is_red_with_its_own_message_and_is_not_a_difference_of_ours():
    data = _walk()
    data["stock"][0]["idle"] = False
    data["broken_control"] = [(1, 1, "idle", "idle=False, declared idle")]
    data["fails"] = [(1, 1, "idle", False, True)]      # the difference exists only because the control moved
    text, code = report.journey(data)
    assert code == 2
    assert "BROKEN CONTROL" in text and "broken control (not a difference of ours)" in text


def test_a_difference_on_a_sound_walk_and_a_broken_control_on_another_is_both():
    data = _walk()
    data["broken_control"] = [(1, 1, "ok", "boom")]
    data["fails"] = [(2, 3, "title", "a", "b")]
    assert report.journey(data)[1] == 3


def test_a_report_read_from_its_file_gives_the_verdict_of_its_rows(tmp_path, capsys):
    """The rows come from the JSON file run_fakeweb.py writes, so they are lists. RED on the old reader: `"..." % f` with a list
    raised TypeError, Python exited 1 and the workflow said "ours differs from stock" where stock was the broken control (run
    47365181687, Windows, step 13 of walk 1: stock busy, declared idle, ours idle)."""
    data = _walk()
    data["stock"][0]["idle"] = False
    data["broken_control"] = [(1, 1, "idle", "idle=False, declared idle")]
    data["fails"] = [(1, 1, "idle", False, True)]
    path = tmp_path / "fakeweb-p4.json"
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    assert report.main(["journey", str(path)]) == 2
    out = capsys.readouterr().out
    assert "FAIL  round 1 step 1 idle: stock=False candidate=True" in out
    assert "broken control (not a difference of ours)" in out


def test_a_reader_that_breaks_is_not_a_verdict(tmp_path, capsys):
    path = tmp_path / "fakeweb-p4.json"
    path.write_text(json.dumps({"profile": "p4"}), encoding="utf-8")      # no candidate: the reader cannot go on
    assert report.main(["journey", str(path)]) == 5
    assert "could not be read" in capsys.readouterr().out


def test_a_missing_report_is_red(tmp_path, capsys):
    assert report.main(["journey", str(tmp_path / "nothing.json")]) == 4
    assert "RED" in capsys.readouterr().out


def _client(method, url, typ):
    return {"ev": "request", "method": method, "url": url, "type": typ, "t": 0}


def _server(method, path, ident="", n="", src=""):
    return {"method": method, "path": path, "id": ident, "n": n, "src": src}


def _trace(beacon_type="beacon", server_ka=1, client_ka=1):
    client = [_client("POST", "/beacon?src=load&n=1", beacon_type), _client("POST", "/beacon?src=ad&n=4", beacon_type),
              _client("POST", "/beacon?src=load&n=3", "fetch")]
    client += [_client("GET", "/r?kind=json&id=ka1", "fetch")] * client_ka
    server = [_server("POST", "/beacon", n="1", src="load"), _server("POST", "/beacon", n="3", src="load")]
    server += [_server("GET", "/r", ident="ka1")] * server_ka
    return {"candidate": [{"client_events": client, "server_events": server}]}


def test_trace_is_green_when_every_sendbeacon_is_a_beacon_and_no_keepalive_is_unreported():
    text, code = report.trace(_trace())
    assert code == 0, text
    assert "| sendBeacon | 2 | beacon: 2 | 1 |" in text
    assert "| keepalive POST | 1 | fetch: 1 | 1 |" in text      # told from sendBeacon by n=3 of src=load
    assert "| keepalive fetch | 1 | fetch: 1 | 1 |" in text


def test_trace_is_red_when_a_sendbeacon_has_another_resource_type():
    text, code = report.trace(_trace(beacon_type="ping"))
    assert code == 1
    assert "other than `beacon`" in text


def test_trace_is_red_when_the_server_saw_a_keepalive_the_client_never_reported():
    text, code = report.trace(_trace(server_ka=2, client_ka=1))
    assert code == 1
    assert "keepalive fetch: the server saw 2, the client reported 1" in text


def test_trace_is_red_when_there_is_no_sendbeacon_at_all():
    assert report.trace({"candidate": [{"client_events": [], "server_events": []}]})[1] == 1


def _records(beacon_type="beacon", server_ka=1, client_ka=1, beacons=2):
    """One step record: `beacons` sendBeacon requests of resource type `beacon_type` (all reported and all seen),
    one keepalive POST, and `client_ka` reported / `server_ka` seen keepalive fetches."""
    return _trace(beacon_type, server_ka, client_ka)["candidate"]


def _both(stock=None, ours=None):
    return {"stock": _records(**(stock or {})), "candidate": _records(**(ours or {}))}


def test_trace_with_a_stock_walk_is_green_when_the_types_are_equal():
    text, code = report.trace(_both())
    assert code == 0, text
    assert "| sendBeacon | 2 | beacon: 2 | 1 | 2 | beacon: 2 | 1 |" in text


def test_trace_with_a_stock_walk_does_not_compare_exact_counts():
    ours = _records()
    ours[0]["client_events"] = ours[0]["client_events"] + [_client("POST", "/beacon?src=ad&n=5", "beacon")]
    assert report.trace({"stock": _records(), "candidate": ours})[1] == 0


def test_trace_with_a_stock_walk_is_red_when_ours_reports_other_where_stock_says_beacon():
    text, code = report.trace(_both(ours={"beacon_type": "other"}))
    assert code == 1
    assert "sendBeacon" in text and "other" in text and "beacon" in text and "stock reported {beacon}" in text


def test_trace_with_a_stock_walk_is_green_when_stock_does_the_same_odd_thing():
    assert report.trace(_both(stock={"beacon_type": "ping"}, ours={"beacon_type": "ping"}))[1] == 0


def test_trace_with_a_stock_walk_is_red_when_ours_leaves_more_unreported_than_stock():
    text, code = report.trace(_both(stock={"server_ka": 2, "client_ka": 2}, ours={"server_ka": 3, "client_ka": 1}))
    assert code == 1
    assert "keepalive fetch: the server saw 2 request(s) ours never reported, stock left 0 unreported" in text


def test_trace_with_a_stock_walk_is_green_when_both_leave_the_same_unreported():
    text, code = report.trace(_both(stock={"server_ka": 3, "client_ka": 1}, ours={"server_ka": 3, "client_ka": 1}))
    assert code == 0, text
    assert "| keepalive fetch | 1 | fetch: 1 | 3 | 1 | fetch: 1 | 3 |" in text


def test_trace_with_a_stock_walk_that_reported_no_sendbeacon_is_a_broken_control():
    stock = [{"client_events": [_client("GET", "/r?kind=json&id=ka1", "fetch")], "server_events": []}]
    text, code = report.trace({"stock": stock, "candidate": _records()})
    assert code == 2
    assert "BROKEN CONTROL" in text and "not a difference of ours" in text


def test_a_stock_synthesized_for_no_stock_has_no_events_and_keeps_the_absolute_rules():
    data = _trace()
    data["stock"] = [{"round": 1, "n": 1, "ok": True, "idle": True}]
    assert report.trace(data)[1] == 0
    data = _trace(beacon_type="ping")
    data["stock"] = [{"round": 1, "n": 1, "ok": True, "idle": True}]
    assert report.trace(data)[1] == 1


def test_the_site_tags_events_with_the_walk_and_a_late_event_is_collected_with_its_step():
    """The lost-event case, without a browser: a request fired on pagehide reaches the server after the step's own read
    but before the next step is set. Reading once at the end of the walk, by walk and step, finds it; the walks do not mix."""
    from fakeweb import journey_site

    state = journey_site.State()
    assert state.begin_walk() == 1
    state.set_step(1)
    state.record(0, "GET", "/", {})
    first_read = state.events_of(1, 1)                      # what the old read at the end of step 1 saw
    state.record(1, "POST", "/beacon", {"t": ["pagehide"], "n": ["1"]})      # the pagehide beacon, after that read
    state.set_step(2)
    state.record(0, "GET", "/article/1", {})
    assert [e["path"] for e in first_read] == ["/"]
    assert [e["path"] for e in state.events_of(1, 1)] == ["/", "/beacon"]
    assert [e["path"] for e in state.events_of(1, 2)] == ["/article/1"]
    assert state.begin_walk() == 2
    state.set_step(1)
    state.record(0, "GET", "/", {})
    assert len(state.events_of(2, 1)) == 1 and len(state.events_of(1, 1)) == 2
    assert all(e["walk"] in (1, 2) for e in state.events)


def test_the_site_records_what_the_report_reads_and_the_tracer_keeps_what_the_client_reports():
    """The two ends of --trace, without a browser: the hits the site logs (with the parameters the classifier needs) and the
    request events the tracer keeps; both must be read back by the report as the same kinds."""
    import urllib.request

    from fakeweb import journey_site, profile_p4

    a, _o, stop = journey_site.start((0, 0))
    try:
        journey_site.STATE.set_step(3)
        urllib.request.urlopen(urllib.request.Request(a + "/beacon?src=load&n=3", data=b"x", method="POST")).read()
        urllib.request.urlopen(a + "/r?kind=json&id=ka1").read()
        events = [e for e in journey_site.STATE.events if e["step"] == 3]
    finally:
        stop()
    assert [report._server_kind(e) for e in events] == ["keepalive POST", "keepalive fetch"]

    class Request:
        def __init__(self, method, url, typ):
            self.method, self.url, self.resource_type = method, url, typ

    handlers = {}

    class Context:
        def on(self, name, fn):
            handlers[name] = fn

    tracer = profile_p4.Tracer(Context(), events=True)
    beacon = Request("POST", a + "/beacon?src=ad&n=9", "beacon")
    handlers["request"](beacon)
    assert tracer.snapshot() == ["beacon beacon?src=ad&n=9"]
    handlers["requestfinished"](beacon)
    taken = tracer.take_events()
    assert [e["ev"] for e in taken] == ["request", "finished"] and report._client_kind(taken[0]) == "sendBeacon"
    assert tracer.take_events() == [] and tracer.snapshot() == []
    assert profile_p4.Tracer(Context()).events is None      # without --trace nothing is kept


# the pages the walk left before their noise was done (journey_site.pages_left_before_their_noise) --------------------------------------
A, O = "http://127.0.0.1:1", "http://localhost:2"


def _request(m, site, method, path, referer=None, status=200, ctype=None, step=1):
    if ctype is None:
        ctype = "text/html; charset=utf-8" if not path.startswith("/r?") else "text/css"
    return {"ev": "request", "m_arrive": m, "site": site, "method": method, "path": path, "referer": referer, "status": status,
            "ctype": ctype, "step": step}


def _noise(m, site, path):
    """The last stage of a page, its five woff2 and the release that ends its fetch chain, from moment `m` on."""
    referrer = ([A, O][site]) + path      # a page asks its own origin for the stylesheet: same origin, the whole URL
    return [_request(m, 0, "GET", "/r?kind=css&id=ld3", referrer)] + [
        _request(m + 0.01 * (k + 1), 1, "GET", "/r?kind=woff2&id=font", O + "/r?kind=fontcss&id=fc", ctype="font/woff2") for k in range(5)] + [
        _request(m + 0.07, site, "GET", "/release?id=lpq7x1z2", referrer, ctype="text/plain")]


def test_a_walk_that_leaves_every_page_after_its_noise_has_no_problem():
    from fakeweb import journey_site

    records = ([_request(1, 0, "GET", "/")] + _noise(2, 0, "/") + [_request(3, 0, "GET", "/account", status=302, ctype=None)]
               + [_request(4, 0, "GET", "/signin?x=1")] + _noise(5, 0, "/signin?x=1")
               + [_request(6, 1, "GET", "/partner/1")] + _noise(7, 1, "/partner/1")
               + [_request(7.5, 0, "GET", "/download/1.txt", ctype="text/plain; charset=utf-8")]
               + [_request(8, 0, "POST", "/signin")] + _noise(9, 0, "/signin"))
    assert journey_site.pages_left_before_their_noise(records, [A, O]) == []


def test_a_page_left_before_its_late_stylesheet_and_its_fonts_is_found():
    """Step 15 of the walk as the network oracle saw it: the home page is left (the request of /account) before its last stage."""
    from fakeweb import journey_site

    records = ([_request(1, 0, "GET", "/", step=15), _request(1.1, 0, "GET", "/account", step=15)] + _noise(1.2, 0, "/")
               + _noise(2, 0, "/account"))
    left = journey_site.pages_left_before_their_noise(records, [A, O])
    assert len(left) == 3 and all("GET A/ (step 15)" in line for line in left)
    assert "ld3" in left[0] and "release that ends its fetch chain" in left[1] and "0 woff2" in left[2]


def test_a_late_stylesheet_of_another_page_does_not_count_for_the_page():
    """The referrer tells the pages apart: the stylesheet of the page left behind arrives while the next page is open."""
    from fakeweb import journey_site

    records = ([_request(1, 0, "GET", "/article/2")] + _noise(2, 0, "/article/2")[1:] + [_request(3, 0, "GET", "/article/3")]
               + _noise(4, 0, "/article/3") + [_request(4.5, 0, "GET", "/r?kind=css&id=ld3", A + "/article/2")])
    assert journey_site.pages_left_before_their_noise(records, [A, O]) == [
        "GET A/article/2 (step 1): its stylesheet ld3 (referrer %s/article/2) had not arrived when the walk left the page" % A]


def test_a_page_left_before_the_release_that_ends_its_fetch_chain_is_found():
    """The network oracle of the run 45088980743 (Windows, job 137413984973): the home page of step 15 had sent its last stage and its fonts, but
    its chain of seven fetches had not yet sent `release?id=lp...` when /account was requested; the other run of the same engine had it."""
    from fakeweb import journey_site

    home = _noise(2, 0, "/")
    records = ([_request(1, 0, "GET", "/")] + home[:-1] + [_request(3, 0, "GET", "/account")] + _noise(4, 0, "/account"))
    assert journey_site.pages_left_before_their_noise(records, [A, O]) == [
        "GET A/ (step 1): the release that ends its fetch chain (referrer %s/) had not arrived when the walk left the page" % A]
    late = records + [_request(3.5, 0, "GET", "/release?id=lpq7x1z2", A + "/", ctype="text/plain")]      # after /account was asked for
    assert len(journey_site.pages_left_before_their_noise(late, [A, O])) == 1


def test_the_page_of_the_other_origin_counts_its_fonts_with_the_page_open_beside_it():
    """The partner tab opens while the article is open: the stretch until the next navigation holds both pages, so ten woff2."""
    from fakeweb import journey_site

    records = ([_request(1, 0, "GET", "/article/2")] + _noise(2, 0, "/article/2") + [_request(3, 1, "GET", "/partner/2")]
               + _noise(4, 1, "/partner/2")[:3] + _noise(4, 1, "/partner/2")[-1:] + [_request(5, 0, "GET", "/search")] + _noise(6, 0, "/search"))
    left = journey_site.pages_left_before_their_noise(records, [A, O])
    assert left == ["GET A/article/2 (step 1), GET O/partner/2 (step 1): 7 woff2 had arrived when the walk left, 10 expected "
                    "(5 @font-face per page)"]


def test_the_page_of_the_other_origin_is_found_by_its_own_url_as_the_referrer_of_its_late_stylesheet():
    """The partner page (origin O) loads its stylesheet ld3 from O itself: a same-origin request carries the whole URL of the page, as in
    the run 45074928774 (job 137370233977: `GET /r?kind=css&id=ld3` with the referrer `O/partner/8`, 3 s after `load`). A partner tab
    closed before that stage, and a stylesheet of another partner page, are not the page's."""
    from fakeweb import journey_site

    records = ([_request(1, 0, "GET", "/article/8")] + _noise(2, 0, "/article/8") + [_request(3, 1, "GET", "/partner/8")]
               + _noise(4, 1, "/partner/8") + [_request(5, 0, "GET", "/search")] + _noise(6, 0, "/search"))
    assert journey_site.pages_left_before_their_noise(records, [A, O]) == []
    closed_early = ([_request(1, 0, "GET", "/article/8")] + _noise(2, 0, "/article/8") + [_request(3, 1, "GET", "/partner/8")]
                    + [_request(5, 0, "GET", "/search")] + _noise(6, 0, "/search") + _noise(7, 1, "/partner/9"))
    left = journey_site.pages_left_before_their_noise(closed_early, [A, O])
    assert left[0] == ("GET O/partner/8 (step 1): its stylesheet ld3 (referrer %s/partner/8) had not arrived when the walk left the "
                       "page" % O)


def test_the_site_keeps_the_referrer_and_the_type_of_every_answer_and_the_lab_can_make_the_last_stage_long():
    import urllib.request

    from fakeweb import journey_site

    a, _o, stop = journey_site.start((0, 0), last_stage_ms=3000)
    try:
        page = urllib.request.urlopen(urllib.request.Request(a + "/", headers={"Referer": a + "/article/1"})).read().decode()
        urllib.request.urlopen(a + "/r?kind=css&id=ld3").read()
    finally:
        stop()
    home, css = [r for r in stop.state.records if r["ev"] == "request"]
    assert (home["referer"], home["ctype"], css["referer"], css["ctype"]) == (a + "/article/1", "text/html; charset=utf-8", None, "text/css")
    assert "LAST_MS=3000;" in page and "afterLoad(LAST_MS, () => {" in page and "/r?kind=css&id=ld3" in page
    a, _o, stop = journey_site.start((0, 0))
    try:
        page = urllib.request.urlopen(a + "/").read().decode()
    finally:
        stop()
    assert "LAST_MS=%d;" % journey_site.LAST_STAGE_MS in page and journey_site.LAST_STAGE_MS == 600


# the walk leaves a page only once the page has declared its noise done (profile_p4.Journey.leave) -------------------------------------
class _Page:
    """A page of the walk without a browser: it logs what the walk does to it; `moves` maps an action to the URLs it lands on, in turn."""

    def __init__(self, log, url, moves=None):
        self.log, self.url, self.moves = log, url, {k: list(v) for k, v in (moves or {}).items()}
        page = self

        class Keyboard:
            def press(self, key):
                page.act("press " + key)

            def type(self, text, delay=0):
                page.log.append("type")

        self.keyboard = Keyboard()

    def act(self, what):
        self.log.append(what)
        if self.moves.get(what):
            self.url = self.moves[what].pop(0)

    def wait_for_function(self, expression, timeout=None):
        self.log.append(("wait", expression, timeout))

    def locator(self, selector):
        page = self

        class Locator:
            first = property(lambda self: self)

            def hover(self):
                page.log.append("hover " + selector)

            def click(self):
                page.act("click " + selector)

            def count(self):
                return 3

        return Locator()

    def click(self, selector):
        self.act("click " + selector)

    def expect_navigation(self, **expect):
        page = self

        class Navigation:
            def __enter__(self):
                page.log.append("expect")

            def __exit__(self, *exc):
                page.log.append("navigated")
                return False

        return Navigation()

    def go_back(self, wait_until=None, timeout=None):
        self.act("back")

    def go_forward(self, wait_until=None, timeout=None):
        self.act("forward")

    def wait_for_load_state(self, state, timeout=None):
        self.log.append("load " + state)

    def _sync(self, coro):
        """What the sync client does with a coroutine over the impl object: run it to its end."""
        import asyncio

        return asyncio.run(coro)

    @property
    def _impl_obj(self):
        class Impl:
            async def wait_for_load_state(self, state=None, timeout=None):
                return None         # networkidle has already come

        return Impl()

    def wait_for_selector(self, selector):
        self.log.append("selector " + selector)

    def inner_text(self, selector):
        return "quiet morning" if selector == "#qshow" else "alice"

    def evaluate(self, expression):
        return 1        # window.__keep: the page did not navigate where the walk says it must not

    def close(self):
        self.log.append("close")


def _waited_before(log, what, closes=False):
    """Every `what` of the log comes right after a wait for the page's declaration (with `closes`, the wait that also tells the page that its tab closes), with a deadline of
    at least 30 s."""
    from fakeweb import profile_p4

    ready = profile_p4.NOISE_DONE + " && " + profile_p4.TAB_CLOSES if closes else profile_p4.NOISE_DONE
    at = [i for i, entry in enumerate(log) if entry == what]
    assert at, "the walk did not %s" % what
    return all(i > 0 and log[i - 1][:2] == ("wait", ready) and log[i - 1][2] >= 30000 for i in at)


def test_step_15_leaves_the_home_page_only_once_its_noise_is_done():
    """The case the network oracle saw: from the account page the logo opens the home page, and Account is clicked on it at once."""
    from fakeweb import profile_p4

    log = []
    page = _Page(log, A + "/account", {"click #logo": [A + "/"], "click #nav-account": [A + "/account"]})
    profile_p4.Journey(None, page, A, O).s15_logo_account()
    assert [e if isinstance(e, str) else e[0] for e in log] == ["wait", "expect", "click #logo", "navigated",
                                                               "wait", "expect", "click #nav-account", "navigated"]
    assert _waited_before(log, "expect")


def test_the_keys_that_send_a_form_leave_the_page_only_once_its_noise_is_done():
    """Step 14: Sign in, then Enter twice (the wrong password, then the right one); step 12: Enter on the search page."""
    from fakeweb import profile_p4

    log = []
    page = _Page(log, A + "/", {"click #nav-signin": [A + "/signin"], "press Enter": [A + "/signin", A + "/account"]})
    profile_p4.Journey(None, page, A, O).s14_signin()
    assert [e for e in log if e == "press Enter"] == ["press Enter"] * 2
    assert _waited_before(log, "expect")
    log = []
    page = _Page(log, A + "/", {"click #nav-search": [A + "/search"], "press Enter": [A + "/search?q=quiet+morning"]})
    profile_p4.Journey(None, page, A, O).s12_search()
    assert log.count("press Enter") == 1 and _waited_before(log, "expect")


def test_back_and_forward_leave_the_page_only_once_its_noise_is_done():
    from fakeweb import profile_p4

    log = []
    page = _Page(log, A + "/article/3", {"back": [A + "/article/2"], "forward": [A + "/article/3"]})
    journey = profile_p4.Journey(None, page, A, O)
    journey.s4_back()
    assert _waited_before(log, "back")
    assert journey.history_step("forward") and _waited_before(log, "forward")


def test_the_tab_and_the_last_page_are_left_only_once_their_noise_is_done(monkeypatch):
    """Step 10 closes the partner tab; when the walk ends the context closes the page it is on."""
    from fakeweb import journey_site, profile_p4

    log = []
    tab = _Page(log, O + "/partner/2")
    journey = profile_p4.Journey(None, _Page([], A + "/article/2"), A, O)
    journey.leave(tab.close, page=tab)
    assert _waited_before(log, "close")

    class Walk(profile_p4.Journey):
        def s_only(self):
            self.page.log.append("step")
            return self.page, None

    tracer = profile_p4.Tracer(types.SimpleNamespace(on=lambda *a: None))

    log = []
    page = _Page(log, A + "/")
    walk = Walk(None, page, A, O)
    walk.ctx = type("Context", (), {"pages": [page]})()
    monkeypatch.setattr(profile_p4, "STEPS", [("the only step", "s_only")])
    monkeypatch.setattr(journey_site, "STATE", journey_site.State())
    records = profile_p4.run_round(walk, tracer, 1)
    assert records[0]["ok"] and log[0] == "step" and log[-1][:2] == ("wait", profile_p4.NOISE_DONE)


def test_step_10_closes_the_partner_tab_only_once_its_noise_is_done(monkeypatch):
    """The cleanup step 10 returns closes the tab the click opened, and only after the wait for the tab's own declaration (the last stage of
    the partner page comes seconds after `load`: a tab closed at once never sends its late stylesheet)."""
    from fakeweb import journey_site, profile_p4

    state = journey_site.State()
    monkeypatch.setattr(journey_site, "STATE", state)
    log = []

    class Tab(_Page):
        def inner_text(self, selector):
            return "Partner 8 (other origin)"

        def wait_for_selector(self, selector):
            self.log.append("selector " + selector)

        def close(self):
            super().close()         # the request of its pagehide, the keep-alive POST, reaches the site: the walk then waits for it on the site's events
            state.record(0, "POST", "/beacon", {"t": ["pagehide"], "n": ["2"]})  # the partner page is on O: its pagehide sends to the site, A

    tab = Tab(log, O + "/partner/8")

    class Context:
        pages = [object(), tab]

        def expect_page(self):
            class Opened:
                value = tab

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

            return Opened()

    journey = profile_p4.Journey(Context(), _Page([], A + "/article/8"), A, O)
    seen, cleanup = journey.s10_blank_tab()
    assert seen is tab and "close" not in log
    cleanup()
    assert log[-1] == "close" and _waited_before(log, "close", closes=True)


def test_every_navigation_back_forward_and_close_of_the_walk_goes_through_its_one_point_of_leaving():
    """Read from the source: the walk waits for a navigation only in Journey.navigate, presses back or forward only in Journey._press
    (and in the popstate step, which stays on its document), opens an address only to open the first page, never reloads, and closes
    a page only through Journey.leave, which tells the page so (`closes=True`: such a page sends no beacon, profile_p4.TAB_CLOSES)."""
    import ast

    from fakeweb import profile_p4

    tree = ast.parse(Path(profile_p4.__file__).read_text(encoding="utf-8"))
    journey = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Journey")
    allowed = {"expect_navigation": {"navigate"}, "go_back": {"_press", "s8_filter_popstate"}, "go_forward": {"_press"},
               "goto": {"s1_open_home"}, "reload": set()}      # goto: the first page, from a blank one
    wrong = []
    for method in (n for n in journey.body if isinstance(n, ast.FunctionDef)):
        leaves = [c for c in ast.walk(method) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "leave"]
        passed_to_leave = {a for c in leaves for a in c.args}
        wrong += ["%s: a tab closed without telling its page" % method.name for c in leaves if any(isinstance(a, ast.Attribute) and a.attr == "close" for a in c.args)
                  and not any(k.arg == "closes" and isinstance(k.value, ast.Constant) and k.value.value is True for k in c.keywords)]
        for node in ast.walk(method):
            if isinstance(node, ast.Attribute) and node.attr in allowed and method.name not in allowed[node.attr]:
                wrong.append("%s: %s" % (method.name, node.attr))
            if (isinstance(node, ast.Attribute) and node.attr == "close" and node not in passed_to_leave
                    and not (isinstance(node.value, ast.Name) and node.value.id == "os")):      # os.close: a file, not a page
                wrong.append("%s: close not through leave" % method.name)
    assert wrong == []


def test_a_page_of_the_site_declares_when_its_noise_is_done():
    """With the noise, once the font stage and the last stage have loaded and the fetch chain and the three streams have sent their release
    (window.__noiseDone); without it, at once. A held request of a parked page is not part of it."""
    import urllib.request

    from fakeweb import journey_site

    a, o, stop = journey_site.start((0, 0))
    try:
        noisy, partner = (urllib.request.urlopen(u).read().decode() for u in (a + "/", o + "/partner/2"))
        quiet = urllib.request.urlopen(a + "/?noise=0").read().decode()
    finally:
        stop()
    for page in (noisy, partner):
        assert "const noiseDone = () => { if (fontsDone && lastDone && chainDone && streamsOpen === 0) window.__noiseDone = true; };" in page
        assert "rel('lp' + tok).then(() => { chainDone = true; noiseDone(); })" in page
        assert "return rel('stream-ab' + i); }).catch(noop)" in page and "streamsOpen--; noiseDone();" in page
        assert page.count("l.addEventListener('load', ") == 2 and page.count("l.addEventListener('error', ") == 2
        assert "document.fonts.ready.then(() => { fontsDone = true; noiseDone(); })" in page
        assert "const last = () => { lastDone = true; noiseDone(); };" in page
    assert "<script>window.__noiseDone = true;</script>" in quiet and "fontsDone" not in quiet


# the workflow ------------------------------------------------------------------------------------------------------------
WORKFLOW = (ROOT / ".github" / "workflows" / "fakeweb.yml").read_text(encoding="utf-8")


def test_the_workflow_has_four_legs_and_one_verdict_job():
    assert len(re.findall(r"^  [a-z0-9_-]+:\n    (?:name|uses):", WORKFLOW, re.MULTILINE)) == 4     # core-on-index, linux-deps-fakeweb, walk, verdict
    assert WORKFLOW.count("{ profile: ") == 4
    for leg in ("p2, os: linux", "p2, os: windows", "p4, os: linux", "p4, os: windows"):
        assert "profile: " + leg in WORKFLOW
    assert "name: fakeweb verdict" in WORKFLOW and "if: always()" in WORKFLOW.split("name: fakeweb verdict", 1)[1]
    assert '"${{ needs.walk.result }}" != "success"' in WORKFLOW        # a leg that did not run is not green


def test_every_action_is_pinned_to_a_commit():
    # A local path (`./.github/workflows/...`, `./.github/actions/...`) is read from the commit of the run itself, so it is pinned by construction: the rule of
    # tests/test_every_action_is_pinned_by_commit_sha.py for every workflow ("a local path, or a full commit SHA"), applied here to the fake web's.
    uses = re.findall(r"uses: (\S+)", WORKFLOW)
    assert uses and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u) or u.startswith("./") for u in uses), uses


def test_the_workflow_runs_stock_and_ours_and_never_reruns_or_forgives():
    assert "--no-stock" not in WORKFLOW and "rerun" not in WORKFLOW.lower() and "continue-on-error" not in WORKFLOW
    assert "|| true" not in WORKFLOW and "|| echo" not in WORKFLOW
    assert "uses: ./.github/actions/engine" in WORKFLOW       # the engine of the round (the candidate's on a line, the published one otherwise), as e2e.yml
    assert "gh run download" not in WORKFLOW                 # no engine of a named run: the candidate runs the entry itself
    # the lab database and the security state are made by the repository before the first launch (the scripts launch the core as the tests do)
    first_run = WORKFLOW.index("      - name: Profile P2")
    assert WORKFLOW.index("scripts/ci_lab_geoip.py build") < first_run and WORKFLOW.index("scripts/ci_lab_security_state.py set") < WORKFLOW.index("uses: ./.github/actions/engine")


def test_the_workflow_starts_in_every_round_of_tests_and_by_hand():
    on = WORKFLOW.split("\npermissions:", 1)[0]
    assert "  workflow_call:" in on and "  workflow_dispatch:" in on
    # no filter of its own: tests.yml calls it in every full round, whatever the files of the change. What it waits for is what every suite
    # waits for: the short check is green and the round is not the reuse of one already proved.
    assert "  push:" not in on and "  pull_request:" not in on and "paths:" not in on
    tests = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    job = tests.split("\n  fakeweb:\n", 1)[1].split("\n\n", 1)[0]
    assert _starts_in_every_full_round(job), job
    # a condition on the files, or on anything else, is refused
    assert not _starts_in_every_full_round(job.replace("mode == 'full'", "mode == 'full' && contains(github.ref, 'engine')"))
    assert not _starts_in_every_full_round(job.replace("needs: [route, short]", "needs: [route, short, english]"))


def _starts_in_every_full_round(job: str) -> bool:
    lines = [line.strip() for line in job.splitlines() if line.strip() and not line.strip().startswith("#")]
    return lines == ["needs: [route, short]",
                     "if: needs.short.result == 'success' && !cancelled() && needs.route.outputs.mode == 'full'",
                     "uses: ./.github/workflows/fakeweb.yml",
                     "secrets: inherit"]


def test_both_legs_of_the_journey_keep_the_same_input_log_and_the_environment_is_put_back(tmp_path, monkeypatch):
    """Run 45668588036 lost a mousemove on ours only in the record: with --moz-log-dir both legs log profile_p4.INPUT_LOG, stock into stock/ and ours into
    candidate/, one file per process, and the variables are as they were once the browser of a leg is launched. The journey step of the workflow passes it."""
    from fakeweb import profile_p4

    monkeypatch.setenv("MOZ_LOG", "before")
    monkeypatch.delenv("MOZ_LOG_FILE", raising=False)
    for leg in ("stock", "candidate"):
        with profile_p4._engine_log(leg, tmp_path) as folder:
            assert os.environ["MOZ_LOG"] == profile_p4.INPUT_LOG
            assert os.environ["MOZ_LOG_FILE"] == os.path.join(str(tmp_path), leg, "engine%PID") and Path(folder).is_dir()
        assert os.environ["MOZ_LOG"] == "before" and "MOZ_LOG_FILE" not in os.environ
    with profile_p4._engine_log("stock") as folder:
        assert folder is None and os.environ["MOZ_LOG"] == "before"
    assert "--moz-log-dir fakeweb-p4-moz-log" in WORKFLOW and "fakeweb-p4-moz-log/" in WORKFLOW


# A stock client that loses its networkidle event ------------------------------------------------------------------------------------
# The case is the report of run 49135577921, reduced to what the judge reads (tests/fakeweb/p4_stock_lost_networkidle.json): step 13 of
# walk 1, declared idle: stock busy at the limit with 217 client events, no request open, 9.7 s with no event; the other two rounds of
# stock idle on it. Each case below changes that data and runs the two programs on it: run_fakeweb.run_p4 (with the browsers replaced by
# the recorded steps and events) and then fakeweb_p4_report.py on the file it wrote.

LOST = Path(__file__).resolve().parent / "fakeweb" / "p4_stock_lost_networkidle.json"
LOST_LINE = ("stock lost its networkidle event: step 13 round 1, 217 events, 0 open requests, 9.7 s of silence "
             "(the client waits 0.5 s); not a difference of ours")


def _data():
    return json.loads(LOST.read_text(encoding="utf-8"))


def _by(data, side, round_no, n):
    return next(r for r in data[side] if (r["round"], r["n"]) == (round_no, n))


def _evidence(data, round_no=1, n=13):
    return next(e for e in data["evidence"]["stock"] if (e["round"], e["n"]) == (round_no, n))


def _run_both(data, tmp_path, monkeypatch, capsys):
    """The runner's `run_p4` on the recorded data, then the report reader on the JSON it wrote. Returns (runner code, runner output,
    reader code, reader text, report); the two must agree on red and green and on the line of a lost event."""
    logs = {"stock": ([], []), "candidate": ([], [])}
    for side, entries in data.get("evidence", {}).items():
        for e in entries:
            logs[side][1].append(dict(e["step"], round=e["round"], n=e["n"]))
            logs[side][0].extend(e["client"])

    def fake_run(side):
        def run(sync_playwright, *args, client_log=None, step_log=None, **kw):
            client_log.extend(logs[side][0])
            step_log.extend(logs[side][1])
            return [dict(r) for r in data[side]]
        return run

    stop = lambda: None  # noqa: E731
    stop.state = types.SimpleNamespace(records=[])
    profile_p4 = runner.profile_p4
    monkeypatch.setattr(profile_p4, "run_on_stock", fake_run("stock"))
    monkeypatch.setattr(profile_p4, "run_on_candidate", fake_run("candidate"))
    monkeypatch.setattr(profile_p4, "read_stock_idle_quiet_s", lambda *a: data["stock_idle_quiet_s"], raising=False)
    monkeypatch.setattr(runner.journey_site, "start", lambda *a: ("A", "O", stop))
    out_file = tmp_path / "fakeweb-p4.json"
    args = types.SimpleNamespace(repetitions=data["rounds"], idle_timeout_ms=None, trace=False, no_stock=False, binary="x",
                                 moz_log_dir=None, out=str(out_file))
    code = runner.run_p4(args, None, data["not_idle_steps"])
    out = capsys.readouterr().out
    written = json.loads(out_file.read_text(encoding="utf-8"))
    rcode = report.main(["journey", str(out_file)])
    text = capsys.readouterr().out
    assert (code != 0) == (rcode != 0), "the programs disagree: runner %d, reader %d\n%s\n%s" % (code, rcode, out, text)
    lines = lambda blob: [l for l in blob.splitlines() if l.startswith("stock lost its networkidle event: step")]  # noqa: E731
    assert lines(out) == lines(text)
    return code, out, rcode, text, written


def test_the_real_lost_networkidle_event_is_green_and_its_line_is_printed(tmp_path, monkeypatch, capsys):
    code, out, rcode, text, written = _run_both(_data(), tmp_path, monkeypatch, capsys)
    assert (code, rcode) == (0, 0), out + text
    assert LOST_LINE in out.splitlines() and LOST_LINE in text.splitlines()
    assert written["stock_lost_idle_count"] == 1 and written["stock_lost_idle"][0]["n"] == 13
    assert "### Stock lost its networkidle event: 1 round(s)" in text and "Verdict: green" in text
    assert "BROKEN CONTROL" not in out and "FAIL" not in text.replace("### FAIL lines", "")


def test_a_request_still_open_at_the_limit_is_red(tmp_path, monkeypatch, capsys):
    data = _data()
    _evidence(data)["step"]["in_flight_at_idle_end"] = [{"step": 13, "m": 680.0, "type": "fetch", "method": "GET", "url": "http://127.0.0.1/hold", "frame": None, "age_s": 9.0}]
    code, out, rcode, text, written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 2 and code != 0, out + text
    assert "stock lost its networkidle event: step" not in out + text


def test_a_request_the_stock_client_lists_as_open_in_the_step_record_is_red(tmp_path, monkeypatch, capsys):
    data = _data()
    _by(data, "stock", 1, 13)["open_at_idle_end"] = ["fetch 127.0.0.1/hold"]
    code, out, rcode, text, _written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 2 and code != 0, out + text


def test_two_rounds_of_three_on_the_same_step_are_red(tmp_path, monkeypatch, capsys):
    data = _data()
    again = json.loads(json.dumps(_evidence(data)))
    again["round"] = 2
    again["step"] = {k: (v + 1000.0 if k.startswith("m_") else v) for k, v in again["step"].items()}
    for e in again["client"]:
        e["m"] += 1000.0
    data["evidence"]["stock"].append(again)
    _by(data, "stock", 2, 13)["idle"] = False
    code, out, rcode, text, written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 2 and code != 0, out + text
    assert "BROKEN CONTROL  stock step 13 round 1 (idle)" in text and "BROKEN CONTROL  stock step 13 round 2 (idle)" in text
    assert "stock lost its networkidle event: step" not in out + text


def test_our_browser_busy_on_a_step_declared_idle_is_red_even_when_stock_is_busy_too(tmp_path, monkeypatch, capsys):
    data = _data()
    _by(data, "candidate", 1, 13)["idle"] = False       # stock lost its event and ours is busy: they are equal, and ours is not as declared
    code, out, rcode, text, _written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 1 and code == 1, out + text
    assert "FAIL  round 1 step 13 idle: declared=True ours=False" in out and "FAIL  round 1 step 13 idle: declared=True ours=False" in text
    assert LOST_LINE in text


def test_our_browser_busy_in_a_round_whose_control_is_broken_is_both_red_codes(tmp_path, monkeypatch, capsys):
    data = _data()
    _by(data, "candidate", 1, 13)["idle"] = False
    _by(data, "stock", 1, 4)["idle"] = False      # a broken control on another step of the same round, with no evidence
    code, out, rcode, text, _written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 3, out + text


def test_our_browser_idle_on_a_step_declared_not_idle_is_red_even_when_stock_is_idle_too(tmp_path, monkeypatch, capsys):
    data = _data()
    _by(data, "candidate", 2, 7)["idle"] = True        # step 7 is declared not idle; stock idles there too (a broken control), and so does ours
    _by(data, "stock", 2, 7)["idle"] = True
    code, out, rcode, text, _written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 3 and code == 1, out + text
    assert "FAIL  round 2 step 7 idle: declared=False ours=True" in text and "BROKEN CONTROL  stock step 7 round 2 (idle)" in text


def test_a_client_event_inside_the_quiet_time_before_the_limit_is_red(tmp_path, monkeypatch, capsys):
    data = _data()
    ev = _evidence(data)
    ev["client"].append({"ev": "requestfinished", "m": round(ev["step"]["m_idle_end"] - 0.3, 6)})
    code, out, rcode, text, written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 2 and code != 0, out + text
    assert "stock lost its networkidle event: step" not in out + text


def test_a_client_event_just_before_the_quiet_time_is_still_a_lost_event(tmp_path, monkeypatch, capsys):
    data = _data()
    ev = _evidence(data)
    ev["client"].append({"ev": "requestfinished", "m": round(ev["step"]["m_idle_end"] - 0.6, 6)})
    code, out, rcode, text, written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert (code, rcode) == (0, 0), out + text
    assert "218 events, 0 open requests, 0.6 s of silence" in out


def _no_evidence(data):
    del data["evidence"]


def _no_round(data):
    data["evidence"]["stock"] = [e for e in data["evidence"]["stock"] if e["round"] != 1]


def _only_candidate(data):
    data["evidence"] = {"candidate": data["evidence"]["stock"]}


def _no_events(data):
    _evidence(data)["client"] = []


def _truncated(data):
    del _evidence(data)["step"]["in_flight_at_idle_end"]


def _no_limit(data):
    _evidence(data)["step"]["m_idle_end"] = None


def _no_step_start(data):
    del _evidence(data)["step"]["m_step_start"]


def _no_open_record(data):
    del _by(data, "stock", 1, 13)["open_at_idle_end"]


def _unknown_wait(data):
    data["stock_idle_quiet_s"] = None


@pytest.mark.parametrize("break_it", [_no_evidence, _no_round, _only_candidate, _no_events, _truncated, _no_limit, _no_step_start,
                                      _no_open_record, _unknown_wait])
def test_without_the_evidence_the_exception_does_not_hold_and_the_round_is_a_broken_control(break_it, tmp_path, monkeypatch, capsys):
    data = _data()
    break_it(data)
    code, out, rcode, text, written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 2 and code != 0, out + text
    assert "BROKEN CONTROL  stock step 13 round 1 (idle): idle=False, declared idle" in text
    assert "stock lost its networkidle event: step" not in out + text


@pytest.mark.parametrize("break_it, why", [(_no_evidence, "no evidence for the round"), (_no_events, "no client events recorded"),
                                           (_truncated, "the evidence is not whole"), (_unknown_wait, "how long the client waits for networkidle is not known")])
def test_a_broken_control_that_is_not_a_lost_event_says_why(break_it, why, tmp_path, monkeypatch, capsys):
    data = _data()
    break_it(data)
    _code, _out, _rcode, text, _written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert "declared idle (not a lost networkidle event: %s)" % why in text


@pytest.mark.parametrize("damage", ["an event without a clock", "a limit that is not a number", "events that are not a list", "a step that is not a record"])
def test_a_written_report_whose_evidence_is_damaged_is_red_in_the_reader(damage, tmp_path, monkeypatch, capsys):
    """The runner never writes such a record, but the reader judges the file again and a damaged one is no proof."""
    _run_both(_data(), tmp_path, monkeypatch, capsys)
    path = tmp_path / "fakeweb-p4.json"
    written = json.loads(path.read_text(encoding="utf-8"))
    ev = written["evidence"]["stock"][0]
    if damage == "an event without a clock":
        del ev["client"][100]["m"]
    elif damage == "a limit that is not a number":
        ev["step"]["m_idle_end"] = "689.4"
    elif damage == "events that are not a list":
        ev["client"] = {"217": "events"}
    else:
        ev["step"] = None
    path.write_text(json.dumps(written), encoding="utf-8")
    assert report.main(["journey", str(path)]) == 2
    out = capsys.readouterr().out
    assert "BROKEN CONTROL  stock step 13 round 1 (idle)" in out and "stock lost its networkidle event: step" not in out


def test_a_run_of_one_round_cannot_use_the_exception(tmp_path, monkeypatch, capsys):
    data = _data()
    data["rounds"] = 1
    for side in ("candidate", "stock"):
        data[side] = [r for r in data[side] if r["round"] == 1]
    code, out, rcode, text, _written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 2 and code != 0, out + text
    assert "stock lost its networkidle event: step" not in out + text
    assert "(not a lost networkidle event: stock has no other round on this step to show that it idles)" in text


def test_a_step_declared_not_idle_where_stock_is_idle_stays_a_broken_control(tmp_path, monkeypatch, capsys):
    data = _data()
    _by(data, "stock", 2, 7)["idle"] = True
    code, out, rcode, text, written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 2 and "BROKEN CONTROL  stock step 7 round 2 (idle): idle=True, declared not idle" in text, out + text
    assert "stock lost its networkidle event: step 7" not in out + text


def test_another_field_that_differs_in_the_round_of_a_lost_event_stays_a_difference(tmp_path, monkeypatch, capsys):
    data = _data()
    _by(data, "candidate", 1, 13)["title"] = "another title"
    code, out, rcode, text, _written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 1 and code == 1, out + text
    assert "FAIL  round 1 step 13 title: stock='Article 27: Compass news' candidate='another title'" in text
    assert "different (title), stock lost its networkidle event" in text and "FAIL  round 1 step 13 idle" not in text


def test_the_difference_ours_idle_stock_busy_is_dropped_only_in_the_round_of_a_lost_event(tmp_path, monkeypatch, capsys):
    data = _data()
    _by(data, "stock", 3, 5)["idle"] = False      # round 3, step 5: stock busy with no evidence at all, ours idle
    code, out, rcode, text, written = _run_both(data, tmp_path, monkeypatch, capsys)
    assert rcode == 2 and "FAIL  round 1 step 13 idle" not in text, out + text
    assert "FAIL  round 3 step 5 idle: stock=False candidate=True" in text and written["stock_lost_idle_count"] == 1


def test_the_two_programs_judge_with_one_function():
    assert getattr(report, "profile_p4", None) is not None
    assert report.profile_p4.judge is runner.profile_p4.judge


# How long the client waits is read from its driver, not chosen ------------------------------------------------------------------------

#: The method of the frame that starts the wait (playwright 1.61.0, playwright/driver/package/lib/coreBundle.js lines 23632 to 23640), and the lines of `_recalculateNetworkIdle` (22642 to 22645) that
#: delete the event.
DRIVER_SNIPPET = """      _startNetworkIdleTimer() {
        assert(!this._networkIdleTimer);
        if (this._firedLifecycleEvents.has("networkidle") || this._detachedScope.isClosed())
          return;
        this._networkIdleTimer = setTimeout(() => {
          this._firedNetworkIdleSelf = true;
          this._page.mainFrame()._recalculateNetworkIdle();
        }, %s);
      }
      _stopNetworkIdleTimer() {
      _recalculateNetworkIdle(frameThatAllowsRemovingNetworkIdle) {
        if (frameThatAllowsRemovingNetworkIdle !== this && this._firedLifecycleEvents.has("networkidle") && !isNetworkIdle) {
          this._firedLifecycleEvents.delete("networkidle");
          this.emit(_Frame.Events.RemoveLifecycle, "networkidle");
        }
      }
"""


def _driver(tmp_path, snippet):
    lib = tmp_path / "driver" / "package" / "lib"
    lib.mkdir(parents=True)
    (lib / "coreBundle.js").write_text("frame._startNetworkIdleTimer();\n" + snippet, encoding="utf-8")
    return tmp_path / "driver"


def test_how_long_the_client_waits_is_read_from_its_driver(tmp_path):
    profile_p4 = runner.profile_p4
    assert hasattr(profile_p4, "read_stock_idle_quiet_s")
    assert profile_p4.read_stock_idle_quiet_s(_driver(tmp_path, DRIVER_SNIPPET % "500")) == 0.5
    other = tmp_path / "other"
    other.mkdir()
    assert profile_p4.read_stock_idle_quiet_s(_driver(other, DRIVER_SNIPPET % "750")) == 0.75


@pytest.mark.parametrize("fixed", [('this._firedLifecycleEvents.delete("networkidle");', ""),
                                   ('this._firedLifecycleEvents.has("networkidle") || ', "")], ids=["no delete", "no early return"])
def test_a_driver_that_no_longer_has_the_fault_gives_no_number_and_the_exception_goes_off(tmp_path, fixed):
    profile_p4 = runner.profile_p4
    snippet = DRIVER_SNIPPET % "500"
    assert snippet.count(fixed[0]) == 1
    assert profile_p4.read_stock_idle_quiet_s(_driver(tmp_path, snippet.replace(*fixed))) is None


def test_a_driver_without_the_timer_gives_no_number_and_the_exception_stays_off(tmp_path):
    profile_p4 = runner.profile_p4
    assert hasattr(profile_p4, "read_stock_idle_quiet_s")
    assert profile_p4.read_stock_idle_quiet_s(_driver(tmp_path, "nothing here\n")) is None
    assert profile_p4.read_stock_idle_quiet_s(tmp_path / "no-such-folder") is None
