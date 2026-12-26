"""TEMPORARY probe, never merged: the load times of the long page of the translations twin, gesture by gesture.

    python scripts/tt/run.py <candidate binary> <python of the published wrapper> <published binary> <out.json>"""
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler

import psutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tests"))
import webfont_probe
from _retail_reference import RetailSession, retail_executable
from _servers import LocalServer
from _stock_twin import MARIONETTE_ARGS, RETAIL_FOCUS_PREFS
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import PAGE

ROUNDS = int(os.environ.get("ROUNDS", "24"))
WHERE = """const url = arguments[0];
for (const w of Services.wm.getEnumerator("navigator:browser")) for (const b of w.gBrowser.browsers)
  if (b.currentURI && b.currentURI.spec === url) return JSON.stringify([b.browsingContext.currentWindowGlobal.osPid, Services.appinfo.processID]);
return JSON.stringify([null, Services.appinfo.processID]);"""
READ = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {dcl: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd, gap: window.probe.gap,
          long_tasks: window.probe.longTasks.reduce((a, b) => a + b, 0), request: n.responseEnd - n.requestStart, reduce: matchMedia('(prefers-reduced-motion: reduce)').matches}; })()"""


class Site:
    def __init__(self, host, bind="127.0.0.1"):
        self.requests = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                site.requests.append(self.path)
                found = self.path.startswith("/page")
                body = PAGE.encode("utf-8") if found else b""
                self.send_response(200 if found else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self.host, self.server = host, LocalServer((bind, 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, n):
        return "http://%s:%d/page?n=%d" % (self.host, self.server.server_address[1], n)


class Ours:
    def __init__(self, python, binary, port, plain, default=False):
        env = dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1")
        if python != sys.executable:        # the published wrapper takes its own seal and binary
            env.pop("INVISIBLE_SEAL_FILE", None)
            env.pop("INVPW_BINARY_PATH", None)
        self.p = subprocess.Popen([python, "-u", os.path.join(HERE, "worker.py"), binary, str(port), "plain" if plain else "test"] + (["default"] if default else []),
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        assert self.reply() == "ready"
        self.m = webfont_probe._Marionette(port)
        self.m.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        self.m.call("Marionette:SetContext", {"value": "chrome"})

    def reply(self):
        line = self.p.stdout.readline()
        assert line, "the worker ended, exit %r" % self.p.poll()
        return json.loads(line)

    def send(self, **cmd):
        self.p.stdin.write(json.dumps(cmd) + "\n")
        self.p.stdin.flush()
        return self.reply()

    def where(self, url):
        return json.loads(self.m.call("WebDriver:ExecuteScript", {"script": WHERE, "args": [url]})["value"])

    def open(self, name, url):
        self.send(do="open", page=name, url=url)

    def goto(self, name, url):
        self.send(do="goto", page=name, url=url)

    def read(self, name):
        return self.send(do="read", page=name)

    def close(self, name):
        self.send(do="close", page=name)


class Retail:
    def __init__(self, session, kind):
        self.s, self.kind, self.handles = session, kind, {}
        self.first = session.call("content", "WebDriver:GetWindowHandle", {})["value"]

    def switch(self, handle):
        self.s.call("content", "WebDriver:SwitchToWindow", {"handle": handle, "name": handle, "focus": True})

    def where(self, url):
        return json.loads(self.s.call("chrome", "WebDriver:ExecuteScript", {"script": WHERE, "args": [url]})["value"])

    def open(self, name, url):
        self.handles[name] = self.s.call("content", "WebDriver:NewWindow", {"type": self.kind, "focus": True})["handle"]
        self.goto(name, url)

    def goto(self, name, url):
        self.switch(self.handles[name])
        self.s.call("content", "WebDriver:Navigate", {"url": url})

    def read(self, name):
        self.switch(self.handles[name])
        return json.loads(self.s.call("content", "WebDriver:ExecuteScript", {"script": "return JSON.stringify(%s);" % READ, "args": []})["value"])

    def close(self, name):
        self.switch(self.handles.pop(name))
        self.s.call("content", "WebDriver:CloseWindow", {})
        self.switch(self.first)


def cpu(pid):
    t = psutil.Process(pid).cpu_times()
    return (t.user + t.system) * 1000


def measure(arm, driver, site, n, act, name, main):
    url = site.url(n)
    before_req, t0, c0 = len(site.requests), time.time(), cpu(main)
    getattr(driver, act)(name, url)
    wall, c1 = (time.time() - t0) * 1000, cpu(main)
    time.sleep(2.3)
    row = driver.read(name)
    pid = driver.where(url)[0]
    born = psutil.Process(pid).create_time() if pid else None
    row.update(arm=arm, round=n, pid=pid, born=bool(born and born >= t0 - 0.05), age_ms=round((t0 - born) * 1000) if born else None,
               main_cpu=round(c1 - c0), wall=round(wall), favicon=sum(1 for p in site.requests[before_req:] if "favicon" in p))
    print(json.dumps(row), flush=True)
    return row


def main():
    candidate, pub_python, pub_binary, out = sys.argv[1:5]
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    rows = []
    with RetailSession(retail_executable(), 1.0, prefs=RETAIL_FOCUS_PREFS) as session:
        window = Retail(session, "window")
        cand = Ours(sys.executable, candidate, 2841, True)
        pre = Ours(sys.executable, os.environ["PREFF"], 2842, True)
        plain_default = Ours(sys.executable, candidate, 2843, True, default=True)
        pre_default = Ours(sys.executable, os.environ["PREFF"], 2844, True, default=True)
        drivers = {"2 retail new window": window, "3 candidate new page": cand, "3p candidate new page, modules loaded at process birth": pre,
                   "3d candidate new page, default container": plain_default,
                   "3pd candidate new page, default container, modules loaded at process birth": pre_default}
        sites = {arm: Site("127.0.0.1") for arm in drivers}
        held = {}
        mains = {arm: d.where("-")[1] for arm, d in list(drivers.items()) + list(held.items())}
        order = list(drivers) + list(held)
        for n in range(1, ROUNDS + 1):
            for arm in order[n % len(order):] + order[:n % len(order)]:
                if arm in drivers:
                    rows.append(measure(arm, drivers[arm], sites[arm], n, "open", "new", mains[arm]))
                    drivers[arm].close("new")
                else:
                    for k, label in ((0, "second"), (1, "third")):
                        rows.append(measure(arm + " (" + label + " goto)", held[arm], sites[arm], 2 * n + k, "goto", "held", mains[arm]))
                time.sleep(1.0)
        for d in (cand, pre, plain_default, pre_default):
            d.p.stdin.write(json.dumps({"do": "quit"}) + "\n")
            d.p.stdin.flush()
            d.p.wait(timeout=60)
    json.dump(rows, open(out, "w"), indent=1)
    print("TABLE arm | n | dcl ms median [min-max] | load ms | gap ms | long tasks ms | born | main cpu ms | wall ms | favicon")
    for arm in sorted({r["arm"] for r in rows}):
        mine = [r for r in rows if r["arm"] == arm]
        med = lambda k: round(statistics.median(r[k] for r in mine), 1)
        print("TABLE %s | %d | %s [%s-%s] | %s | %s | %s | %d/%d | %s | %s | %d" % (
            arm, len(mine), med("dcl"), min(r["dcl"] for r in mine), max(r["dcl"] for r in mine), med("load"), med("gap"), med("long_tasks"),
            sum(r["born"] for r in mine), len(mine), med("main_cpu"), med("wall"), sum(r["favicon"] for r in mine)))
    seen = {arm: sorted({str(r["reduce"]) for r in rows if r["arm"] == arm}) for arm in sorted({r["arm"] for r in rows})}
    same = len({tuple(v) for v in seen.values()}) == 1
    print("MOTION prefers-reduced-motion reduce %s %s" % (seen, "same" if same else "DIFFERENT"), flush=True)
    if not same:
        sys.exit(1)


if __name__ == "__main__":
    main()
