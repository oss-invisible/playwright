"""A probe, not a test: the one mouse move a client sends right after ``page.goto`` of a document that holds a frame of another site.

Every document (the outer one and the frame) writes down every ``mousemove`` it hears, with its time, and tells the server. A load where the frame does not
hear the move is written down whole: what each document heard, what the point hits, and whether a second move reaches the frame.

Modes: ``flake`` (the frame/move cell of the e2e, over and over), ``painted`` (two animation frames in both documents before the move: the control),
``raf`` (the frame's first animation frame after its load blocks 1 s: it is loaded and not painted when the move leaves), ``hold`` (the server holds the
response of the frame: it is not there when the move leaves). ``rest``: ``over`` leaves the pointer where the last move put it (as the e2e), ``away`` moves
it off the frame before the navigation.
Engines: ``ours``, ``stock`` (Playwright's Firefox), ``stock-fission`` (the same with Fission on), ``retail`` (the input of the system, Windows)."""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "tests"
sys.path.insert(0, str(TESTS))

from _fission_frames import Sites, launch, new_page, wait_frame  # noqa: E402
from _input_of_a_client import FRAME_STYLE, PAINTED_JS  # noqa: E402
from _waits import wait_until  # noqa: E402

BLOCK_MS = 1000
HOLD_S = 1.5
HEAR_S = 3.0
DETAILED = 8

LOG = """<script>
const DOC = '%s';
const run = new URLSearchParams(location.search).get('run');
window.log = [];
const clock = t => Math.round((performance.timeOrigin + t) * 10) / 10;
function say(what, extra) {
  const rec = Object.assign({what, at: clock(performance.now())}, extra || {});
  window.log.push(rec);
  navigator.sendBeacon('/got?' + new URLSearchParams(Object.assign({run, doc: DOC}, rec)));
}
addEventListener('mousemove', e => say('mousemove', {x: e.clientX, y: e.clientY, on: e.target.nodeName, born: clock(e.timeStamp)}), {capture: true, passive: true});
addEventListener('DOMContentLoaded', () => say('dcl'));
addEventListener('load', () => { say('load'); requestAnimationFrame(() => requestAnimationFrame(() => say('painted'))); });
</script>"""

BLOCK = """<script>
if (new URLSearchParams(location.search).get('mode') === 'raf')
  addEventListener('load', () => requestAnimationFrame(() => { const t = performance.now(); say('block'); while (performance.now() - t < %d) {} say('unblock'); }));
</script>""" % BLOCK_MS

BODY = "<body style='margin:0;overflow:hidden'><input id=k style='position:absolute;left:10px;top:250px'>"
FRAME_PAGE = "<!doctype html><meta charset=utf-8><title>frame</title>" + (LOG % "frame") + BLOCK + BODY
OUTER_PAGE = "<!doctype html><meta charset=utf-8><title>outer</title>" + (LOG % "outer") + BODY


def routes(sites) -> None:
    def outer(request) -> str:
        src = sites.url("B", "/page") + "?" + request.path.partition("?")[2]
        return OUTER_PAGE + "<iframe src='%s' style='%s'></iframe>" % (src, FRAME_STYLE)

    def frame(request) -> str:
        if request.query.get("mode") == ["hold"]:
            time.sleep(HOLD_S)
        return FRAME_PAGE

    for site in ("A", "B"):
        sites.route(site, "/got", "")
    sites.route("B", "/page", frame)
    sites.route("A", "/outer", outer)


def next_x(i: int, pointer: list) -> int:
    x = 100 + 10 * (i % 7)
    return x + 100 if x == pointer[0] else x


# -- the driver's engines (ours, Playwright's Firefox) ------------------------------------------------------------------------------------------------------------

def moves(target) -> list:
    return target.evaluate("() => (window.log || []).filter(r => r.what === 'mousemove')")


def near(rows: list, x: int) -> bool:
    return any(abs(float(r["x"]) - x) <= 3 for r in rows)


