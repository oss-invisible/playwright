"""F255 study: whose are the first execution contexts of a frame of another site.

Usage: python probe.py ours|ours-isolate-nothing <instrumented firefox> <seal> <trace dir>
       python probe.py stock
Local server only. A page on 127.0.0.1 attaches an iframe of localhost (another site) and evaluates in it.
"""
import asyncio
import http.server
import json
import os
import sys
import threading

TURNS = 5
ATTACH = """url => new Promise(done => {
  const frame = document.createElement('iframe'); frame.src = url; frame.onload = () => done(); document.body.appendChild(frame);
})"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<!doctype html><body>x</body>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_port, "http://localhost:%d/child" % server.server_port


async def turn(browser, top, child, label):
    context = await browser.new_context()
    page = await context.new_page()
    await page.goto(top)
    await page.evaluate(ATTACH, child)
    frame = page.frames[1]
    try:
        print(label, "evaluate", await frame.evaluate("() => location.href"), flush=True)
    except Exception as e:
        print(label, "FAILED", str(e).splitlines()[0], flush=True)
    await context.close()


async def drive(browser):
    top, child = serve()
    for i in range(TURNS):
        await turn(browser, top, child, "turn %d" % i)
    await asyncio.gather(turn(browser, top, child, "pair a"), turn(browser, top, child, "pair b"))


async def ours(binary, seal, prefs):
    from invisible_playwright.async_api import InvisiblePlaywright
    os.environ.update(INVISIBLE_SEAL_FILE=seal, INVISIBLE_CORE_AUTOFIX="off", INVISIBLE_CORE_PIN="allow")
    async with InvisiblePlaywright(seed=1, headless=False, humanize=False, binary_path=binary, extra_prefs=prefs) as b:
        await drive(b)


async def stock():
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=False)
        await drive(browser)
        await browser.close()


if __name__ == "__main__":
    if sys.argv[1] == "stock":
        asyncio.run(stock())
    else:
        _, arm, binary, seal, trace = sys.argv
        os.makedirs(trace, exist_ok=True)
        os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = trace
        prefs = {"fission.webContentIsolationStrategy": 0} if arm == "ours-isolate-nothing" else {}
        asyncio.run(ours(binary, seal, prefs))
        for name in sorted(os.listdir(trace)):
            with open(os.path.join(trace, name), encoding="utf-8") as f:
                for line in f:
                    event = json.loads(line)
                    if event.get("where") == "f255":
                        print("TRACE", event.get("pid"), event.get("what"), json.dumps(event.get("detail")), flush=True)
