"""Probe (branch only): one browser in a process of its own. It takes commands as JSON lines on stdin and answers on stdout with lines that start with ``ARM ``.

    python probe/observer/one.py <chrome> <ours|m-ours|off-shown|m2|m2-shown|retail|retail162|persist> <firefox> <bodies site>

The browser is driven with Marionette in scope (the work of the cache and of the pages of 100 scripts, as the test of the response bodies asks it). ``ours`` and ``off-shown`` are driven by
the client; ``m-ours`` is our executable driven as retail is, with no Juggler pipe, with the profile and the environment the product launches with; ``m2`` and ``m2-shown`` are the product
with its Juggler pipe, the pages opened and driven as retail is. ``-shown`` is the product with a window on a display of the kind retail is on. ``retail`` is the stock Firefox of the job,
``retail162`` the official 162.0.2, ``persist`` the product on a persistent profile (its context is the default container).

The command ``two`` loads the page of 100 scripts twice in a page of its own (first load: a new tab or window; second: the same one again). On the arms driven by Marionette the page is
opened from chrome, the same way whatever the container: a tab of the window there is (``tab``) or a window as the client's ``new_page`` opens it (``win``), in the default container or in
one of its own (on the arms with the Juggler pipe that one is the container of the client's context, the only one Juggler knows).
"""
import contextlib
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))


class Address:
    """What the test helpers ask of a site, when the server is in another process."""

    def __init__(self, base):
        self.base = base

    def url(self, path):
        return self.base + path

    def asked(self):
        return Counter()


def answer(record):
    print("ARM " + json.dumps(record), flush=True)


def declared(binary, case, launch_case):
    """The profile and the environment the product launches with, taken where the client would start the process."""
    from invisible_core.juggler import connection

    kept = Path(tempfile.mkdtemp(prefix="invpw-declared-")) / "profile"
    got = {}

    def take(executable, argv, env):
        shutil.copytree(argv[argv.index("-profile") + 1], kept, ignore=shutil.ignore_patterns(".owner.lock"))        # held locked by this process on Windows
        got.update(env=dict(env))
        raise RuntimeError("probe: the launch is taken here")

    original = connection._spawn_windows, connection._spawn_posix
    connection._spawn_windows = connection._spawn_posix = take
    try:
        with launch_case(binary, case):
            pass
    except Exception:           # noqa: BLE001
        if "env" not in got:
            raise
    finally:
        connection._spawn_windows, connection._spawn_posix = original
    text = (kept / "user.js").read_text(encoding="utf-8")
    prefs = {json.loads(name): json.loads(value) for name, value in re.findall(r'^user_pref\(("(?:[^"\\]|\\.)*"),\s*(.*)\);\s*$', text, re.M)}
    if len(prefs) != text.count("\nuser_pref(") + text.startswith("user_pref("):
        raise SystemExit("FAIL declared prefs: %d read of %d" % (len(prefs), text.count("user_pref(")))
    env = {k: v for k, v in got["env"].items() if k not in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "INVPW_DESKTOP")}
    return prefs, env, kept


class Session:
    """The commands of the retail driver over the Marionette connection of the product."""

    def __init__(self, chrome):
        self.marionette, self.context = chrome._m, "chrome"

    def call(self, context, command, params):
        if self.context != context:
            self.marionette.call("Marionette:SetContext", {"value": context})
            self.context = context
        return self.marionette.call(command, params)


# The container of the tab that loads: the content arms patch only userContextId 0, so an arm that patched nothing has to be seen.
CONTAINER_JS = ('return JSON.stringify({uc: Services.wm.getMostRecentWindow("navigator:browser")'
                '.gBrowser.selectedBrowser.browsingContext.originAttributes.userContextId});')


# F406: a page of 100 scripts that reads another number of entries. Every field of each entry whose name is read more than once.
DOUBLED_JS = """(() => {
  const res = performance.getEntriesByType('resource').filter(e => e.name.includes(%(marker)s));
  return res.filter(e => res.filter(o => o.name === e.name).length > 1).map(e => Object.assign(e.toJSON(), {name: new URL(e.name).pathname}));
})()"""


