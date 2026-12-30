"""What a page reads of the history of its tab on the first page of a new tab, and after a reload: retail Firefox driven through
its own interface, against the engine as data-edited and the stock Playwright Firefox. A measurement, never merged.

    python probe/e3/newtab.py <group: first | reload | more | ui | popup> <machine>

A reading is [history.length, navigation type, index of the current entry, number of entries, activation type, activation
from, activation entry, referrer]. A load says it twice (first script, 1 s after pageshow). Only rows of values, of request
headers and their counts are printed.
"""
from __future__ import annotations

import collections
import contextlib
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _retail_reference import RetailSession, retail_executable, retail_version  # noqa: E402
from retail_link import OpenedFromALink  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8><title>h</title><script src="/sub.js?t=TAG"></script><script>
const q = new URLSearchParams(location.search), tag = q.get('t'), plan = (q.get('p') || '').split(',').filter(Boolean);
const u = x => x ? x.split('?')[0].replace(location.origin, 'S') : (x === '' ? '' : null);
const read = () => {
  const a = navigation.activation, n = performance.getEntriesByType('navigation')[0];
  return [history.length, n ? n.type : null, navigation.currentEntry ? navigation.currentEntry.index : null,
      navigation.entries().length, a ? a.navigationType : null, a && a.from ? u(a.from.url) : null,
      a && a.entry ? u(a.entry.url) : null, u(document.referrer)];
};
const sub = () => performance.getEntriesByType('resource').filter(e => e.name.includes('/sub.js'))
    .map(e => [e.transferSize, e.responseStatus, e.deliveryType]);
