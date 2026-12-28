"""What a client is told of a frame of another site that leaves, or navigates, inside its own load.

A measurement, not a test, never merged. One arm per process:

    python probe/e1/frames.py stock|base|ours

``stock`` is Playwright with its own Firefox, ``base`` the package with the engine under test, ``ours`` the same with the
head of the driver (the copies of probe/e2/variants.py). The top page is on 127.0.0.1, the frame on 127.0.0.2, appended by the page on a click. Every event the client receives is noted in order; only tags of this file leave the process.
"""
from __future__ import annotations

import collections
import os
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

ROUNDS = 50
TIMED = 5  # rounds of the control: a frame whose document is busy for BUSY_MS before its load
BUSY_MS = 600
CASES = ("stays", "self", "parent", "navigates")

# The page does everything itself, from a click: the client evaluates nothing in it.
TOP = b"""<!doctype html><title>top</title><body><button id="go">go</button><script>
const asked = new URLSearchParams(location.search);
const done = () => document.body.classList.add('done');
addEventListener('message', event => {
  if (event.data === 'gone') document.querySelector('iframe').remove();
  done();
});
document.getElementById('go').onclick = () => {
  const frame = document.createElement('iframe');
  if (asked.get('case') === 'parent') frame.onload = () => { frame.remove(); done(); };
  frame.src = asked.get('frame');
  document.body.appendChild(frame);
};
</script>"""


def document(script):
    return ("<!doctype html><title>frame</title><body>frame<script>%s</script>" % script).encode("ascii")


HERE_IT_IS = "onload = () => parent.postMessage('here', '*');"
CHILDREN = {
    "stays": document(HERE_IT_IS),
    "self": document("onload = () => parent.postMessage('gone', '*');"),
    "parent": document(""),
    "navigates": document("onload = () => { location.href = '/second'; };"),
    "busy": document("const t = performance.now(); while (performance.now() - t < %d) {} %s" % (BUSY_MS, HERE_IT_IS)),
}


class Pages(BaseHTTPRequestHandler):
    def do_GET(self):
        parts = urlsplit(self.path)
        if parts.path == "/top":
            body = TOP
        elif parts.path == "/child":
            body = CHILDREN[parse_qs(parts.query)["case"][0]]
        elif parts.path == "/second":
            body = document(HERE_IT_IS)
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(host):
    server = ThreadingHTTPServer((host, 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://%s:%d" % (host, server.server_port)


def tag(url):
    if url in ("", "about:blank"):
        return "blank"
    path = urlsplit(url).path.strip("/")
    return path if path in ("top", "child", "second") else "other"


class Watched:
    """A page and what its client is told."""

    def __init__(self, browser):
        self.page = page = browser.new_page()
        self.told, self.at, self.frames = [], {}, []
        page.on("frameattached", self.attached)
        page.on("framenavigated", lambda frame: self.note(
            "navigated:" + ("main:" if frame == page.main_frame else "") + tag(frame.url)))
        page.on("framedetached", lambda frame: self.note("detached:" + tag(frame.url)))
        page.on("request", lambda request: self.navigation("request", request))
        page.on("response", lambda response: self.navigation("response", response.request, "=%d" % response.status))
        page.on("requestfinished", lambda request: self.navigation("finished", request))
        page.on("requestfailed", lambda request: self.navigation("failed", request))

    def note(self, what):
        self.told.append(what)
        self.at.setdefault(what, time.perf_counter())

    def attached(self, frame):
        self.frames.append(frame)
        self.note("attached:" + tag(frame.url))

    def navigation(self, what, request, more=""):
        if request.is_navigation_request():
            self.note("%s:%s%s" % (what, tag(request.url), more))

    def round(self, top, other, case):
        page = self.page
        asked = urlencode({"case": case, "frame": "%s/child?case=%s" % (other, case)})
        page.goto("%s/top?%s" % (top, asked), timeout=30000)
        self.told.clear()
        self.at.clear()
        self.frames.clear()
        page.click("#go")
        try:
            page.wait_for_selector("body.done", state="attached", timeout=15000)
        except Exception as error:  # noqa: BLE001
            self.note("never-done:" + type(error).__name__)
        page.wait_for_timeout(400)
        end = "frame=none"
        if self.frames:
            frame = self.frames[0]
            try:
                frame.wait_for_load_state("load", timeout=2000)
                load = "ok"
            except Exception as error:  # noqa: BLE001
                load = type(error).__name__
            end = "url=%s gone=%d load=%s" % (tag(frame.url), frame.is_detached(), load)
        return tuple(self.told) + (end,)


def measure(arm, browser, top, other):
    print("VER %s %s" % (arm, browser.version), flush=True)
    for case in CASES:
        seen = collections.Counter()
        watched = Watched(browser)
        for _ in range(ROUNDS):
            try:
                seen[watched.round(top, other, case)] += 1
            except Exception as error:  # noqa: BLE001  the name of the class only
                seen[("broken:" + type(error).__name__,)] += 1
                watched = Watched(browser)
        watched.page.close()
        for sequence, count in seen.most_common(10):
            print("SEQ %s %s %d %s" % (arm, case, count, ", ".join(sequence)))
        print("MORE %s %s %d" % (arm, case, max(0, len(seen) - 10)))
        holding = collections.Counter()
        for sequence, count in seen.items():
            for what, times in collections.Counter(sequence).items():
                holding["%s x%d" % (what, times)] += count
        for what in sorted(holding):
            print("HAS %s %s %d/%d %s" % (arm, case, holding[what], ROUNDS, what))
        sys.stdout.flush()
    # control: with the document busy before its load, a client told of the navigation only afterwards was told late
    watched, waits = Watched(browser), []
    for _ in range(TIMED):
        watched.round(top, other, "busy")
        if "navigated:child" in watched.at and "response:child=200" in watched.at:
            waits.append(1000 * (watched.at["navigated:child"] - watched.at["response:child=200"]))
    print("DELAY %s busy %d/%d median=%d min=%d max=%d" % (
        arm, len(waits), TIMED, statistics.median(waits or [-1]), min(waits or [-1]), max(waits or [-1])))
    print("DONE %s" % arm, flush=True)


def main():
    arm = sys.argv[1]
    top, other = serve("127.0.0.1"), serve("127.0.0.2")
    if arm == "stock":
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.firefox.launch(headless=True)
            measure(arm, browser, top, other)
            browser.close()
        return
    sys.path.insert(0, str(Path(os.environ.get("WRAPPER_DIR") or "wrapper").resolve() / "tests"))
    from _window_origin import launch_case

    copies = Path(os.environ["VARIANTS_DIR"])
    os.environ["INVISIBLE_SEAL_FILE"] = str(copies / (arm + ".seal.json"))  # read by the launch
    binary = copies / arm / ("firefox.exe" if sys.platform == "win32" else "firefox")
    with launch_case(str(binary), "1920x1080-dpr1.0") as browser:
        measure(arm, browser, top, other)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001  nothing but the name of the class leaves the machine
        print("FAIL %s %s" % (sys.argv[1], type(error).__name__))
        sys.exit(1)
