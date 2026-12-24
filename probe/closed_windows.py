"""Diagnostic only: which windows of closed pages stay alive, and what ends them."""
import os, pathlib, socket, sys, tempfile, time

os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
import test_a_closed_page_leaves_no_window_alive_e2e as t
from _lab_pki import LabCa
from _stock_twin import MARIONETTE_ARGS, Chrome
from invisible_playwright import InvisiblePlaywright

socks = []
handle = t._H2.handle


def tracked(self):
    socks.append(self.request)
    handle(self)


t._H2.handle = tracked
LIVE = """return globalThis.refs.map((r, i) => [i, r.get()]).filter(x => x[1]).map(([i, w]) => [i, w.closed, String(w.location && w.location.href).slice(0, 40)]);"""

with tempfile.TemporaryDirectory() as tmp:
    ca = LabCa(pathlib.Path(tmp), "closed pages CA")
    prefs = {"marionette.port": 0, "remote.prefs.recommended": False, "network.trr.mode": 5,
             "network.dns.localDomains": ",".join(name for names in t.NAMES for name in names)}
    with t._site(ca) as site, InvisiblePlaywright(seed=42, binary_path=sys.argv[1], headless=True, humanize=False,
                                                  extra_args=MARIONETTE_ARGS, extra_prefs=prefs) as browser:
        context = browser.new_context()
        keeper = context.new_page()
        chrome = Chrome(keeper)
        t._chrome(chrome, t.TRUST, ca.ca_b64)
        for number in range(t.PAGES):
            page = context.new_page()
            page.goto(site.url(number, 0, "/page/%d" % number), wait_until="load")
            t._chrome(chrome, t.TAKE)
            page.close()
        t._chrome(chrome, t.CLOSED, asynchronous=True)

        def collect(label):
            for _ in range(3):
                t._chrome(chrome, t.COLLECT, asynchronous=True)
            print(label, "count", t._chrome(chrome, t.COUNT), "live", t._chrome(chrome, LIVE), flush=True)

        collect("at once")
        for seconds in (5, 20, 60):
            time.sleep(seconds)
            collect("after %ds more" % seconds)
        print("server sockets", len(socks), flush=True)
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        time.sleep(3)
        collect("connections cut by the server")
        keeper.context.new_page().close()
        time.sleep(2)
        collect("after another page")
        chrome.close()