const note = x => sessionStorage.setItem(tag + 'log', (sessionStorage.getItem(tag + 'log') || '') + x.join(',') + ' ');
const act = () => [navigator.userActivation.isActive, navigator.userActivation.hasBeenActive];
addEventListener('keydown', e => note(['keydown', e.key, ...act()]));
addEventListener('pointerdown', () => note(['pointerdown', ...act()]));
addEventListener('pagehide', () => note(['pagehide', ...act()]));
navigation.addEventListener('navigate', e => note(['navigate', e.navigationType, e.userInitiated]));
if (q.get('n')) addEventListener('unload', () => {});
const head = read();
// A window the page asks for by itself: true when it is blocked.
const blocked = () => { const w = window.open('about:blank'); if (w) w.close(); return !w; };
const early = q.get('w') ? blocked() : null;
addEventListener('pageshow', e => {
  setTimeout(async () => {
    const k = +(sessionStorage.getItem(tag) || 0);
    sessionStorage.setItem(tag, k + 1);
    await fetch('/report', {method: 'POST', body: JSON.stringify({t: tag, s: location.pathname.slice(1),
        persisted: e.persisted, head: e.persisted ? null : head, later: read(), sub: sub(),
        log: sessionStorage.getItem(tag + 'log'), act: act(), pop: q.get('w') ? [early, blocked()] : null})});
    const step = plan[k];
    if (!step) return;
    if (step.startsWith('assign:')) location.assign('/' + step.slice(7) + location.search);
    else if (step === 'back') history.back();
  }, 1000);
});
</script>"""

REPORTS = collections.defaultdict(list)
REQUESTS = collections.defaultdict(list)
CHANGED = threading.Condition()
ETAG = '"e3"'
MODIFIED = "Tue, 01 Dec 2026 00:00:00 GMT"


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
        path, _, query = self.path.partition("?")
        found = re.search(r"(?:^|&)t=([A-Za-z0-9-]+)", query)
        if path in ("/a", "/b", "/sub.js") and found:
            tag = found.group(1)
            origin = "http://" + self.headers["Host"]
            sent = [[k, re.sub(r"\?[^\s,;\"]*", "", v.replace(origin, "S"))]
                    for k, v in self.headers.items() if k.lower() not in ("host", "cookie")]
            with CHANGED:
                REQUESTS[tag].append([path[1:], sent])
            validators = [("ETag", ETAG), ("Last-Modified", MODIFIED)]
            if path != "/sub.js" and re.search(r"(?:^|&)n=1", query):
                validators = [("Cache-Control", "no-store")]
            if path == "/sub.js":
                self.answer(200, b"/* sub */", [("Content-Type", "text/javascript"),
                                                ("Cache-Control", "max-age=3600")] + validators)
            else:
                self.answer(200, PAGE.replace("TAG", tag).encode(), [("Content-Type", "text/html")] + validators)
        else:
            self.answer(404)

    def do_POST(self):
        report = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with CHANGED:
            REPORTS[report.pop("t")].append(report)
            CHANGED.notify_all()
        self.answer(204)


def serve(host):
    server = ThreadingHTTPServer((host, 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://%s:%d" % (host, server.server_address[1])


def wait_reports(tag, count, seconds=30):
    with CHANGED:
        if not CHANGED.wait_for(lambda: len(REPORTS[tag]) >= count, seconds):
            raise TimeoutError("%d reports of %d" % (len(REPORTS[tag]), count))
        return list(REPORTS[tag])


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

    def loads(self, arm, case, tag, count):
        """The reports and the requests of one repetition, one row each."""
        reports = wait_reports(tag, count)
        for number, report in enumerate(reports, 1):
            self.add(arm, case, "load %d %s" % (number, report["s"]),
                     [report["persisted"], report["head"], report["later"], report["sub"]])
            if report.get("pop") is not None:
                self.add(arm, case, "popup %d %s" % (number, report["s"]), report["pop"])
            if self.group == "ui":
                self.add(arm, case, "page %d %s" % (number, report["s"]), [report["log"], report["act"]])
        seen = collections.Counter()
        for path, headers in REQUESTS[tag]:
            seen[path] += 1
            self.add(arm, case, "request %s %d" % (path, seen[path]), headers)
        self.add(arm, case, "requests", [path for path, _ in REQUESTS[tag]])

    def rep(self, arm, case, run):
        """One repetition; a failure is a row with the class of the error (and, for retail only, its words)."""
        if self.rows.get((arm, case, "error")) and sum(self.rows[arm, case, "error"].values()) >= 3:
            return
        try:
            run()
        except BaseException as error:  # noqa: BLE001
            if isinstance(error, KeyboardInterrupt):
                raise
            words = [str(error)[:160]] if arm == "retail" else []
            self.add(arm, case, "error", [type(error).__name__] + words)

    def emit(self):
        for (arm, case, step), counts in self.rows.items():
            print("TRIAL " + json.dumps({"group": self.group, "system": os.name, "machine": self.machine, "arm": arm,
                                         "case": case, "step": step,
                                         "seen": [[json.loads(k), n] for k, n in counts.most_common()]}), flush=True)
        self.rows.clear()


def url_of(site, tag, path="a", plan=""):
    return "%s/%s?t=%s&p=%s&x=" % (site, path, tag, plan)


# ------------------------------------------------------------------------------------------------ retail, its interface

CTRL, ENTER, F5 = "\ue009", "\ue006", "\ue035"
WIN = "const win = Services.wm.getMostRecentWindow('navigator:browser');"


def chrome(session, script, *args):
    return session.call("chrome", "WebDriver:ExecuteScript", {"script": WIN + script, "args": list(args)})["value"]


def until(session, script, seconds=20):
    end = time.time() + seconds
    while True:
        value = chrome(session, script)
        if value:
            return value
        if time.time() > end:
            raise TimeoutError("chrome condition: " + script[:100])
        time.sleep(0.05)


def keys(session, sequence):
    session.call("chrome", "WebDriver:PerformActions", {"actions": [
        {"type": "key", "id": "keyboard", "actions": [{"type": kind, "value": value} for kind, value in sequence]}]})


def press(*chord):
    return [("keyDown", key) for key in chord] + [("keyUp", key) for key in reversed(chord)]


def only_one_tab(session):
    chrome(session, "while (win.gBrowser.tabs.length > 1) win.gBrowser.removeTab(win.gBrowser.tabs[1]); return true;")


NEW_TAB_READY = ("return win.gBrowser.tabs.length === 2 && win.gBrowser.selectedTab === win.gBrowser.tabs[1]"
                 " && ['about:newtab', 'about:blank'].includes(win.gBrowser.selectedBrowser.currentURI.spec)"
                 " && !win.gBrowser.selectedTab.hasAttribute('busy');")


def new_tab(session, by_keys):
    only_one_tab(session)
    if by_keys:
        keys(session, press(CTRL, "t"))
    else:
        chrome(session, "win.BrowserCommands.openTab(); return true;")
    until(session, NEW_TAB_READY)
    time.sleep(0.3)   # a person is never faster than the page of the new tab
    return chrome(session, "return win.gURLBar.focused;")


def typed(session, url):
    focused = new_tab(session, True)
    sequence = []
    for character in url:
        sequence += press(character)
    keys(session, sequence + press(ENTER))
    return ["keys", focused]


def command(session, url):
    focused = new_tab(session, False)
    chrome(session, "win.gURLBar.value = arguments[0]; win.gURLBar.handleCommand(); return true;", url)
    return ["handleCommand", focused]


def paste_and_go(session, url):
    focused = new_tab(session, True)
    how = chrome(session,
                 "Cc['@mozilla.org/widget/clipboardhelper;1'].getService(Ci.nsIClipboardHelper).copyString(arguments[0]);"
                 " const item = win.document.querySelector('[anonid=paste-and-go]'); if (!item) return 'no menu item';"
                 " item.removeAttribute('disabled'); item.doCommand(); return 'menu item';", url)
    if how != "menu item":
        keys(session, press(CTRL, "v") + press(ENTER))
        how = "ctrl+v"
    return [how, focused]


def bookmark(session, url):
    chrome(session, "return win.PlacesUtils.bookmarks.eraseEverything().then(() => true);")
    new_tab(session, True)
    chrome(session, "return win.PlacesUtils.bookmarks.insert({parentGuid: win.PlacesUtils.bookmarks.toolbarGuid,"
                    " url: arguments[0], title: 'b'}).then(() => true);", url)
    until(session, "const b = win.document.querySelector('#PlacesToolbarItems > toolbarbutton[label=b]');"
                   " return !!b && b.getBoundingClientRect().width > 0;")
    chrome(session,
           "const r = win.document.querySelector('#PlacesToolbarItems > toolbarbutton[label=b]').getBoundingClientRect();"
           " for (const type of ['mousedown', 'mouseup'])"
           " win.synthesizeMouseEvent(type, r.left + r.width / 2, r.top + r.height / 2, {button: 0, clickCount: 1,"
           " modifiers: 0, inputSource: 1}, {isDOMEventSynthesized: true, isAsyncEnabled: true}); return true;")
    return ["toolbar button"]


RETAIL_PREFS = {"remote.prefs.recommended": False, "dom.disable_open_during_load": False,
                "browser.toolbars.bookmarks.visibility": "always"}
MODES = (("new tab, typed", typed), ("new tab, urlbar command", command), ("new tab, paste and go", paste_and_go),
         ("new tab, bookmark", bookmark))


@contextlib.contextmanager
def retail_session(prefs=RETAIL_PREFS):
    session = RetailSession(retail_executable(), 1.0, prefs=prefs)
    session.warm = True
    with session:
        yield session


def first_retail(tally, site, reps):
    def every():
        with retail_session() as session:
            for case, mode in MODES:
                for _ in range(reps):
                    tag = tally.tag()

                    def run(tag=tag, mode=mode, case=case):
                        tally.add("retail", case, "how", mode(session, url_of(site, tag)))
                        tally.loads("retail", case, tag, 1)

                    tally.rep("retail", case, run)
                tally.emit()

    tally.rep("retail", "session", every)
    tally.emit()

    def linked():
        with OpenedFromALink(retail_executable(), RETAIL_PREFS) as browser:
            for _ in range(reps):
                tag = tally.tag()

                def run(tag=tag):
                    browser.open(url_of(site, tag))
                    tally.loads("retail", "external link", tag, 1)

                tally.rep("retail", "external link", run)

    tally.rep("retail", "session of the link", linked)
    tally.emit()


# What the settings page writes for "New tabs: Blank Page".
BLANK_PREFS = dict(RETAIL_PREFS, **{"browser.newtabpage.enabled": False})


def blank_retail(tally, site, reps):
    def every():
        with retail_session(BLANK_PREFS) as session:
            for case, mode in (("blank new tab, typed", typed), ("blank new tab, urlbar command", command)):
                for _ in range(reps):
                    tag = tally.tag()

                    def run(tag=tag, mode=mode, case=case):
                        tally.add("retail", case, "how", mode(session, url_of(site, tag)))
                        tally.add("retail", case, "new tab page", chrome(session, "return win.BROWSER_NEW_TAB_URL || null;"))
                        tally.loads("retail", case, tag, 1)

                    tally.rep("retail", case, run)
                tally.emit()

    tally.rep("retail", "session", every)
    tally.emit()


def reload_retail(tally, site, reps):
    kinds = (("F5", press(F5)), ("Ctrl+F5", press(CTRL, F5)))
    scenes = (("first page", "", 1), ("after back", "assign:b,back", 3))

    def every():
        with retail_session() as session:
            for scene, plan, before in scenes:
                for kind, sequence in kinds:
                    case = "%s, %s" % (scene, kind)
                    for _ in range(reps):
                        tag = tally.tag()

                        def run(tag=tag, case=case, plan=plan, before=before, sequence=sequence):
                            command(session, url_of(site, tag, plan=plan))
                            wait_reports(tag, before)
                            time.sleep(0.3)
                            keys(session, sequence)
                            tally.loads("retail", case, tag, before + 1)

                        tally.rep("retail", case, run)
                    tally.emit()

    tally.rep("retail", "session", every)
    tally.emit()


ALT, LEFT, RIGHT = "\ue00a", "\ue012", "\ue014"


def click(session, selector):
    until(session, "const b = win.document.querySelector('%s'); return !!b && !b.disabled"
                   " && b.getBoundingClientRect().width > 0;" % selector)
    chrome(session,
           "const r = win.document.querySelector(arguments[0]).getBoundingClientRect();"
           " for (const type of ['mousedown', 'mouseup'])"
           " win.synthesizeMouseEvent(type, r.left + r.width / 2, r.top + r.height / 2, {button: 0, clickCount: 1,"
           " modifiers: 0, inputSource: 1}, {isDOMEventSynthesized: true, isAsyncEnabled: true}); return true;", selector)


def focused_bar(session):
    chrome(session, "win.gURLBar.focus(); return true;")
    until(session, "return win.gURLBar.focused;")


def same_tab(session, url):
    chrome(session, "win.gURLBar.focus(); win.gURLBar.value = arguments[0]; win.gURLBar.handleCommand(); return true;", url)


RELOADS = (("F5", lambda s: keys(s, press(F5))),
           ("Ctrl+R", lambda s: keys(s, press(CTRL, "r"))),
           ("F5 with the address bar focused", lambda s: (focused_bar(s), keys(s, press(F5)))),
           ("reload button", lambda s: click(s, "#reload-button")))
TRAVELS = (("toolbar buttons", lambda s: click(s, "#back-button"), lambda s: click(s, "#forward-button")),
           ("Alt and arrows", lambda s: keys(s, press(ALT, LEFT)), lambda s: keys(s, press(ALT, RIGHT))))


def ui_retail(tally, site, reps):
    def every():
        with retail_session() as session:
            for kind, way in RELOADS:
                case = "reload, %s" % kind
                for _ in range(reps):
                    tag = tally.tag()

                    def run(tag=tag, case=case, way=way):
                        command(session, url_of(site, tag))
                        wait_reports(tag, 1)
                        time.sleep(0.3)
                        way(session)
                        tally.loads("retail", case, tag, 2)

                    tally.rep("retail", case, run)
                tally.emit()
            for cached, (kind, back, forward) in [(c, t) for c in ("", "cached, ") for t in TRAVELS]:
                case = "back and forward, %s%s" % (cached, kind)
                extra = "" if cached else "&n=1"
                for _ in range(reps):
                    tag = tally.tag()

                    def run(tag=tag, case=case, back=back, forward=forward, extra=extra):
                        command(session, url_of(site, tag) + extra)
                        wait_reports(tag, 1)
                        time.sleep(0.3)
                        same_tab(session, url_of(site, tag, "b") + extra)
                        wait_reports(tag, 2)
                        time.sleep(0.3)
                        back(session)
                        wait_reports(tag, 3)
                        time.sleep(0.3)
                        forward(session)
                        tally.loads("retail", case, tag, 4)

                    tally.rep("retail", case, run)
                tally.emit()

    tally.rep("retail", "session", every)
    tally.emit()


def ui_client(tally, arm, site, reps):
    def every():
        with client(arm) as browser:
            for _ in range(reps):
                tag = tally.tag()

                def run(page, tag=tag):
                    page.goto(url_of(site, tag))
                    wait_reports(tag, 1)
                    page.wait_for_timeout(300)
                    page.reload()
                    tally.loads(arm, "reload, page.reload", tag, 2)

                tally.rep(arm, "reload, page.reload", lambda: visit(browser, run))
            tally.emit()
            for case, extra in (("back and forward, client", "&n=1"), ("back and forward, cached, client", "")):
              for _ in range(reps):
                tag = tally.tag()

                def travel(page, tag=tag, case=case, extra=extra):
                    page.goto(url_of(site, tag) + extra)
                    wait_reports(tag, 1)
                    page.wait_for_timeout(300)
                    page.goto(url_of(site, tag, "b") + extra)
                    wait_reports(tag, 2)
                    page.wait_for_timeout(300)
                    answer = page.go_back()
                    tally.add(arm, case, "back answers", None if answer is None else answer.status)
                    wait_reports(tag, 3)
                    page.wait_for_timeout(300)
                    answer = page.go_forward()
                    tally.add(arm, case, "forward answers", None if answer is None else answer.status)
                    tally.loads(arm, case, tag, 4)

                tally.rep(arm, case, lambda: visit(browser, travel))
            tally.emit()

    tally.rep(arm, "launch", every)
    tally.emit()


def popup_retail(tally, site, reps):
    """The popup blocker on, as the user has it: what a page gets when it asks for a window right after the user's act."""
    def every():
        with retail_session(dict(RETAIL_PREFS, **{"dom.disable_open_during_load": True})) as session:
            for kind, way in RELOADS:
                case = "reload, %s" % kind
                for _ in range(reps):
                    tag = tally.tag()

                    def run(tag=tag, case=case, way=way):
                        command(session, url_of(site, tag) + "&w=1")
                        wait_reports(tag, 1)
                        time.sleep(0.3)
                        way(session)
                        tally.loads("retail", case, tag, 2)

                    tally.rep("retail", case, run)
                tally.emit()
            for kind, back, forward in TRAVELS:
                case = "back and forward, %s" % kind
                for _ in range(reps):
                    tag = tally.tag()

                    def run(tag=tag, case=case, back=back, forward=forward):
                        command(session, url_of(site, tag) + "&n=1&w=1")
                        wait_reports(tag, 1)
                        time.sleep(0.3)
                        same_tab(session, url_of(site, tag, "b") + "&n=1&w=1")
                        wait_reports(tag, 2)
                        time.sleep(0.3)
                        back(session)
                        wait_reports(tag, 3)
                        time.sleep(0.3)
                        forward(session)
                        tally.loads("retail", case, tag, 4)

                    tally.rep("retail", case, run)
                tally.emit()

    tally.rep("retail", "session", every)
    tally.emit()


