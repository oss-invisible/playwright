"""What a page reads of the history of its tab, opened the way the product opens it and the way a person does: retail
Firefox driven through its interface (a new tab and a typed address, with the two settings of the new tab page) and
started by a link of another program, against the engine of the last candidate as data-edited. A measurement, never merged.

    python probe/e3/hist.py <group: ours | retail> <machine>

A reading is [history.length, history.state, number of entries, index of the current one, canGoBack, canGoForward,
activation type, activation from, performance.navigation.type, type of the navigation entry, redirectCount, referrer].
A load says it at its first script, at pageshow and 1 s later, then which moments of the navigation entry are not 0.
"""
from __future__ import annotations

import collections
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from newtab import (BLANK_PREFS, RETAIL_PREFS, chrome, click, ours, retail_session, same_tab, typed,  # noqa: E402
                    until, visit)
from retail_link import OpenedFromALink, retail_executable  # noqa: E402

PAGE = b"""<!doctype html><meta charset=utf-8><title>h</title><script>
const q = new URLSearchParams(location.search), tag = q.get('t'), plan = (q.get('p') || '').split(',').filter(Boolean);
const u = x => x ? x.split('?')[0].replace(location.origin, 'S') : x;
const read = () => {
  const a = navigation.activation, n = performance.getEntriesByType('navigation')[0], c = navigation.currentEntry;
  return [history.length, history.state, navigation.entries().length, c ? c.index : null, navigation.canGoBack,
      navigation.canGoForward, a ? a.navigationType : null, a ? (a.from ? u(a.from.url) : a.from) : null,
      performance.navigation.type, n ? n.type : null, n ? n.redirectCount : null, u(document.referrer)];
};
const head = read();
const moments = () => {
  const n = performance.getEntriesByType('navigation')[0];
  return ['unloadEventStart', 'unloadEventEnd', 'redirectStart', 'redirectEnd', 'workerStart', 'secureConnectionStart',
      'fetchStart', 'domainLookupStart', 'connectStart', 'requestStart', 'responseStart'].map(k => n[k] ? 1 : 0).join('');
};
const say = body => navigator.sendBeacon('/report', JSON.stringify(Object.assign({t: tag}, body)));
addEventListener('pagehide', () => say({s: 'hide ' + location.pathname}));
addEventListener('pageshow', e => {
  const shown = read();
  setTimeout(() => {
    const k = +(sessionStorage.getItem(tag) || 0);
    sessionStorage.setItem(tag, k + 1);
    say({s: 'load ' + location.pathname, persisted: e.persisted, head: e.persisted ? null : head, shown, late: read(),
        moments: moments()});
    const step = plan[k];
    if (!step) return;
    if (step.startsWith('assign:')) location.assign('/' + step.slice(7) + location.search);
    else if (step === 'back') {
      history.back();
      setTimeout(() => say({s: 'stayed ' + location.pathname, late: read()}), 2000);
    }
  }, 1000);
});
</script>"""

REPORTS = collections.defaultdict(list)
CHANGED = threading.Condition()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def answer(self, status, body=b"", headers=()):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.partition("?")[0] in ("/a", "/b"):
            self.answer(200, PAGE, [("Content-Type", "text/html")])
        else:
            self.answer(404)

    def do_POST(self):
        report = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with CHANGED:
            REPORTS[report.pop("t")].append(report)
            CHANGED.notify_all()
        self.answer(204)


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % server.server_address[1]


def wait_for(tag, said, seconds=30):
    """The first report of ``tag`` whose step is ``said``, taken out of the list."""
    def found():
        return next((r for r in REPORTS[tag] if r["s"] == said), None)

    with CHANGED:
        if not CHANGED.wait_for(found, seconds):
            raise TimeoutError(said)
        report = found()
        REPORTS[tag].remove(report)
        return report


class Tally:
    def __init__(self, group, machine):
        self.group, self.machine = group, machine
        self.rows = collections.defaultdict(collections.Counter)
        self.tags = 0

    def tag(self):
        self.tags += 1
        return "%s%d-%05d" % (self.group, self.machine, self.tags)

    def add(self, arm, case, step, value):
        self.rows[arm, case, step][json.dumps(value)] += 1

    def load(self, arm, case, step, tag, path):
        report = wait_for(tag, "load /" + path)
        self.add(arm, case, step, [report["persisted"], report["head"], report["shown"], report["late"]])
        self.add(arm, case, step + " moments", report["moments"])

    def rep(self, arm, case, run):
        errors = self.rows.get((arm, case, "error"))
        if errors and sum(errors.values()) >= 3:
            return
        try:
            run()
        except BaseException as error:  # noqa: BLE001
            if isinstance(error, KeyboardInterrupt):
                raise
            words = [str(error)[:120]] if arm.startswith("retail") or isinstance(error, TimeoutError) else []
            self.add(arm, case, "error", [type(error).__name__] + words)

    def emit(self):
        for (arm, case, step), counts in self.rows.items():
            print("TRIAL " + json.dumps({"group": self.group, "system": os.name, "machine": self.machine, "arm": arm,
                                         "case": case, "step": step,
                                         "seen": [[json.loads(k), n] for k, n in counts.most_common()]}), flush=True)
        self.rows.clear()