# A tab of the window there is, or a window with the same arguments the client's new_page gives it (TargetRegistry._newPageInternal).
OPEN_JS = """
const [uc, shape] = arguments;
const principal = Services.scriptSecurityManager.getSystemPrincipal();
if (shape === "tab") {
  const win = Services.wm.getMostRecentWindow("navigator:browser");
  win.gBrowser.selectedTab = win.gBrowser.addTab("about:blank", {userContextId: uc, triggeringPrincipal: principal});
} else {
  const {AppConstants} = ChromeUtils.importESModule("resource://gre/modules/AppConstants.sys.mjs");
  const args = Cc["@mozilla.org/array;1"].createInstance(Ci.nsIMutableArray);
  const url = Cc["@mozilla.org/supports-string;1"].createInstance(Ci.nsISupportsString);
  url.data = "about:blank";
  args.appendElement(url);
  for (let i = 0; i < 4; i++) args.appendElement(null);
  const id = Cc["@mozilla.org/supports-PRUint32;1"].createInstance(Ci.nsISupportsPRUint32);
  id.data = uc;
  args.appendElement(id);
  args.appendElement(null);
  args.appendElement(null);
  args.appendElement(principal);
  Services.ww.openWindow(null, AppConstants.BROWSER_CHROME_URL, "_blank", "chrome,dialog=no,all", args);
}
return "{}";
"""
# What the chrome window's inner size has over the content area a page reads: the toolbars.
TOOLBARS_JS = 'const win = Services.wm.getMostRecentWindow("navigator:browser"); const box = win.gBrowser.selectedBrowser.getBoundingClientRect(); return JSON.stringify({over: [win.innerWidth - box.width, win.innerHeight - box.height]});'
STARTED_JS = 'return JSON.stringify({ready: [...Services.wm.getEnumerator("navigator:browser")].every(w => w.gBrowserInit && w.gBrowserInit.delayedStartupFinished)});'
NEW_CONTAINER_JS = """
const {ContextualIdentityService} = ChromeUtils.importESModule("moz-src:///toolkit/components/contextualidentity/ContextualIdentityService.sys.mjs");
return JSON.stringify({uc: ContextualIdentityService.create("probe", "fingerprint", "blue").userContextId});
"""
NO_AGENTS_JS = 'const [uc] = arguments; Services.prefs.setIntPref("probe.agents.off", uc); return "{}";'
# The tab that shows the page: its container, its process, and how many windows and tabs there are.
WHERE_JS = """
const [url] = arguments;
for (const win of Services.wm.getEnumerator("navigator:browser")) {
  for (const tab of win.gBrowser.tabs) {
    const b = tab.linkedBrowser;
    if (b.currentURI.spec === url)
      return JSON.stringify({uc: b.browsingContext.originAttributes.userContextId, pid: b.browsingContext.currentWindowGlobal.osPid, type: b.remoteType,
                             windows: [...Services.wm.getEnumerator("navigator:browser")].length, tabs: win.gBrowser.tabs.length});
  }
}
return JSON.stringify({uc: null});
"""


#: Chrome scope: answers when the pool of preallocated content processes is full again (a new window takes one, and Firefox launches the next dom.ipc.processPrelaunch.delayMs
#: later), or after 15 s with what there was.
POOL_JS = """return new Promise(resolve => {
  const started = Date.now();
  const want = Services.prefs.getIntPref("dom.ipc.processPrelaunch.fission.number");
  const look = () => {
    const ready = ChromeUtils.getAllDOMProcesses().filter(p => p.remoteType === "prealloc" && p.canSend).length;
    if (ready >= want || Date.now() - started > 15000) {
      resolve(JSON.stringify({ready, want, ms: Date.now() - started}));
    } else {
      setTimeout(look, 20);
    }
  };
  look();
});"""