def one_load(page, sites, mode: str, rest: str, i: int, pointer: list, settle: float) -> dict:
    if rest == "away":
        page.mouse.move(600, 400)
        pointer[0] = 600
    x = next_x(i, pointer)
    query = "?run=%s-%s-%d&mode=%s" % (mode, rest, i, mode)
    path = "/page" + query
    t0 = time.perf_counter()
    page.goto(sites.url("A", "/outer") + query, wait_until="domcontentloaded" if mode == "hold" else "load")
    t1 = time.perf_counter()
    frame = None
    if mode != "hold":
        frame = wait_frame(page, sites.origin["B"], path, seconds=30)
    if mode == "painted":
        frame.evaluate(PAINTED_JS)
        page.evaluate(PAINTED_JS)
    if settle:
        page.evaluate(PAINTED_JS)
        page.wait_for_timeout(settle * 1000)
    t2 = time.perf_counter()
    page.mouse.move(x, 120)
    t3 = time.perf_counter()
    pointer[0] = x
    if mode == "hold":
        frame = wait_frame(page, sites.origin["B"], path, seconds=30)
        frame.wait_for_load_state("load")
    heard = wait_until(lambda: near(moves(frame), x), HEAR_S, lambda: page.wait_for_timeout(20))
    outer_got = near(moves(page), x)
    rec = {"i": i, "x": x, "goto_ms": round((t1 - t0) * 1000), "to_move_ms": round((t2 - t1) * 1000), "move_ms": round((t3 - t2) * 1000),
           "heard": heard, "outer": outer_got}
    if not heard:
        rec["outer_log"] = page.evaluate("() => window.log")
        rec["frame_log"] = frame.evaluate("() => window.log")
        rec["hit"] = page.evaluate("x => document.elementFromPoint(x, 120).nodeName", x)
        page.mouse.move(x + 5, 120)
        pointer[0] = x + 5
        rec["second_heard"] = wait_until(lambda: near(moves(frame), x + 5), HEAR_S, lambda: page.wait_for_timeout(20))
        rec["frame_after"] = moves(frame)
        rec["outer_after"] = moves(page)
    return rec


def other_process(page, sites) -> bool:
    page.goto(sites.url("A", "/outer") + "?run=oop&mode=flake")
    frame = wait_frame(page, sites.origin["B"], "/page?run=oop&mode=flake", seconds=30)
    page.evaluate("() => { window.ticks = []; window.tid = setInterval(() => ticks.push(performance.timeOrigin + performance.now()), 10); }")
    span = frame.evaluate("() => { const a = performance.timeOrigin + performance.now(); while (performance.timeOrigin + performance.now() - a < 600) {} "
                          "return [a, performance.timeOrigin + performance.now()]; }")
    ticks = page.evaluate("() => { clearInterval(window.tid); return window.ticks; }")
    return any(span[0] + 50 < t < span[1] - 50 for t in ticks)


def report(engine: str, mode: str, rest: str, recs: list, losses) -> None:
    lost = [r for r in recs if not r["heard"]]
    summary = {"engine": engine, "mode": mode, "rest": rest, "loads": len(recs), "frame_heard": len(recs) - len(lost),
               "frame_and_outer": sum(1 for r in recs if r["heard"] and r["outer"]),
               "lost_outer_only": sum(1 for r in lost if r["outer"]), "lost_neither": sum(1 for r in lost if not r["outer"]),
               "lost_second_heard": sum(1 for r in lost if r.get("second_heard"))}
    print("SUMMARY " + json.dumps(summary), flush=True)
    for r in lost[:DETAILED]:
        print("LOST " + json.dumps({"engine": engine, "mode": mode, "rest": rest, **r}), flush=True)
    for r in lost:
        losses.write(json.dumps({"engine": engine, "mode": mode, "rest": rest, **r}) + "\n")


def run_driver(engine: str, page, sites, args, losses) -> None:
    print("engine=%s frame_in_other_process=%s" % (engine, other_process(page, sites)), flush=True)
    for mode in args.mode.split(","):
        for rest in args.rest.split(","):
            pointer, recs, i = [None], [], 0
            end = time.monotonic() + args.seconds
            while (time.monotonic() < end) if args.seconds else (i < args.loads):
                recs.append(one_load(page, sites, mode, rest, i, pointer, args.settle))
                i += 1
                if i % 200 == 0:
                    print("progress %s %s %s loads=%d lost=%d" % (engine, mode, rest, i, sum(1 for r in recs if not r["heard"])), flush=True)
            report(engine, mode, rest, recs, losses)


# -- retail, driven by the input of the system --------------------------------------------------------------------------------------------------------------------

