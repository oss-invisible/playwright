"""A SOCKS5 proxy double never answers the CONNECT of one port while the page aborts fetches to it: does the load of stock Firefox still end?"""
import ipaddress
import json
import pathlib
import socket
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

from playwright.sync_api import sync_playwright  # noqa: E402

import _dualstack_proxies as dsp  # noqa: E402
from fakeweb import profile_p2, sites  # noqa: E402

GUARD_MS = 30000
held = socket.socket()          # the site the page asks and never reaches: listening, so only the proxy decides
held.bind(("127.0.0.1", 0))
held.listen(64)
HELD = held.getsockname()[1]


class Holding(dsp.Proxy):
    def decide_connect(self, host, port, family, order):
        return dsp.hold_until_closed() if port == HELD else dsp.SERVE_NOW


def resolve(name):
    return [(socket.AF_INET, "127.0.0.1")]


FORMS = {
    "abort_at_once": "for (let i = 0; i < %(n)d; i++) { const c = new AbortController(); get(U + i, {signal: c.signal}); c.abort(); }",
    "abort_1_to_5ms": "for (let i = 0; i < %(n)d; i++) { const c = new AbortController(); get(U + i, {signal: c.signal}); setTimeout(() => c.abort(), 1 + (i %% 5)); }",
    "abort_after_500ms": "for (let i = 0; i < %(n)d; i++) { const c = new AbortController(); get(U + i, {signal: c.signal}); setTimeout(() => c.abort(), 500); }",
}
for name, js in FORMS.items():
    sites.PATTERNS[name] = (name, "const U = 'http://127.0.0.1:%d/r?id=cab';\n" % HELD + js % {"n": 12})

records = []
origin_a, origin_o, stop = sites.start((0, 0), "127.0.0.1", "127.0.0.1")
proxy = Holding(dsp.ProxyConfig(name="holding", kind="socks5", host="127.0.0.1"), resolve, log=records.append)
proxy.start()
hung = 0
try:
    with sync_playwright() as p:
        browser = p.firefox.launch(headless=True, proxy={"server": "socks5://127.0.0.1:%d" % proxy.port},
                                   firefox_user_prefs={"network.proxy.allow_hijacking_localhost": True})
        for routed in (True, False):
            context = browser.new_context()
            if routed:
                profile_p2.install_route(context)
            page = context.new_page()
            for name in FORMS:
                for rep in range(5):
                    mark = len(records)
                    rec = profile_p2.navigate(page, "%s/p/%s" % (origin_a, name), state=stop.state, hang_guard_ms=GUARD_MS)
                    seen = [r for r in records[mark:] if r.get("port") == HELD]
                    hung += rec["hung"] is not None
                    print("routed=%s %s round %d idle=%s connects_to_held=%d" % (routed, name, rep, rec["idle"], len(seen)), flush=True)
                    if rec["hung"]:
                        print(rec["hung"], flush=True)
            context.close()
        browser.close()
finally:
    proxy.stop()
    stop()
print("records of the double: %d, to the held port: %d" % (len(records), len([r for r in records if r.get("port") == HELD])))
print("hung loads: %d" % hung)
