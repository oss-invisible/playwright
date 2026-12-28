"""Probe: ``page.goto`` of the client with ``wait_until`` ``commit`` and ``domcontentloaded``, where the client asks for
what happens before the load of a page at once, in ``ours``, ``pila`` and Mozilla's release.

A measurement, not a test, never merged. One scene per job: ``goto-short`` (a page of a few bytes) and ``goto-long``
(the long page of the translations test). A visit of an arm is, for each of the two words, a new window that is then
loaded a second time: the four readings are ``<word>-new`` and ``<word>-same``. Mozilla's release has one navigation
and no word, so it makes the same four loads and each reading of the others is read against the same window of it.

The wrapper of this revision does not name the version of the browser to the client, and a client that is not told it
never asks, so the probe states per arm whether it asks: ``pila`` yes, ``ours``, which is driven as it is driven today
and whose browser has no such command, no. The count of what was asked is checked: none for ``ours``, some for ``pila``.

The times are the ones the page reads of itself: ``request`` (request start to first byte), ``dom_content_loaded``
and ``load`` (both from the last byte). Rows: ``TRIAL {json}``. Times in ms.
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import final  # noqa: E402
import parts  # noqa: E402

ARMS = final.ARMS
SCENES = ("goto-short", "goto-long")
WORDS = ("commit", "domcontentloaded")
READINGS = tuple("%s-%s:%s" % (word, window, reading) for word in WORDS for window in ("new", "same")
                 for reading in ("request", "dom_content_loaded", "load"))
parts.ARMS_OF.update({scene: ARMS for scene in SCENES})
parts.TURNS.update({"goto-short": (10, 30), "goto-long": (8, 24)})

SHORT = (b"<!doctype html><meta charset=\"utf-8\"><title>short</title><body><p>short</p><script>window.probe = {done: false};"
         b"addEventListener('load', () => setTimeout(() => { probe.done = true; }, 0));</script>")
TIMES_JS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {request: n.responseStart - n.requestStart, dom_content_loaded: n.domContentLoadedEventEnd - n.responseEnd,
          load: n.loadEventEnd - n.responseEnd}; })()"""