@contextlib.contextmanager
def opened_page(bodies, driver, shape, uc, size=None):
    """``size``: the content area (``innerWidth`` x ``innerHeight``) the window is given before the page loads in it."""
    session = driver.session

    def handles():
        return bodies._handles(session.call("content", "WebDriver:GetWindowHandles", {}))

    before = set(handles())
    driver.chrome.script(OPEN_JS, (uc, shape))
    deadline = time.monotonic() + 60
    while True:
        new = [handle for handle in handles() if handle not in before]
        if new and driver.chrome.script(STARTED_JS)["ready"]:
            break
        if time.monotonic() > deadline:
            raise AssertionError("no %s in container %d within 60 s" % (shape, uc))
        time.sleep(0.02)
    session.call("content", "WebDriver:SwitchToWindow", {"handle": new[0], "name": new[0], "focus": True})
    try:
        if size:
            over = driver.chrome.script(TOOLBARS_JS)["over"]
            session.set_inner_size((size[0] + over[0], size[1] + over[1]))
        yield driver
    finally:
        left = bodies._handles(session.call("content", "WebDriver:CloseWindow", {}))
        session.call("content", "WebDriver:SwitchToWindow", {"handle": left[0], "name": left[0], "focus": True})


# What a page reads of the machine it is on: the arms of a phase have to read one value.
READ_JS = """({motion: matchMedia('(prefers-reduced-motion: reduce)').matches, inner: [innerWidth, innerHeight], dpr: devicePixelRatio})"""
# Phase tap, not timed: of the channels of the small scripts and of the cached resource, how many there are and how many carry the C++ tap as their notification callbacks. The
# callbacks of a channel of a page are Mozilla's ParentChannelListener (a stream listener and an intercept controller, and a multipart and retargetable listener as well); the
# tap's object is the first two only; the JavaScript observer's (the first two as well) has a ``httpChannel``.
COUNT_JS = """
for (const kind of ["script", "cached"])
  for (const what of ["total", "tapped"]) Services.prefs.setIntPref("probe.count." + kind + "." + what, 0);
const add = name => Services.prefs.setIntPref(name, Services.prefs.getIntPref(name) + 1);
const observer = {
  observe(subject) {
    const channel = subject.QueryInterface(Ci.nsIHttpChannel);
    const path = channel.URI.filePath;
    const kind = path.startsWith("/script-small/") ? "script" : path === "/cached.bin" ? "cached" : null;
    if (!kind) return;
    add("probe.count." + kind + ".total");
    const callbacks = channel.notificationCallbacks;
    const has = iface => { try { callbacks.QueryInterface(iface); return true; } catch (e) { return false; } };
    const others = [Ci.nsIChannelEventSink, Ci.nsIMultiPartChannelListener, Ci.nsIThreadRetargetableStreamListener, Ci.nsIAuthPrompt2];  // Mozilla's listener, Juggler's NetworkRequest
    if (callbacks && has(Ci.nsIStreamListener) && has(Ci.nsINetworkInterceptController) && !others.some(has) && !("httpChannel" in callbacks))
      add("probe.count." + kind + ".tapped");
  },
};
for (const topic of ["http-on-examine-response", "http-on-examine-cached-response", "http-on-examine-merged-response"]) Services.obs.addObserver(observer, topic);
return "{}";
"""
COUNTS_JS = """
const read = name => Services.prefs.getIntPref("probe.count." + name);
return JSON.stringify({script: {total: read("script.total"), tapped: read("script.tapped")}, cached: {total: read("cached.total"), tapped: read("cached.tapped")}});
"""


# The files of bodies of every page of this browser (the profile's juggler-bodies folder).
FILES_JS = """
const folder = Services.dirsvc.get("ProfLD", Ci.nsIFile);
folder.append("juggler-bodies");
let files = 0;
const walk = entry => {
  for (const item of entry.directoryEntries) {
    const file = item.QueryInterface(Ci.nsIFile);
    if (file.isDirectory()) walk(file); else files++;
  }
};
if (folder.exists()) walk(folder);
return JSON.stringify(files);
"""


def body_files():
    """The names in the folder the tap copies bodies to (arm tap3c)."""
    folder = Path(tempfile.gettempdir()) / "juggler-nettap"
    return set(os.listdir(folder)) if folder.is_dir() else set()


def heard_kind(url):
    return "script" if "/script-small/" in url else "cached" if url.endswith("/cached.bin") else "other"


# The client's side of the arms of phase tap that change it (env PROBE_CLIENT): ``drop`` reads the pipe and throws the network events away unparsed; ``parse`` reads each one with
# ``json.loads`` as the core does and throws it away; ``mute`` delivers them to the listeners of the core and not to the server of the package; ``pin`` keeps the whole of this
# process on the last logical processor and the browser on the others.
DROPPED = [0]
PIN = None


