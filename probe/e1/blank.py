"""A measurement, never merged: what a client of stock Firefox is told about a new tab that no document ever reaches.

Each case opens a tab from a page of one site and prints, in order, what the client hears about it: the page event, every
framenavigated, the download, the address at the event and two seconds later, and what the tab says of itself."""

from __future__ import annotations

import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

HOME = """<!doctype html><meta charset=utf-8><body>
<a id=a204 target=_blank href="{other}/204">a</a> <a id=adl target=_blank href="{other}/download">b</a>
<a id=amail target=_blank href="mailto:">c</a>
<button id=o204 onclick="window.open('{other}/204','_blank','noopener')">d</button>
<button id=odl onclick="window.open('{other}/download','_blank','noopener')">e</button>
<button id=same204 onclick="window.open('/204','_blank','noopener')">f</button>
<button id=data onclick="window.open('data:text/html,x','_blank','noopener')">g</button>
<button id=held204 onclick="window.open('{other}/204','_blank')">h</button>
<button id=write onclick="var w=window.open('');w.document.write('<title>written</title>x');w.document.close()">i</button>
<button id=bare onclick="window.open()">j</button>
<button id=ok onclick="window.open('{other}/ok','_blank','noopener')">k</button>
<button id=drop onclick="window.open('{other}/drop','_blank','noopener')">l</button>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/204":
            self.send_response(204)
            self.end_headers()
            return
        if path == "/drop":
            self.close_connection = True
            return
        port = self.server.server_address[1]
        if path == "/download":
            body, kind = b"x", "application/octet-stream"
        elif path == "/home":
            body, kind = HOME.format(other="http://localhost:%d" % port).encode(), "text/html"
        else:
            body, kind = b"<!doctype html><title>ok</title>ok", "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if path == "/download":
            self.send_header("Content-Disposition", "attachment; filename=x.bin")
        self.end_headers()
        self.wfile.write(body)


def run(browser, base, case):
    context = browser.new_context(accept_downloads=True)
    heard = []
    popups = []

    def rel(url):
        return url.replace(base, "A").replace(base.replace("127.0.0.1", "localhost"), "B")

    def on_page(page):
        popups.append(page)
        heard.append("page(%r)" % rel(page.url))
        page.on("framenavigated", lambda frame: heard.append("nav(%r)" % rel(frame.url)))
        page.on("download", lambda download: heard.append("download"))
        page.on("load", lambda _: heard.append("load"))
        page.on("domcontentloaded", lambda _: heard.append("dcl"))
        page.on("close", lambda _: heard.append("close"))

    try:
        home = context.new_page()
        home.goto(base + "/home")
        context.on("page", on_page)
        if case == "newpage":
            context.new_page()
        else:
            home.click("#" + case)
        home.wait_for_timeout(4000)
        said = []
        for page in popups:
            url = rel(page.url)
            try:
                href = rel(page.evaluate("location.href"))
            except Exception as error:  # the measurement is what it says, a failure included
                href = "error " + type(error).__name__
            said.append("url=%r href=%r" % (url, href))
        print("E1 blank case=%s pages=%d heard=[%s] %s" % (case, len(popups), ", ".join(heard), " | ".join(said)), flush=True)
    finally:
        context.close()


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    cases = ["a204", "adl", "amail", "o204", "odl", "same204", "data", "held204", "write", "bare", "ok", "drop", "newpage"]
    with sync_playwright() as p:
        for fission in (True, False):
            prefs = {"dom.disable_open_during_load": False, "fission.autostart": fission}
            if fission:
                prefs["fission.webContentIsolationStrategy"] = 1
            browser = p.firefox.launch(firefox_user_prefs=prefs)
            print("E1 browser %s fission=%d platform=%s" % (browser.version, fission, sys.platform), flush=True)
            for case in cases:
                try:
                    run(browser, base, case)
                except Exception as error:
                    print("E1 blank case=%s error %s %s" % (case, type(error).__name__, str(error).split("\n")[0][:200]), flush=True)
            browser.close()
    server.shutdown()


if __name__ == "__main__":
    main()