class _Short(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        found = self.path == "/short"
        data = SHORT if found else b""
        head = "HTTP/1.1 %s\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %d\r\nCache-Control: no-store\r\n\r\n" % (
            "200 OK" if found else "404 Not Found", len(data))
        self.wfile.write(head.encode("ascii") + data)


def scene_run(scene, machine, failed):
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case
    from _hundred_scripts import SETTLE_S, size_as_page
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
    from _servers import LocalServer
    from _stock_twin import PRODUCT_FOCUS_PREFS, RETAIL_FOCUS_PREFS
    from _waits import wait_until
    from _window_origin import CASES, DEADLINE_S
    from invisible_core.juggler import lifecycle
    from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import _fresh_page

    long = scene == "goto-long"
    if long:
        sites = {arm: case._Site() for arm in ARMS}
        for site in sites.values():
            site.__enter__()
        address = {arm: sites[arm].url("/page") for arm in ARMS}
        done = "!!(window.probe && window.probe.snapshots && window.probe.snapshots.length >= 2)"
    else:
        sites = {arm: LocalServer(("127.0.0.1", 0), _Short) for arm in ARMS}
        for site in sites.values():
            threading.Thread(target=site.serve_forever, daemon=True).start()
        address = {arm: "http://127.0.0.1:%d/short" % sites[arm].server_address[1] for arm in ARMS}
        done = "!!(window.probe && window.probe.done)"
    times = {phase: {reading: {arm: [] for arm in ARMS} for reading in READINGS} for phase in ("fresh", "rest")}
    own, sessions, drivers, size = {}, {}, {}, None
    served = dict.fromkeys(ARMS, 0)
    asked, visiting = dict.fromkeys(ARMS, 0), [None]
    send = lifecycle.Lifecycle._signal_early

    def counted(self, frame_id, wanted):
        if wanted and self._early_signals and visiting[0]:
            asked[visiting[0]] += 1
        send(self, frame_id, wanted)

    lifecycle.Lifecycle._signal_early = counted
    # in the place of what each object took from the version it was not told
    lifecycle.Lifecycle._early_signals = property(lambda self: visiting[0] == "pila", lambda self, value: None)
    try:
        for arm in ARMS:
            try:
                if arm == "retail":
                    reference = RetailSession(retail_executable(), CASES[parts.CASE][0], prefs=dict(RETAIL_FOCUS_PREFS), hidden=True)
                    reference.__enter__()
                    sessions[arm] = reference
                    drivers[arm] = RetailDriver(reference)
                    continue
                own[arm] = parts.Own()
                own[arm].open(arm, extra_prefs=dict(PRODUCT_FOCUS_PREFS))
                page = own[arm].call(lambda: own[arm].browser.new_context().new_page())
                drivers[arm] = PlaywrightDriver(page, None)
                if size is None:
                    size = own[arm].call(lambda: page.evaluate("[innerWidth, innerHeight]"))
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        def ready(page):
            wait_until(lambda: page.eval(done), DEADLINE_S, lambda: page.wait_for_timeout(20))
            assert page.eval(done), "the page did not end"

        def read(arm, page, word, window, got):
            for reading, value in page.eval(TIMES_JS).items():
                got["%s-%s:%s" % (word, window, reading)] = value
            parts.seen(arm, page.eval(parts.VALUES_JS), "%s " % window)

        def client_visit(arm, words):
            def steps():                    # in the thread of the client of this arm
                got = {}
                for word in words:
                    with _fresh_page(drivers[arm]) as page:
                        page.wait_for_timeout(int(SETTLE_S * 1000))
                        for window in ("new", "same"):
                            page.page.goto(address[arm], wait_until=word, timeout=30000)
                            ready(page)
                            read(arm, page, word, window, got)
                return got

            return own[arm].call(steps)

        def retail_visit(arm, words):
            got = {}
            for word in words:
                with case._new_window(drivers[arm]) as page:
                    size_as_page(page, size)
                    page.wait_for_timeout(int(SETTLE_S * 1000))
                    for window in ("new", "same"):
                        page.goto(address[arm])
                        ready(page)
                        read(arm, page, word, window, got)
            return got

        def visit(arm):
            served[arm] += 1
            words = WORDS if served[arm] % 2 else tuple(reversed(WORDS))
            visiting[0] = arm
            try:
                return (retail_visit if arm == "retail" else client_visit)(arm, words)
            finally:
                visiting[0] = None

        def keep(phase, arm, got):
            for reading in READINGS:
                times[phase][reading][arm].append(got[reading])

        def summarise(phase):
            for reading in READINGS:
                parts.arm_rows(scene, machine, phase, reading, times[phase][reading])

        parts.take_turns(scene, machine, visit, failed, lambda: None, keep, summarise)
    finally:
        lifecycle.Lifecycle._signal_early = send
        del lifecycle.Lifecycle._early_signals
        for reference in sessions.values():
            try:
                reference.__exit__(None, None, None)
            except Exception as error:  # noqa: BLE001
                parts.row(kind="error", scenario=scene, machine=machine, arm="close", error=type(error).__name__)
        for browser in own.values():
            browser.close()
        for site in sites.values():
            if long:
                site.__exit__(None, None, None)
            else:
                site.shutdown()
                site.server_close()
    wrong = asked["ours"] != 0 or asked["pila"] == 0
    parts.row(kind="check", scenario=scene, machine=machine, asked_early=asked, wrong=wrong)
    return [arm for arm in ARMS if not times["rest"][READINGS[-1]][arm]], wrong


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=SCENES)
    parser.add_argument("--machine", type=int, default=1)
    parser.add_argument("--report", default="")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.report:
        final.report(args.report)
        return
    parts.SMOKE = args.smoke
    failed = parts.Failed(args.scenario, args.machine)
    try:
        without, wrong = scene_run(args.scenario, args.machine, failed)
    except BaseException as error:  # noqa: BLE001
        parts.row(kind="error", scenario=args.scenario, machine=args.machine, arm="all", error=parts.told(error))
        without, wrong = ["all"], True
    differ = parts.values_rows(args.scenario, args.machine)
    parts.row(kind="note", scenario=args.scenario, machine=args.machine, arms_without_a_number=without,
              arms_failed=sorted(failed.arms), red=parts.RED, values_differ=differ)
    sys.stdout.flush()
    broken = bool(without or wrong or failed.arms)
    os._exit(1 if broken or (not args.smoke and (parts.RED or differ)) else 0)


if __name__ == "__main__":
    main()