def run_retail(sites, args, losses) -> None:
    from _retail_reference import RetailDriver, RetailSession, retail_executable
    from test_the_first_input_of_a_client_is_heard_no_earlier_than_retail_hears_a_user_e2e import _LOAD_JS, _SystemInput

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        session.set_inner_size((800, 500))
        driver = RetailDriver(session)
        inputs = _SystemInput()
        origin = driver.chrome.script(_LOAD_JS, (sites.url("A", "/outer") + "?run=warm&mode=flake",))

        def move(x: float, y: float) -> None:
            width, height = inputs._user32.GetSystemMetrics(0), inputs._user32.GetSystemMetrics(1)
            px, py = (origin["x"] + x) * origin["dpr"], (origin["y"] + y) * origin["dpr"]
            inputs._mouse_event(inputs.MOVE | inputs.ABSOLUTE, round(px * 65535 / (width - 1)), round(py * 65535 / (height - 1)))

        def log(run: str, site: str) -> list:
            return [{k: v[0] for k, v in r["query"].items()} for r in sites.seen(site, "/got") if r["query"].get("run") == [run]]

        def has(run: str, site: str, what: str) -> bool:
            return any(r["what"] == what for r in log(run, site))

        def got(run: str, site: str, x: int) -> bool:
            return near([r for r in log(run, site) if r["what"] == "mousemove"], x)

        def pause() -> None:
            time.sleep(0.02)

        for mode in args.mode.split(","):
            for rest in args.rest.split(","):
                pointer, recs = [None], []
                for i in range(args.loads):
                    if rest == "away":
                        move(600, 400)
                        pointer[0] = 600
                        time.sleep(0.1)
                    x = next_x(i, pointer)
                    run = "%s-%s-%d" % (mode, rest, i)
                    driver.chrome.script(_LOAD_JS, (sites.url("A", "/outer") + "?run=%s&mode=%s" % (run, mode),))
                    assert wait_until(lambda: has(run, "A", "dcl" if mode == "hold" else "load"), 30, pause), "retail: no %s of the outer document" % run
                    if mode == "painted":
                        assert wait_until(lambda: has(run, "A", "painted") and has(run, "B", "painted"), 30, pause), "retail: %s never painted" % run
                    if args.settle:
                        assert wait_until(lambda: has(run, "A", "painted"), 30, pause), "retail: the outer document of %s never painted" % run
                        time.sleep(args.settle)
                    move(x, 120)
                    pointer[0] = x
                    if mode == "hold":
                        assert wait_until(lambda: has(run, "B", "load"), 30, pause), "retail: no load of the frame of %s" % run
                    heard = wait_until(lambda: got(run, "B", x), HEAR_S, pause)
                    rec = {"i": i, "x": x, "heard": heard, "outer": got(run, "A", x)}
                    if not heard:
                        rec["outer_log"], rec["frame_log"] = log(run, "A"), log(run, "B")
                        move(x + 5, 120)
                        pointer[0] = x + 5
                        rec["second_heard"] = wait_until(lambda: got(run, "B", x + 5), HEAR_S, pause)
                        rec["frame_after"] = [r for r in log(run, "B") if r["what"] == "mousemove"]
                        rec["outer_after"] = [r for r in log(run, "A") if r["what"] == "mousemove"]
                    recs.append(rec)
                report("retail", mode, rest, recs, losses)


BURN = """import random, time
while True:
    end = time.perf_counter() + random.uniform(0.02, 0.4)
    while time.perf_counter() < end:
        pass
    time.sleep(random.uniform(0.01, 0.2))
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="ours")
    parser.add_argument("--mode", default="flake")
    parser.add_argument("--rest", default="over")
    parser.add_argument("--loads", type=int, default=20)
    parser.add_argument("--seconds", type=float, default=0)
    parser.add_argument("--burn", type=int, default=0)
    parser.add_argument("--settle", type=float, default=0, help="seconds between the two frames of the outer document and the move")
    args = parser.parse_args()
    if sys.platform == "win32":
        import _os_cursor

        _os_cursor.park()
    burners = [subprocess.Popen([sys.executable, "-c", BURN]) for _ in range(args.burn)]
    try:
        with Sites() as sites, open("losses.jsonl", "a", encoding="utf-8") as losses:
            routes(sites)
            for engine in args.engine.split(","):
                if engine == "retail":
                    run_retail(sites, args, losses)
                elif engine == "ours":
                    import pytest
                    import _lab_egress

                    with pytest.MonkeyPatch.context() as patch:
                        _lab_egress.install(patch, Path(tempfile.mkdtemp()))
                        with launch(os.environ["INVPW_BINARY_PATH"]) as browser:
                            _context, page = new_page(browser)
                            run_driver(engine, page, sites, args, losses)
                else:
                    from playwright.sync_api import sync_playwright

                    prefs = {"fission.autostart": True, "fission.webContentIsolationStrategy": 1} if engine == "stock-fission" else {}
                    with sync_playwright() as p:
                        browser = p.firefox.launch(headless=True, firefox_user_prefs=prefs)
                        print("stock version %s" % browser.version, flush=True)
                        run_driver(engine, browser.new_page(), sites, args, losses)
                        browser.close()
    finally:
        for burner in burners:
            burner.kill()


if __name__ == "__main__":
    random.seed(0)
    main()
