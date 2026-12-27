"""A page is born without the agents of the client: what the client and the page read of it is what Playwright reads of its own Firefox.

The agents of a document are made when something needs them, so a popup, the first about:blank of a new page or a page nothing listens to has none. Every test below runs
the same steps twice, in the same job and against the same server: first with Playwright driving its own Firefox, then with ours. The expectation of each test is what
the first run reads; nothing here is written down by hand. Where the steps could read nothing and so agree by accident, the first run is also held to the thing the case is
about (``BrokenControl``).

No step waits for a time. A wait ends on an event: the page tells the server that it has painted, a held response is released by the request that follows it, a message is
looked for until it is there.
"""
from __future__ import annotations

import re
import threading
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

import pytest

from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import BrokenControl, OwnDisplay, stock_client
from _waits import GESTURE_NEVER_EXPIRES, round_trip, wait_until
import _reference_profile

pytestmark = pytest.mark.e2e

#: A wait that only ends a run whose event never came.
HANG_S = 30

#: What a listener keeps of an event of the mouse.
LISTEN = ("for (const type of ['mousedown', 'mouseup', 'click', 'wheel']) %s.addEventListener(type, "
          "e => got.push([e.type, e.clientX, e.clientY, e.button, e.isTrusted, Math.sign(e.deltaY || 0)]), {passive: true});")

#: Three frames of a window: it has painted, and Firefox takes input for its document.
PAINTED = "%s.requestAnimationFrame(() => %s.requestAnimationFrame(() => %s.requestAnimationFrame(() => { %s })));"

BUTTONS = {
    # The opener writes the document of its popup.
    "written": "const w = window.open(); w.document.write('<title>w</title><p id=\"w\">written</p>'); w.document.close();",
    # The opener listens to the input of its popup, so that nothing asks the popup.
    "listening": ("const w = window.open(); window.painted = false; window.got = [];" + LISTEN % "w.document"
                  + PAINTED % ("w", "w", "w", "painted = true;")),
    # The opener logs in the about:blank of its popup and sends it away: before the navigation starts...
    "before": "const w = window.open(); w.console.log('opener-wrote'); w.location = '/page?tag=away';",
    # ...and while its address is asked and not yet answered.
    "after": "const w = window.open('/held?tag=away'); w.console.log('opener-wrote'); fetch('/release?tag=away');",
    "open": "window.open();",
}


class Sites:
    def __init__(self):
        self.events = events = {}

        def event(name):
            return events.setdefault(name, threading.Event())

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def log_message(self, *args):
                pass

            def answer(self, status, body=b""):
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:      # a request the browser gave up before its answer
                    self.close_connection = True

            def do_GET(self):
                url = urlsplit(self.path)
                query = {name: values[0] for name, values in parse_qs(url.query).items()}
                tag = query.get("tag", "")
                if url.path == "/no-document":
                    return self.answer(int(query["status"]))
                if url.path in ("/release", "/painted"):
                    event("%s:%s" % (url.path[1:], tag)).set()
                    return self.answer(204)
                if url.path == "/held":
                    event("arrived:" + tag).set()
                    event("release:" + tag).wait(HANG_S)
                if url.path == "/releasing":
                    event("release:" + query["held"]).set()
                if url.path == "/events":
                    script = "window.got = [];" + LISTEN % "window" + PAINTED % ("window", "window", "window", "fetch('/painted' + location.search);")
                    return self.answer(200, ("<!doctype html><meta charset=\"utf-8\"><title>events</title><body style=\"height:3000px\">"
                                             "<script>%s</script>" % script).encode())
                buttons = "".join('<button id="%s">%s</button><script>document.getElementById("%s").onclick = () => { %s };</script>'
                                  % (name, name, name, code) for name, code in BUTTONS.items()) if url.path == "/opener" else ""
                self.answer(200, ("<!doctype html><meta charset=\"utf-8\"><title>%s</title>%s<script>console.log('%s-log');</script>"
                                  "<script>throw new Error('%s-threw');</script>" % (tag, buttons, tag, tag)).encode())

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def at(self, path, host="127.0.0.1"):
        return "http://%s:%d%s" % (host, self.server.server_address[1], path)

    def happened(self, name):
        return self.events.setdefault(name, threading.Event()).wait(HANG_S)

    def close(self):
        for event in list(self.events.values()):
            event.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


@pytest.fixture
def sites():
    served = Sites()
    yield served
    served.close()


def on_stock(sites, steps):
    def run():
        with stock_client()() as p, OwnDisplay() as display:
            browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs(GESTURE_NEVER_EXPIRES))
            try:
                return steps(browser.new_context(), sites)
            finally:
                browser.close()

    return in_a_thread_of_its_own(run)