def drop_network():
    """The reader still cuts the stream at the NULs and looks at the first bytes (the replies to the commands come on the same pipe): no JSON parse and no dispatch of a network event."""
    from invisible_core.juggler import connection

    original = connection.Connection._deliver

    def deliver(self, raw):
        if raw.startswith(b'{"method":"Network.'):
            DROPPED[0] += 1
            return None
        return original(self, raw)

    connection.Connection._deliver = deliver


def parse_network():
    """As ``drop_network``, after the message has been parsed as the core parses it: what ``json.loads`` costs on top of the read."""
    from invisible_core.juggler import connection

    original = connection.Connection._deliver

    def deliver(self, raw):
        if raw.startswith(b'{"method":"Network.'):
            json.loads(raw.decode("utf-8"))
            DROPPED[0] += 1
            return None
        return original(self, raw)

    connection.Connection._deliver = deliver


def shout_server():
    """The server as it was before it asked who listens: every request is told to the client."""
    from invisible_playwright._juggler import server

    server.PageDispatcher._heard = lambda self, event: True


def mute_server():
    """The core parses every network event and hands it to its own listeners (the lifecycle of the page); the server of the package is given none, so it builds no request and no response
    and tells the client of none. Set before a page exists: the server registers its listener when it builds the page."""
    from invisible_playwright._juggler import server

    original = server.PageDispatcher._route_juggler_event

    def route(self, method, params, session):
        if method.startswith("Network."):
            if session == self.session:         # every page of the connection is offered every event: counted once
                DROPPED[0] += 1
            return None
        return original(self, method, params, session)

    server.PageDispatcher._route_juggler_event = route


class Pin:
    """Linux keeps a mask per thread and a new thread or process takes its creator's; Windows keeps one per process and a child process takes its parent's. So: this process on the
    browser's processors before the launch (what it launches takes them), then every thread of this process on the client's."""

    def __init__(self):
        import psutil

        self.me = psutil.Process()
        cores = sorted(self.me.cpu_affinity())
        self.client_cores, self.browser_cores = cores[-1:], cores[:-1]
        self.me.cpu_affinity(self.browser_cores)

    def _threads(self, process):
        return [thread.id for thread in process.threads()]

    def client(self):
        if sys.platform == "linux":
            for thread in self._threads(self.me):
                with contextlib.suppress(ProcessLookupError):
                    os.sched_setaffinity(thread, self.client_cores)
        else:
            self.me.cpu_affinity(self.client_cores)
        print("pin: client on %s, browser on %s, %s" % (self.client_cores, self.browser_cores, self.violations() or "read back as set"), file=sys.stderr, flush=True)

    def _masks(self, process):
        if sys.platform != "linux":
            return {tuple(sorted(process.cpu_affinity()))}
        masks = set()
        for thread in self._threads(process):
            with contextlib.suppress(ProcessLookupError):
                masks.add(tuple(sorted(os.sched_getaffinity(thread))))
        return masks

    def violations(self):
        import psutil

        out = []
        mine = self._masks(self.me)
        if mine != {tuple(self.client_cores)}:
            out.append("client on %s" % sorted(mine))
        read = 0
        for process in self.me.children(recursive=True):
            try:
                masks = self._masks(process)
                if masks and masks != {tuple(self.browser_cores)}:
                    out.append("%s on %s" % (process.name(), sorted(masks)))
                read += bool(masks)
            except (psutil.NoSuchProcess, psutil.ZombieProcess, psutil.AccessDenied):
                continue
        if read < 2:
            out.append("%d processes of the browser read" % read)
        return out


@contextlib.contextmanager
def settled(opening, driver):
    with opening as page:
        state = driver.chrome.script(POOL_JS)
        print("WAIT " + json.dumps(dict(state, kind=driver.kind)), file=sys.stderr, flush=True)
        yield page