def popup_client(tally, arm, site, reps):
    def every():
        with client(arm) as browser:
            for _ in range(reps):
                tag = tally.tag()

                def run(page, tag=tag):
                    page.goto(url_of(site, tag) + "&w=1")
                    wait_reports(tag, 1)
                    page.wait_for_timeout(300)
                    page.reload()
                    tally.loads(arm, "reload, page.reload", tag, 2)
                    # The control: asked for from a click, the window is given, so a blocked one is seen as blocked.
                    page.evaluate("() => { const b = document.createElement('button'); b.id = 'o'; b.textContent = 'o';"
                                  " b.onclick = () => { const w = window.open('about:blank'); window.given = !!w; };"
                                  " document.body.appendChild(b); }")
                    page.click("#o")
                    tally.add(arm, "a window from a click", "given", page.evaluate("window.given"))

                tally.rep(arm, "reload, page.reload", lambda: visit(browser, run))
            tally.emit()
            for _ in range(reps):
                tag = tally.tag()

                def travel(page, tag=tag):
                    page.goto(url_of(site, tag) + "&n=1&w=1")
                    wait_reports(tag, 1)
                    page.wait_for_timeout(300)
                    page.goto(url_of(site, tag, "b") + "&n=1&w=1")
                    wait_reports(tag, 2)
                    page.wait_for_timeout(300)
                    page.go_back()
                    wait_reports(tag, 3)
                    page.wait_for_timeout(300)
                    page.go_forward()
                    tally.loads(arm, "back and forward, client", tag, 4)

                tally.rep(arm, "back and forward, client", lambda: visit(browser, travel))
            tally.emit()

    tally.rep(arm, "launch", every)
    tally.emit()


