"""The first click of a document reaches the page while a served browser serves many clients at once.

Eight clients of one served browser visit the site of the bench, each in a context of its own, and the click on the file link is the first mouse gesture of its
document. Before it the client does nothing, waits for two frames of the page, or waits by timer for as long as two frames took: a lost click must be none in
all three, so that a wait never stands in for the click. A lost click is one Playwright reports as not handled; what the page received is read right after.
"""
from __future__ import annotations

import statistics
import threading
import uuid

import pytest

import _load
from _stock_twin import stock_client

# A guard, not a threshold: the whole test took 950 s on a Linux runner (run 51477746274), past the 900 s every test of the job gets by default.
pytestmark = [pytest.mark.e2e, pytest.mark.timeout(2100)]

CLIENTS = 8
ROUNDS = 150
AT_ONCE, AFTER_TWO_FRAMES, AFTER_A_TIMER = ARMS = ("at once", "after two frames", "after a timer")
CLICKS_PER_ARM = CLIENTS * ROUNDS // len(ARMS)
TWO_FRAMES = ("() => new Promise(done => { const from = performance.now();"
              " requestAnimationFrame(() => requestAnimationFrame(() => done(performance.now() - from))); })")
BY_TIMER = "ms => new Promise(done => setTimeout(done, ms))"
LISTEN = ("() => { window.seen = []; for (const type of ['mousemove', 'mousedown', 'mouseup', 'click'])"
          " addEventListener(type, () => window.seen.push(type + ' ' + Math.round(performance.now())), true); }")
RECEIVED = "() => ({events: window.seen, hasFocus: document.hasFocus(), visibility: document.visibilityState, at: Math.round(performance.now())})"


def test_no_first_click_is_lost_under_the_load_of_many_clients(firefox_binary, tmp_path):
    from invisible_playwright._juggler.remote import launch_server

    lock = threading.Lock()
    clicks, lost = dict.fromkeys(ARMS, 0), {arm: [] for arm in ARMS}
    frames, others = [], []

    def visit(page, base, arm):
        page.goto(base + "/")
        page.route("**/again*", lambda route: route.continue_())
        page.goto(base + "/again")
        page.wait_for_selector("body[data-data]")
        page.evaluate(LISTEN)
        if arm == AFTER_TWO_FRAMES:
            took = page.evaluate(TWO_FRAMES)
            with lock:
                frames.append(took)
        elif arm == AFTER_A_TIMER:
            with lock:
                mean = statistics.fmean(frames or [32.0])
            page.evaluate(BY_TIMER, mean)
        try:
            with page.expect_download() as download:
                page.click("#dl")
        except Exception as error:
            if "did not handle mouse event" not in str(error):
                raise
            received = page.evaluate(RECEIVED)
            with lock:
                clicks[arm] += 1
                lost[arm].append(received)
            return
        download.value.save_as(str(tmp_path / ("f-%s.bin" % uuid.uuid4().hex)))
        with lock:
            clicks[arm] += 1

    def one(number, base, endpoint):
        try:
            with stock_client()() as playwright:
                browser = playwright.firefox.connect(endpoint)
                try:
                    for turn in range(ROUNDS):
                        context = browser.new_context()
                        try:
                            visit(context.new_page(), base, ARMS[(number + turn) % len(ARMS)])
                        finally:
                            context.close()
                finally:
                    browser.close()
        except BaseException as error:
            others.append(repr(error)[:600])

    with _load.Site() as base, launch_server(seed=20260723, binary_path=firefox_binary, headless=True) as server:
        threads = [threading.Thread(target=one, args=(number, base, server.ws_endpoint)) for number in range(CLIENTS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    report = "\n".join(["%s: %d clicks, %d lost; the pages of the first lost ones had %s" % (arm, clicks[arm], len(lost[arm]), lost[arm][:5]) for arm in ARMS]
                       + ["errors of the clients: %s" % others])
    print(report)
    assert ({arm: len(found) for arm, found in lost.items()}, clicks, others) == (dict.fromkeys(ARMS, 0), dict.fromkeys(ARMS, CLICKS_PER_ARM), []), report