def serve(driver, bodies_site, anchor=None):
    """``anchor`` is the client's first page on the arms with the Juggler pipe driven by Marionette: its container is the one the ``ctx`` asks open their pages in."""
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as bodies

    waited = False
    container = driver.chrome.script(CONTAINER_JS)["uc"] if anchor is not None else None
    kept = []

    def fresh():
        """The page of a unit, the same on every arm. With ``own_window`` (phase tap) retail opens it as the client's ``new_page`` does: a window, in a container of its own, and
        every unit of an arm then loads in the same window: sizing the window of one arm takes a while, and a new window that had that while loads faster."""
        nonlocal container
        if not ask.get("own_window"):
            return bodies._fresh_page(driver)
        if not kept:        # one window for every unit of the arm, opened once and never closed: the first load in it is left out of the figures when they are read
            if driver.kind == "ours":
                holder = bodies._fresh_page(driver)
            else:
                if container is None:
                    container = driver.chrome.script(NEW_CONTAINER_JS)["uc"]
                holder = opened_page(bodies, driver, "win", container, ask.get("size"))
            page = holder.__enter__()
            handle = None if driver.kind == "ours" else bodies._handles(driver.session.call("content", "WebDriver:GetWindowHandle", {}))
            kept.append((holder, page, handle))
        return contextlib.nullcontext(kept[0][1])

    def back_to_the_kept_window():
        """Retail only: closing a window of its own leaves Marionette on the first window there is, the default container's, and the units would go on loading there."""
        if kept and kept[0][2] is not None:
            driver.session.call("content", "WebDriver:SwitchToWindow", {"handle": kept[0][2], "name": kept[0][2], "focus": True})

    for line in sys.stdin:
        ask = json.loads(line)
        what = ask["cmd"]
        started = time.monotonic()
        if what == "hits":
            with fresh() as page:
                page.goto(bodies_site.url("/page-a"))
                bodies._settle(page, "window.probe.fetchOne(%s)" % json.dumps(bodies.CACHED), "the first fetch")
                if not waited:
                    bodies._startup_work(page)
                    waited = True
                value = [hit["duration"] for hit in bodies._hits(page, 1)]
        elif what in ("scripts", "big"):
            kind = "small" if what == "scripts" else "big"
            with fresh() as page:
                dropped = DROPPED[0]
                load = bodies._load(bodies_site, page, kind)
                value = {"load": load["load"], "count": load["count"], "dropped": DROPPED[0] - dropped, "pin": PIN.violations() if PIN else None}
                if what == "scripts":
                    value["uc"] = page.chrome.script(CONTAINER_JS)["uc"]
                else:
                    value["y"] = statistics.median(load["durations"])
                if load["count"] != bodies.BODIES:
                    value["doubled"] = page.eval(DOUBLED_JS % {"marker": json.dumps("/script-%s/" % kind)})
        elif what == "first":        # the first load of a page in a window just opened: a window on every arm, the same second of rest before the load (a probe, not a test)
            if driver.kind == "ours":
                holder = bodies._fresh_page(driver)
            else:
                if container is None:
                    container = driver.chrome.script(NEW_CONTAINER_JS)["uc"]
                holder = opened_page(bodies, driver, "win", container, ask.get("size"))
            with holder as page:
                time.sleep(1.0)
                load = bodies._load(bodies_site, page, "small")
                value = {"load": load["load"], "count": load["count"]}
            back_to_the_kept_window()
        elif what == "two":
            if driver.kind == "ours":
                holder = bodies._fresh_page(driver)
            else:
                if ask["ctx"] and container is None:
                    container = driver.chrome.script(NEW_CONTAINER_JS)["uc"]
                if ask["noagents"]:
                    driver.chrome.script(NO_AGENTS_JS, (container,))
                holder = opened_page(bodies, driver, ask["shape"], container if ask["ctx"] else 0)
            value = []
            with holder as page:
                for _ in range(2):
                    load = bodies._load(bodies_site, page, "small")
                    row = {"load": load["load"], "count": load["count"], "origin": page.eval("performance.timeOrigin")}
                    row.update(page.chrome.script(WHERE_JS, (bodies_site.url("/page-small"),)))
                    if load["count"] != bodies.BODIES:
                        row["doubled"] = page.eval(DOUBLED_JS % {"marker": json.dumps("/script-small/")})
                    value.append(row)
                if anchor is not None:          # does the client hear of the tab? With no agent born in it, it does not learn its address.
                    anchor.evaluate("() => 1")
                    value[-1]["client_sees"] = [other.url for other in anchor.context.pages if other is not anchor]
        elif what == "look":
            with fresh() as page:
                url = bodies_site.url("/page-a")
                page.goto(url)
                value = page.eval(READ_JS)
                value.update(page.chrome.script(WHERE_JS, (url,)))
        elif what == "count":
            with fresh() as page:
                before = body_files()
                dropped = DROPPED[0]
                page.chrome.script(COUNT_JS)
                heard = Counter()
                if driver.kind == "ours":       # what the client is told of
                    page.page.on("requestfinished", lambda request: heard.update([heard_kind(request.url)]))
                page.goto(bodies_site.url("/page-a"))
                bodies._settle(page, "window.probe.fetchOne(%s)" % json.dumps(bodies.CACHED), "the first fetch")
                bodies._hits(page, 1)
                bodies._load(bodies_site, page, "small")
                if driver.kind == "ours":
                    page.page.wait_for_timeout(3000)
                value = {"tap_service": page.chrome.script("return JSON.stringify('@mozilla.org/juggler/nettap;1' in Cc);"),
                         "channels": page.chrome.script(COUNTS_JS), "client": {kind: heard[kind] for kind in ("script", "cached")} if driver.kind == "ours" else None,
                         "body_files": len(body_files() - before), "files": page.chrome.script(FILES_JS), "dropped": DROPPED[0] - dropped, "pin": PIN.violations() if PIN else None}
        else:
            raise SystemExit("unknown command %r" % what)
        answer({"value": value, "seconds": time.monotonic() - started})


