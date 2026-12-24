"""F348: does a popup whose script opens a prompt while the client is still setting it up ever reach the client?"""
import http.server
import os
import sys
import threading

from invisible_core.juggler.connection import Connection
from invisible_playwright import InvisiblePlaywright

HOLD = [False]
LOG = []
LAST = []
POPUPS, PROMPTED, CHANGED = set(), set(), threading.Condition()
_dispatch, _send = Connection.dispatch_event, Connection.send_placed


def dispatch_event(self, method, params, session):
    with CHANGED:
        if method == "Browser.attachedToTarget" and params["targetInfo"].get("openerId"):
            POPUPS.add(params["sessionId"])
        if method == "Page.dialogOpened":
            PROMPTED.add(session)
            LOG.append("dialogOpened")
        CHANGED.notify_all()
    return _dispatch(self, method, params, session)


def send_placed(self, method, params=None, session=None, timeout=30.0):
    with CHANGED:
        if HOLD[0] and session in POPUPS and session not in PROMPTED:
            LOG.append("held %s" % method)
            CHANGED.wait_for(lambda: session in PROMPTED, 30)
    return _send(self, method, params, session, timeout)


Connection.dispatch_event, Connection.send_placed = dispatch_event, send_placed


class Pages(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = (b"<script>window.result = prompt('hey?')</script>" if self.path.startswith("/popup.html")
                else b"<a href='popup.html' target=_blank>Click me</a>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def one(browser, url):
    context = browser.new_context()
    try:
        page = context.new_page()
        page.goto(url)
        LOG[:] = ["start"]

        def answer(dialog):
            LOG.append("dialog at the client")
            dialog.accept("yes")

        context.on("dialog", answer)
        with page.expect_popup(timeout=15000) as info:
            page.click("a")
        info.value.wait_for_function("window.result === 'yes'", timeout=10000)
        return True
    except Exception as failure:
        LOG.append("%s: %s" % (type(failure).__name__, str(failure).splitlines()[0][:120]))
        return False
    finally:
        LAST[:] = LOG
        context.close()
        LOG.clear()


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://localhost:%d/empty.html" % server.server_address[1]
    for name, hold, rounds in (("as the test", False, 60), ("first command held until the prompt", True, 10)):
        HOLD[0] = hold
        failed = 0
        with InvisiblePlaywright(seed=1, headless=True, binary_path=os.environ.get("F348_BINARY") or None) as browser:
            for index in range(rounds):
                if not one(browser, url):
                    failed += 1
                    print("F348 %s round %d: %s" % (name, index, LAST), flush=True)
                    if failed == 3:
                        rounds = index + 1
                        break
                elif index == 0:
                    print("F348 %s round 0 passed: %s" % (name, LAST), flush=True)
        print("F348 RESULT %s: %d failed of %d" % (name, failed, rounds), flush=True)


if __name__ == "__main__":
    sys.exit(main())
