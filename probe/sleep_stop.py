"""Probe branch only. A sync script that sleeps and then stops: how many events reach the handler, on stock Playwright and here."""
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = (b"<!doctype html><body><h1 id=n>0</h1><script>let n=0;(function f(){document.getElementById('n').textContent=++n;"
        b"document.body.style.background=n%2?'red':'blue';requestAnimationFrame(f)})()</script>")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def cases(browser, url):
    page = browser.new_page()
    page.goto(url)
    frames = []

    def on_frame(frame):
        frames.append(frame)

    page.screencast.start(on_frame=on_frame)
    time.sleep(3)
    before_stop = len(frames)
    page.screencast.stop()
    stop = len(frames)

    lines = []

    def on_console(message):
        lines.append(message)

    page.on("console", on_console)
    page.evaluate("setTimeout(()=>{for(let i=0;i<50;i++)console.log(i)},300)")
    time.sleep(2)
    before_call = len(lines)
    page.evaluate("1")
    page.close()
    return f"screencast handler_before_stop {before_stop} after_stop {stop} | console before_call {before_call} after_call {len(lines)}"


def main(side):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    if side == "stock":
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.firefox.launch(headless=True)
            for n in range(5):
                print("RESULT", side, n, cases(browser, url), flush=True)
            browser.close()
        return
    from invisible_playwright import InvisiblePlaywright
    if side == "before":
        from invisible_playwright._juggler import transport

        def old_emit(self, message):
            if not self._stopped.is_set():
                self._loop.call_soon_threadsafe(self.on_message, message)

        transport.InProcessTransport.emit_message = old_emit
    with InvisiblePlaywright(seed=42, headless=True) as browser:
        for n in range(5):
            print("RESULT", side, n, cases(browser, url), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