# Phase window (no Juggler): the first load in a new window, in a browser that has just started and in one that has opened windows before.
MEASURE_JS = """(() => {
  const n = performance.getEntriesByType('navigation')[0];
  const paint = Object.fromEntries(performance.getEntriesByType('paint').map(e => [e.name, e.startTime]));
  const res = performance.getEntriesByType('resource').filter(e => e.name.includes('/script-small/'));
  return {connect: n.connectEnd, request: n.requestStart, response: n.responseStart, response_end: n.responseEnd, interactive: n.domInteractive,
          first_res: Math.min(...res.map(e => e.startTime)), last_res: Math.max(...res.map(e => e.responseEnd)), fp: paint['first-paint'], fcp: paint['first-contentful-paint']};
})()"""
PROCS_JS = """
const resolve = arguments[arguments.length - 1];
ChromeUtils.requestProcInfo().then(info => resolve(JSON.stringify(info.children.map(c => c.type).sort())));
"""
DUMP_JS = """
const out = {};
for (const name of Services.prefs.getChildList("")) {
  const type = Services.prefs.getPrefType(name);
  let value = null;
  try { value = type === 32 ? Services.prefs.getStringPref(name) : type === 64 ? Services.prefs.getIntPref(name) : type === 128 ? Services.prefs.getBoolPref(name) : null; } catch (e) {}
  out[name] = [value, Services.prefs.prefHasUserValue(name) ? 1 : 0];
}
return JSON.stringify(out);
"""
# d without one group of the core's prefs (or, d-sock, with the retail value of a default the series changes).
REMOVED = {"d-wr": ["gfx.webrender.software", "gfx.webrender.software.d3d11"], "d-font": ["gfx.font_loader.delay", "gfx.bundled-fonts.activate"],
           "d-occl": ["widget.windows.window_occlusion_tracking.enabled", "zoom.stealth.widget.occlusion_tracking.enabled"], "d-man": ["zoom.stealth.fonts.manifest"],
           "d-motion": ["ui.prefersReducedMotion"]}
ADDED = {"d-sock": {"network.process.enabled": True}}
SETTLE_S, WINDOWS = 5.0, 3
# The Firefox prefs the core declares, by group (p+<group>: only those, engine off; e-<group>: all but those).
GROUPS = {"gfx": ("gfx.", "layout.", "webgl.", "widget.", "media."), "ui": ("ui.",), "net": ("network.", "privacy.", "security.", "browser.", "services.")}


# What Windows Server ships with off and a desktop Windows ships with on: the animations of the client area.
MOTION = "ui.prefersReducedMotion"
LOOK_JS = """return JSON.stringify(["(prefers-reduced-motion: reduce)", "(prefers-reduced-transparency: reduce)",
    "(-moz-overlay-scrollbars)", "(prefers-color-scheme: dark)", "(pointer: fine)", "(forced-colors: active)", "(prefers-contrast)",
    "(-moz-windows-mica)", "(-moz-windows-accent-color-in-titlebar)"].map(q => [q, window.matchMedia(q).matches]));"""