# ------------------------------------------------------------------------------------------------ the two clients

@contextlib.contextmanager
def ours(arm, profile=None):
    from invisible_playwright import InvisiblePlaywright

    copy = Path(os.environ["E3_COPIES"], arm)
    os.environ["INVISIBLE_SEAL_FILE"] = str(copy) + ".seal.json"
    name = "firefox.exe" if os.name == "nt" else "firefox"
    kwargs = {"profile_dir": profile} if profile else {}
    with InvisiblePlaywright(seed=7, headless=True, binary_path=str(copy / name), **kwargs) as browser:
        yield browser


@contextlib.contextmanager
def stock(profile=None):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = (playwright.firefox.launch_persistent_context(profile, headless=True) if profile
                   else playwright.firefox.launch(headless=True))
        try:
            yield browser
        finally:
            browser.close()


def client(arm, profile=None):
    return stock(profile) if arm == "stock" else ours(arm, profile)


def visit(browser, run):
    context = browser.new_context()
    context.set_default_timeout(30000)
    try:
        run(context.new_page())
    finally:
        context.close()


def first_client(tally, arm, site, reps):
    def fresh():
        with client(arm) as browser:
            for _ in range(reps):
                tag = tally.tag()

                def run(page, tag=tag):
                    page.goto(url_of(site, tag))
                    tally.loads(arm, "goto, new context", tag, 1)

                tally.rep(arm, "goto, new context", lambda: visit(browser, run))

    tally.rep(arm, "launch", fresh)
    tally.emit()
    for _ in range(reps):
        def persistent():
            with tempfile.TemporaryDirectory(prefix="e3-profile-", ignore_cleanup_errors=True) as profile, \
                    client(arm, profile) as context:
                context.set_default_timeout(30000)
                for case, page in (("goto, persistent first page",
                                    context.pages[0] if context.pages else context.new_page()),
                                   ("goto, persistent new_page", context.new_page())):
                    tag = tally.tag()
                    page.goto(url_of(site, tag))
                    tally.loads(arm, case, tag, 1)

        tally.rep(arm, "persistent", persistent)
    tally.emit()


