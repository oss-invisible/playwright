"""F348: does a popup whose script opens a prompt while the client is still setting it up ever reach the client?"""
import http.server
import sys
import threading
import time

from invisible_core.juggler.injected import InjectedScript
from invisible_playwright import InvisiblePlaywright

DELAY = [0.0]
LOG = []
LAST = []
_install = InjectedScript.install


def install(self):
    if DELAY[0] and LOG:           # only a popup: the opener is built before the log starts
        time.sleep(DELAY[0])
    started = time.monotonic()
    LOG.append("install sent")
    try:
        _install(self)
        LOG.append("install answered after %.3fs" % (time.monotonic() - started))
    except Exception as failure:
        LOG.append("install failed after %.3fs: %s" % (time.monotonic() - started, type(failure).__name__))
        raise


InjectedScript.install = install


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
    for name, delay, rounds in (("as the test", 0.0, 60), ("install 1.5s late", 1.5, 5)):
        DELAY[0] = delay
        failed = 0
        with InvisiblePlaywright(seed=1, headless=True) as browser:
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