def member(name, group):
    if group == "motion":
        return name == MOTION
    if group == "uirest":
        return name.startswith("ui.") and name != MOTION
    return group_of(name) == group


def group_of(name):
    return next((group for group, prefixes in GROUPS.items() if name.startswith(prefixes)), "rest")


def boot(who, firefox, bodies_base):
    """One launch per ``boot`` command: the browser starts with a new profile, settles, opens ``WINDOWS`` windows one after the other and loads the page twice in each."""
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as bodies
    import webfont_probe
    from _retail_reference import ENV_VARIABLE, RetailDriver, RetailSession
    from _window_origin import CASES, launch_case
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

    bodies_site = Address(bodies_base)
    dpr = CASES[CASE][0]
    exe, prefs = firefox, {}
    if who in ("r159", "r162", "r159m"):
        exe = os.environ[ENV_VARIABLE + ("_162" if who == "r162" else "")]
        if who == "r159m":         # retail with the animations on, as on a desktop Windows
            prefs = {MOTION: 0}
    elif who == "b":
        prefs = {"zoom.stealth.fpp.hw_seed": 0}
    else:
        ours, env, kept = declared(firefox, CASE, launch_case)
        engine = {name: value for name, value in ours.items() if name.startswith("zoom.stealth.")}
        of_firefox = {name: value for name, value in ours.items() if name not in engine}
        if who == "c":
            prefs = engine
        elif who == "r159ui":      # retail with the whole look the core declares
            exe = os.environ[ENV_VARIABLE]
            prefs = {name: value for name, value in of_firefox.items() if name.startswith("ui.")}
        elif who == "e":
            prefs = dict(of_firefox, **{"zoom.stealth.fpp.hw_seed": 0})
        elif who == "p-fake":      # as many user prefs as e, of the same types and lengths, under names nothing reads
            prefs = {"invpw.probe.n%03d" % index: value for index, (_, value) in enumerate(sorted(of_firefox.items()))}
            prefs["zoom.stealth.fpp.hw_seed"] = 0
        elif who[:2] in ("p+", "e-"):
            prefs = {name: value for name, value in of_firefox.items() if member(name, who[2:]) == (who[0] == "p")}
            prefs["zoom.stealth.fpp.hw_seed"] = 0
            print("%s: %s" % (who, sorted(prefs)), file=sys.stderr, flush=True)
        else:
            gone = REMOVED.get(who, [])
            print("%s: removed %s" % (who, {name: ours.get(name) for name in gone}), file=sys.stderr, flush=True)
            prefs = dict({name: value for name, value in ours.items() if name not in gone}, **ADDED.get(who, {}))
        if who not in ("e", "r159ui") and who[:2] not in ("p+", "e-", "p-"):
            os.environ.update(env)
            plain_log = webfont_probe.open_launch_log

            def with_declared_files(profile, *rest):
                shutil.copytree(kept, profile, ignore=shutil.ignore_patterns("user.js"), dirs_exist_ok=True)
                return plain_log(profile, *rest)

            webfont_probe.open_launch_log = with_declared_files
        print("%s: %d prefs of the profile (%d of the engine declared, %d of Firefox declared), env %s" % (
            who, len(prefs), len(engine), len(of_firefox), sorted(k for k in env if k not in os.environ or k.startswith(("MOZ_", "FONTCONFIG", "INVPW")))), file=sys.stderr, flush=True)
    answer({"ready": True})
    for line in sys.stdin:
        ask = json.loads(line)
        started = time.monotonic()
        value = {"windows": []}
        launch = time.monotonic()
        with RetailSession(exe, dpr, prefs=prefs) as session:
            driver = RetailDriver(session)
            while not driver.chrome.script(STARTED_JS)["ready"]:
                time.sleep(0.02)
            value["launch_s"] = time.monotonic() - launch
            value["look"] = driver.chrome.script(LOOK_JS)
            print("%s look: %s" % (who, value["look"]), file=sys.stderr, flush=True)
            time.sleep(SETTLE_S)

            def procs():
                return json.loads(session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": PROCS_JS, "args": []})["value"])

            for _ in range(WINDOWS):
                row = {"procs": procs(), "loads": []}
                opening = time.monotonic()
                with opened_page(bodies, driver, "win", 0) as page:
                    row["window_s"] = time.monotonic() - opening
                    for _ in range(2):
                        load = bodies._load(bodies_site, page, "small")
                        read = {"load": load["load"], "count": load["count"]}
                        read.update(page.eval(MEASURE_JS))
                        read.update(page.chrome.script(WHERE_JS, (bodies_site.url("/page-small"),)))
                        row["loads"].append(read)
                value["windows"].append(row)
            if ask["dump"]:
                value["prefs"] = json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": DUMP_JS, "args": []})["value"])
                value["procs_end"] = procs()
        answer({"value": value, "seconds": time.monotonic() - started})


def main(mode, who, firefox, bodies_base):
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    import pytest

    import _lab_egress
    import webfont_probe
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession
    from _stock_twin import MARIONETTE_ARGS, Chrome, OwnDisplay
    from _window_origin import CASES, launch_case
    from invisible_playwright import InvisiblePlaywright
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

    bodies_site = Address(bodies_base)
    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))     # as the tests have it (conftest): no launch asks the internet where it leaves from
    binary = firefox

    if mode == "boot":
        boot(who, firefox, bodies_base)
        patch.undo()
        return

    if who in ("retail", "retail162"):
        from _retail_reference import ENV_VARIABLE

        with RetailSession(os.environ[ENV_VARIABLE + ("_162" if who == "retail162" else "")], CASES[CASE][0]) as session:
            answer({"ready": True})
            serve(RetailDriver(session), bodies_site)
        patch.undo()
        return

    if who == "m-ours":
        ours, env, kept = declared(firefox, CASE, launch_case)
        os.environ.update(env)
        plain_log = webfont_probe.open_launch_log

        def with_declared_files(profile, *rest):
            shutil.copytree(kept, profile, ignore=shutil.ignore_patterns("user.js"), dirs_exist_ok=True)
            return plain_log(profile, *rest)

        webfont_probe.open_launch_log = with_declared_files
        print("m-ours: %d declared prefs, files %s" % (len(ours), sorted(p.name for p in kept.iterdir())), file=sys.stderr, flush=True)
        with RetailSession(firefox, CASES[CASE][0], prefs=ours) as session:
            answer({"ready": True})
            serve(RetailDriver(session), bodies_site)
        patch.undo()
        return

    global PIN
    side = os.environ.get("PROBE_CLIENT")
    if side == "drop":
        drop_network()
    elif side == "parse":
        parse_network()
    elif side == "mute":
        mute_server()
    elif side == "shout":
        shout_server()
    elif side == "pin":
        PIN = Pin()
    extra = {"extra_args": MARIONETTE_ARGS, "extra_prefs": {"marionette.port": 0}}
    if who == "persist":
        with launch_case(binary, CASE, profile_dir=tempfile.mkdtemp(prefix="invpw-persist-"), **extra) as context:
            page = context.new_page()
            chrome = Chrome(page)
            answer({"ready": True})
            try:
                serve(PlaywrightDriver(page, chrome), bodies_site)
            finally:
                chrome.close()
        patch.undo()
        return
    display = None
    try:
        if who.endswith("-shown"):
            display = OwnDisplay().__enter__()
            os.environ.update(display.environ())
            dpr, panel = CASES[CASE]
            launching = InvisiblePlaywright(seed=42, pin={"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}, binary_path=binary, headless=False,
                                            humanize=False, **extra)
        else:
            launching = launch_case(binary, CASE, **extra)
        with launching as browser:
            page = browser.new_context().new_page()
            chrome = Chrome(page)
            if PIN:
                PIN.client()
            driver = RetailDriver(Session(chrome)) if who.startswith("m2") else PlaywrightDriver(page, chrome)
            answer({"ready": True})
            try:
                serve(driver, bodies_site, page if who == "m2" else None)
            finally:
                chrome.close()
    finally:
        if display is not None:
            display.__exit__(None, None, None)
        patch.undo()


if __name__ == "__main__":
    main(*sys.argv[1:])