def reload_client(tally, arm, site, reps):
    def every():
        with client(arm) as browser:
            for scene, plan, before in (("first page", "", 1), ("after back", "assign:b,back", 3)):
                case = "%s, page.reload" % scene
                for _ in range(reps):
                    tag = tally.tag()

                    def run(page, tag=tag, case=case, plan=plan, before=before):
                        page.goto(url_of(site, tag, plan=plan))
                        wait_reports(tag, before)
                        page.wait_for_timeout(300)
                        answer = page.reload()
                        tally.add(arm, case, "reload answers", None if answer is None else answer.status)
                        tally.loads(arm, case, tag, before + 1)

                    tally.rep(arm, case, lambda: visit(browser, run))
                tally.emit()

    tally.rep(arm, "launch", every)
    tally.emit()


def main():
    group, machine = sys.argv[1], int(sys.argv[2])
    reps = 2 if os.environ.get("E3_SMOKE") == "1" else 20
    site = serve("127.0.0.1")
    tally = Tally(group, machine)
    tally.add("retail", "version", "application.ini", retail_version(retail_executable()))
    tally.emit()
    if group == "first":
        first_retail(tally, site, reps)
        for arm in ("fix", "stock"):
            first_client(tally, arm, site, reps)
    elif group == "more":
        blank_retail(tally, site, reps)
    elif group == "popup":
        popup_retail(tally, site, max(2, reps // 2))
        for arm in ("fix", "act"):
            popup_client(tally, arm, site, max(2, reps // 2))
    elif group == "ui":
        ui_retail(tally, site, reps)
        for arm in ("fix", "act", "stock"):
            ui_client(tally, arm, site, reps)
    else:
        reload_retail(tally, site, reps)
        for arm in ("fix", "stock"):
            reload_client(tally, arm, site, reps)


if __name__ == "__main__":
    main()