def url_of(site, tag, path="a", plan=""):
    return "%s/%s?t=%s&p=%s" % (site, path, tag, plan)


def went(tag, seconds=4):
    """What a way back came to: the page left, or it did not."""
    try:
        wait_for(tag, "hide /a", seconds)
        return "left"
    except TimeoutError:
        return "stayed"


# ------------------------------------------------------------------------------------------------ the engine

def page_driven(tally, arm, case, open_url, site):
    """The two scenes the page plays by itself, whoever opened it: a way back on the first page; a second page and back."""
    tag = tally.tag()
    if case == "page back":
        open_url(url_of(site, tag, plan="back"))
        tally.load(arm, case, "1 a", tag, "a")
        first = next_of(tag, ("hide /a", "stayed /a"))
        tally.add(arm, case, "2 back", "left" if first["s"] == "hide /a" else ["stayed", first["late"]])
    else:
        open_url(url_of(site, tag, plan="assign:b,back"))
        tally.load(arm, case, "1 a", tag, "a")
        tally.load(arm, case, "2 b", tag, "b")
        tally.load(arm, case, "3 a again", tag, "a")


def next_of(tag, steps, seconds=30):
    def found():
        return next((r for r in REPORTS[tag] if r["s"] in steps), None)

    with CHANGED:
        if not CHANGED.wait_for(found, seconds):
            raise TimeoutError("/".join(steps))
        report = found()
        REPORTS[tag].remove(report)
        return report


def answered(call):
    try:
        answer = call()
    except Exception as error:  # noqa: BLE001
        return type(error).__name__
    return None if answer is None else answer.status


def engine(tally, arm, site, reps):
    def every():
        with ours(arm) as browser:
            for case in ("page back", "page second", "driver back", "driver second"):
                for _ in range(reps):
                    def run(page, case=case):
                        page.set_default_timeout(30000)
                        if case.startswith("page "):
                            page_driven(tally, arm, case, page.goto, site)
                            return
                        tag = tally.tag()
                        page.goto(url_of(site, tag))
                        tally.load(arm, case, "1 a", tag, "a")
                        if case == "driver back":
                            tally.add(arm, case, "2 back", [answered(lambda: page.go_back(timeout=5000)), went(tag)])
                        else:
                            page.goto(url_of(site, tag, "b"))
                            tally.load(arm, case, "2 b", tag, "b")
                            tally.add(arm, case, "back answers", answered(page.go_back))
                            tally.load(arm, case, "3 a again", tag, "a")

                    tally.rep(arm, case, lambda: visit(browser, run))
                tally.emit()

    tally.rep(arm, "launch", every)
    tally.emit()


# ------------------------------------------------------------------------------------------------ retail

BACK_OFF = "const b = win.document.querySelector('#back-button'); return b.disabled || b.hasAttribute('disabled');"


def retail_new_tab(tally, arm, prefs, site, reps):
    def every():
        with retail_session(prefs) as session:
            for case in ("page back", "page second", "driver back", "driver second"):
                for _ in range(reps):
                    def run(case=case):
                        def open_url(url):
                            typed(session, url)

                        if case.startswith("page "):
                            page_driven(tally, arm, case, open_url, site)
                            return
                        tag = tally.tag()
                        open_url(url_of(site, tag))
                        tally.load(arm, case, "1 a", tag, "a")
                        if case == "driver back":
                            if chrome(session, BACK_OFF):
                                tally.add(arm, case, "2 back", ["button off", went(tag)])
                            else:
                                click(session, "#back-button")
                                tally.add(arm, case, "2 back", ["button", went(tag)])
                        else:
                            same_tab(session, url_of(site, tag, "b"))
                            tally.load(arm, case, "2 b", tag, "b")
                            click(session, "#back-button")
                            tally.load(arm, case, "3 a again", tag, "a")

                    tally.rep(arm, case, run)
                tally.emit()

    tally.rep(arm, "session", every)
    tally.emit()


def retail_link(tally, site, reps):
    def every():
        with OpenedFromALink(retail_executable(), RETAIL_PREFS) as browser:
            for case in ("page back", "page second"):
                for _ in range(reps):
                    tally.rep("retail link", case,
                              lambda case=case: page_driven(tally, "retail link", case, browser.open, site))
                tally.emit()

    tally.rep("retail link", "session", every)
    tally.emit()


def main():
    group, machine = sys.argv[1], int(sys.argv[2])
    reps = 2 if os.environ.get("E3_SMOKE") == "1" else 20
    site = serve()
    tally = Tally(group, machine)
    if group == "ours":
        for arm in ("ours", "fix"):
            engine(tally, arm, site, reps)
    else:
        retail_new_tab(tally, "retail newtab", RETAIL_PREFS, site, reps)
        retail_new_tab(tally, "retail blank newtab", BLANK_PREFS, site, reps)
        retail_link(tally, site, reps)


if __name__ == "__main__":
    main()
