"""Probe (not part of the suite): with no viewport emulation, is the content area of our window the viewport the core declares, at every Windows scale?"""
import http.server, os, pathlib, sys, threading

PAGE = (b"<!doctype html><title>size</title><script>window.done=new Promise(function(ok){addEventListener('load',function(){"
        b"requestAnimationFrame(function(){requestAnimationFrame(function(){ok([innerWidth,innerHeight,outerWidth,outerHeight,devicePixelRatio])})})})})</script>")


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % server.server_port

from invisible_playwright import InvisiblePlaywright
from invisible_playwright._session import profile_for_launch
from invisible_core.prefs import context_geometry

SYSTEM = sys.platform
print("engine", os.environ["FF"], flush=True)
total, different = 0, 0
for scale in (1.0, 1.25, 1.5, 1.75):
    for seed, headless in [(s, True) for s in (1, 2, 3, 5, 8, 13)] + [(42, False), (77, False)]:
        cell = "SIZE %s scale=%s seed=%d %s" % (SYSTEM, scale, seed, "headless" if headless else "headed")
        try:
            pin = {"screen.dpr": scale}
            declared = context_geometry(profile_for_launch(seed, pin, None))["viewport"]
            want = [declared["width"], declared["height"]]
            with InvisiblePlaywright(seed=seed, pin=pin, binary_path=os.environ["FF"], headless=headless, humanize=False, timezone="America/New_York", locale="en-US") as browser:
                got = {}
                for name, args in (("no_viewport", {"no_viewport": True}), ("default", {})):
                    page = browser.new_page(**args)
                    page.goto(URL)
                    got[name] = page.evaluate("window.done")
                    page.close()
            same = got["no_viewport"][:2] == want and got["default"][:2] == want
            total += 1
            different += not same
            print(cell, "declared=%s no_viewport=%s default=%s %s" % (want, got["no_viewport"], got["default"], "same" if same else "DIFFERENT"), flush=True)
        except Exception as error:      # noqa: BLE001
            total += 1
            different += 1
            print(cell, "error", str(error).splitlines()[0][:200], flush=True)
print("TOTAL %s cells=%d different-or-error=%d" % (SYSTEM, total, different), flush=True)
