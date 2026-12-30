"""The ``history`` the first page of a new tab reads, with copies of the engine and with Mozilla's release, one tab of each in turn.

``first_tab.py <copy>...`` (the folder of the copies is ``VARIANTS_DIR``). The page is the one of the case F556: it reads at its first
script and again at ``pageshow``. Lines, numbers and words of the navigation only: ``HISTORY <arm> n=<readings> first_script_2=<k>
pageshow_2=<m> rest={words: times}``, ``rest`` being what a reading says beside the length (type, index, entries, activation,
referrer), and ``HISTORY <arm> error <type>``.
"""
from __future__ import annotations

import collections
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import parts

TABS = 40
WAIT_S = 30

PAGE = """<!doctype html><meta charset=utf-8><title>h</title><script>
const tell = async what => { await (await fetch('/before')).text(); navigator.sendBeacon('/report', JSON.stringify(what)); };
const read = () => {
  const a = navigation.activation;
  return [history.length, performance.getEntriesByType('navigation')[0].type, navigation.currentEntry ? navigation.currentEntry.index : null,
      navigation.entries().length, a ? a.navigationType : null, !!(a && a.from), !!document.referrer];
};
const head = read();
addEventListener('pageshow', () => tell([head, read()]));
</script>"""

WIN = "const win = Services.wm.getMostRecentWindow('navigator:browser');"


def one_reading(go):
    """The report of one tab sent to a server of its own by ``go(address)``."""
    reports, told = [], threading.Event()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def log_message(self, *args):
            pass

        def handle(self):
            try:
                super().handle()
            except OSError:                     # a browser that ends resets its connections
                pass

        def send(self, status, body=b"", kind="text/plain"):
            self.send_response(status)
            if status != 204:
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/before":
                self.send(200)
            elif self.path == "/a":
                self.send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            else:
                self.send(404)

        def do_POST(self):
            reports.append(json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "null"))
            self.send(204)
            told.set()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        go("http://127.0.0.1:%d/a" % server.server_address[1], lambda: told.wait(WAIT_S))
        if not reports:
            raise TimeoutError
        return reports[0]
    finally:
        server.shutdown()
        server.server_close()


def of_ours(own):
    def go(url, wait):
        def steps():                            # in the thread of the client of this arm
            context = own.browser.new_context()
            try:
                page = context.new_page()
                page.goto(url)
                page.wait_for_timeout(200)
                wait()
            finally:
                context.close()

        own.call(steps)

    return go


def of_retail(session):
    from _waits import wait_until

    def chrome(script, *args):
        return session.call("chrome", "WebDriver:ExecuteScript", {"script": WIN + script, "args": list(args)})["value"]

    def go(url, wait):
        chrome("while (win.gBrowser.tabs.length > 1) win.gBrowser.removeTab(win.gBrowser.tabs[1]); win.BrowserCommands.openTab(); return true;")
        assert wait_until(lambda: chrome(
            "return win.gBrowser.tabs.length === 2 && win.gBrowser.selectedTab === win.gBrowser.tabs[1] && !win.gBrowser.selectedTab.hasAttribute('busy')"
            " && ['about:newtab', 'about:blank'].includes(win.gBrowser.selectedBrowser.currentURI.spec);"), WAIT_S, lambda: time.sleep(0.05))
        session.call("chrome", "WebDriver:ExecuteAsyncScript", {
            "script": "const done = arguments[arguments.length - 1]; Services.tm.idleDispatchToMainThread(() => done(true));", "args": []})
        chrome("win.gURLBar.focus(); win.gURLBar.value = arguments[0]; win.gURLBar.handleCommand(); return true;", url)
        wait()

    return go


def say(line):
    print("HISTORY " + line, flush=True)


def main():
    from _retail_reference import RetailSession, retail_executable

    arms = ["ours-" + copy for copy in sys.argv[1:]]
    readers, own, session = {}, [], None
    try:
        for arm in arms:
            try:
                browser = parts.Own()
                browser.open(arm)
                own.append(browser)
                readers[arm] = of_ours(browser)
            except Exception as error:  # noqa: BLE001  the copies run texts that are not published
                say("%s error %s at launch" % (arm, type(error).__name__))
        try:
            session = RetailSession(retail_executable(), 1.0, prefs={"remote.prefs.recommended": False, "browser.newtabpage.enabled": False},
                                    reads_focus=True)
            session.warm = True
            session.__enter__()
            readers["retail"] = of_retail(session)
        except Exception as error:  # noqa: BLE001
            session = None
            say("retail error %s at launch" % type(error).__name__)

        names = list(readers)
        got = {name: [] for name in names}
        for turn in range(TABS):
            for name in names[turn % len(names):] + names[:turn % len(names)]:
                try:
                    got[name].append(one_reading(readers[name]))
                except Exception as error:  # noqa: BLE001
                    say("%s error %s" % (name, type(error).__name__))
        for name, readings in got.items():
            rest = collections.Counter(json.dumps([words[1:] for words in reading], separators=(",", ":")) for reading in readings)
            say("%s n=%d first_script_2=%d pageshow_2=%d rest=%s" % (
                name, len(readings), sum(reading[0][0] == 2 for reading in readings), sum(reading[1][0] == 2 for reading in readings),
                json.dumps(rest, separators=(",", ":"))))
    finally:
        if session is not None:
            try:
                session.__exit__(None, None, None)
            except Exception as error:  # noqa: BLE001
                say("retail error %s at close" % type(error).__name__)
        for browser in own:
            browser.close()
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