def on_ours(sites, steps, firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    sites.events.clear()
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        return steps(browser.new_context(), sites)


def both(sites, steps, firefox_binary):
    stock = on_stock(sites, steps)
    return stock, on_ours(sites, steps, firefox_binary)


def failure_of(call):
    """What a call that should fail raises: the class, and the code of Firefox in its message. ``None`` when it does not."""
    try:
        call()
    except Exception as error:
        code = re.search(r"NS_[A-Z_]+", str(error))
        return type(error).__name__, code.group(0) if code else None
    return None


def popup_of(page, button):
    with page.expect_popup() as opened:
        page.click("#" + button)
    return opened.value


def texts(page, **kwargs):
    return [message.text for message in page.console_messages(**kwargs)]


def errors(page, **kwargs):
    return [error.message for error in page.page_errors(**kwargs)]


def wrote_its_document(context, sites):
    page = context.new_page()
    page.goto(sites.at("/opener?tag=opener"))
    popup = popup_of(page, "written")
    written = popup.locator("#w").text_content()
    return {"written": written, "url": popup.url, "href": popup.evaluate("location.href"), "title": popup.title()}


def test_a_popup_reads_what_its_opener_wrote_in_it(firefox_binary, sites):
    """A popup of window.open() that only its opener has touched. Source: Playwright's own Firefox, the same steps in this job."""
    stock, ours = both(sites, wrote_its_document, firefox_binary)
    if stock["written"] != "written":
        raise BrokenControl("stock does not read what the opener wrote: %r" % stock)
    assert ours == stock


@pytest.mark.parametrize("status", [204, 205])
def test_a_first_navigation_that_brings_no_document_ends_as_on_stock(firefox_binary, sites, status):
    """The first navigation of a page is answered with no document. Source: Playwright's own Firefox, the same steps in this job; for 204 also playwright-python,
    tests/async/test_navigation.py, test_goto_should_fail_when_server_returns_204, which expects NS_BINDING_ABORTED."""
    def steps(context, sites):
        page = context.new_page()
        failed = failure_of(lambda: page.goto(sites.at("/no-document?status=%d" % status)))
        url = page.url
        response = page.goto(sites.at("/page?tag=next"))
        return {"failed": failed, "url": url, "next": (response.status, page.url, page.title())}

    stock, ours = both(sites, steps, firefox_binary)
    if status == 204 and (stock["failed"] is None or stock["failed"][1] != "NS_BINDING_ABORTED"):
        raise BrokenControl("stock does not fail the goto of a 204 with NS_BINDING_ABORTED: %r" % stock)
    assert ours == stock


def second_goto_before_the_first_commits(context, sites):
    page = context.new_page()
    first, second = sites.at("/held?tag=first"), sites.at("/releasing?held=first&tag=second")
    seen = {}

    def go_again(request):
        # The first request is at the server, which holds its answer until it is asked for the second.
        seen["arrived"] = sites.happened("arrived:first")
        seen["failed_second"] = failure_of(lambda: seen.update(response=page.goto(second)))

    page.once("request", go_again)
    failed_first = failure_of(lambda: page.goto(first))
    wait_until(lambda: "response" in seen or seen.get("failed_second"), HANG_S, round_trip(context))
    response = seen.get("response")
    return {"arrived": seen.get("arrived"), "first_failed": failed_first is not None and failed_first[0],
            "second_failed": seen.get("failed_second"), "second": response and (response.status, response.url),
            "url": page.url, "title": page.title()}


def test_a_second_goto_before_the_first_commits_wins_as_on_stock(firefox_binary, sites):
    """A new page is sent to one address and, while its answer is still held, to another. Source: Playwright's own Firefox, the same steps in this job. The words of
    the error of the first goto are the client's, no page reads them: that it fails, and with which class."""
    stock, ours = both(sites, second_goto_before_the_first_commits, firefox_binary)
    if stock["arrived"] is not True or stock["title"] != "second":
        raise BrokenControl("stock did not reach the second page over a first one still unanswered: %r" % stock)
    assert ours == stock


def closed_at_birth(context, sites):
    read = {}
    page = context.new_page()
    page.close()
    read["new page closed"] = page.is_closed()

    page = context.new_page()

    def close_it(request):
        read["arrived"] = sites.happened("arrived:gone")
        page.close()

    page.once("request", close_it)
    failed = failure_of(lambda: page.goto(sites.at("/held?tag=gone")))
    read["goto of the closed page"] = failed and failed[0]
    read["navigating page closed"] = page.is_closed()

    opener = context.new_page()
    opener.goto(sites.at("/opener?tag=opener"))
    popup = popup_of(opener, "open")
    popup.close()
    read["popup closed"] = popup.is_closed()

    # What is left still works.
    after = context.new_page()
    response = after.goto(sites.at("/page?tag=next"))
    read["next"] = (response.status, after.title(), opener.title(), len(context.pages))
    return read


def test_a_page_closed_as_soon_as_it_is_born_leaves_the_others_as_on_stock(firefox_binary, sites):
    """A page is closed at birth, during its first navigation, and as a popup: each is the loss of a page that has no frame and nothing born in it. Source:
    Playwright's own Firefox, the same steps in this job."""
    stock, ours = both(sites, closed_at_birth, firefox_binary)
    if stock["arrived"] is not True:
        raise BrokenControl("the page was not closed during its navigation: %r" % stock)
    assert ours == stock


def what_was_said_with_no_listener(context, sites):
    page = context.new_page()
    pump = round_trip(context)
    read = {}
    for step, host, tag in (("first", "127.0.0.1", "a"), ("same site", "127.0.0.1", "b"), ("other site", "localhost", "c")):
        page.goto(sites.at("/page?tag=" + tag, host))
        # An uncaught error reaches the client after the console's own listener heard it: it is looked for until it is there.
        arrived = wait_until(lambda said=tag: said + "-log" in texts(page) and any(said + "-threw" in error for error in errors(page)), HANG_S, pump)
        read[step] = {"arrived": arrived, "messages": texts(page), "errors": errors(page),
                      "all messages": texts(page, filter="all"), "all errors": errors(page, filter="all")}
    return read


def test_console_messages_and_page_errors_hold_what_was_said_with_no_listener(firefox_binary, sites):
    """Read after each goto, with no listener ever set, then across two more documents, one of another site. Source: Playwright's own Firefox, the same steps in
    this job."""
    stock, ours = both(sites, what_was_said_with_no_listener, firefox_binary)
    if not all(read["arrived"] for read in stock.values()):
        raise BrokenControl("stock does not hold what its own page said: %r" % stock)
    assert ours == stock


@pytest.mark.parametrize("button", ["before", "after"])
def test_what_the_opener_logged_in_a_popup_that_then_navigates_is_kept(firefox_binary, sites, button):
    """A line logged in the about:blank of a popup before its document is gone, with nothing listening. Source: Playwright's own Firefox, the same steps in
    this job."""
    def steps(context, sites):
        page = context.new_page()
        page.goto(sites.at("/opener?tag=opener"))
        popup = popup_of(page, button)
        popup.wait_for_url(sites.at("/page?tag=away" if button == "before" else "/held?tag=away"))
        arrived = wait_until(lambda: "away-log" in texts(popup, filter="all"), HANG_S, round_trip(context))
        return {"arrived": arrived, "messages": texts(popup, filter="all")}

    stock, ours = both(sites, steps, firefox_binary)
    if not stock["arrived"] or "opener-wrote" not in stock["messages"]:
        raise BrokenControl("stock does not hold what the opener logged in the popup: %r" % stock)
    assert ours == stock


def mouse_of(events):
    """The click as it is, and of the wheel only what does not depend on how a wheel is turned: our client turns it in the notches of a mouse, as a user does,
    where Playwright sends one event of the whole distance. So: the page got it, it is trusted and it goes down."""
    return {"click": [event[:5] for event in events if event[0] != "wheel"],
            "wheel": sorted({(event[4], event[5]) for event in events if event[0] == "wheel"})}


def click_and_wheel(page):
    page.mouse.move(20, 30)
    page.mouse.click(20, 30)
    page.mouse.wheel(0, 120)


def heard_by(page, context):
    """``got`` of ``page``, once the click and the wheel are both in it."""
    both_heard = "() => got.some(e => e[0] === 'click') && got.some(e => e[0] === 'wheel')"
    heard = wait_until(lambda: page.evaluate(both_heard), HANG_S, round_trip(context))
    return dict(mouse_of(page.evaluate("() => got")), heard=heard)


def mouse_on_a_popup_just_born(context, sites):
    page = context.new_page()
    page.goto(sites.at("/opener?tag=opener"))
    popup = popup_of(page, "listening")
    # Asked of the opener, and by evaluate: the popup is the window in front, and nothing has to be asked of it.
    painted = wait_until(lambda: page.evaluate("() => painted"), HANG_S, round_trip(context))
    click_and_wheel(popup)
    return dict(heard_by(page, context), painted=painted)


def mouse_after_a_goto_that_waited_for_the_commit(context, sites):
    page = context.new_page()
    page.goto(sites.at("/events?tag=commit"), wait_until="commit")
    painted = sites.happened("painted:commit")
    click_and_wheel(page)
    return dict(heard_by(page, context), painted=painted)


@pytest.mark.parametrize("steps", [mouse_on_a_popup_just_born, mouse_after_a_goto_that_waited_for_the_commit])
def test_a_raw_click_and_wheel_reach_a_page_nothing_has_asked(firefox_binary, sites, steps):
    """What the page received of page.mouse, with no locator and no evaluate before it. Source: Playwright's own Firefox, the same steps in this job (of the
    wheel, what mouse_of says)."""
    stock, ours = both(sites, steps, firefox_binary)
    if not stock["heard"]:
        raise BrokenControl("the page of stock heard no click and wheel: %r" % stock)
    assert ours == stock


def test_a_raw_click_and_wheel_on_a_new_page_end_and_leave_it_working(firefox_binary, sites):
    """The same calls on a new page that has navigated nowhere. Source: Playwright's own Firefox, the same steps in this job."""
    def steps(context, sites):
        page = context.new_page()
        click_and_wheel(page)
        response = page.goto(sites.at("/page?tag=next"))
        return response.status, page.title()

    stock, ours = both(sites, steps, firefox_binary)
    assert ours == stock
