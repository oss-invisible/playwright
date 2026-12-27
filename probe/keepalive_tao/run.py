"""Probe (branch only): which part of the product makes the TAO page fail more often than on retail. Measures, judges nothing.

    python probe/keepalive_tao/run.py --wpt wpt --venv <venv> --arms <arms.json> --out <dir> --passes N --shard K [--smoke]

Arms (a fresh browser per arm and pass, arms rotating): the client (new_page, goto) on the product, on engines whose Juggler has pieces removed (arms.py), and in a container of its
own; and Marionette on retail, on our binary with no Juggler pipe and on the product with the pipe, each opening a tab or a window per page (a window as the client's new_page opens it).
The runner of the web bank is used as it is (wpt_bank/run.py): the server, the trust in its CA, one browser per pass and arm, the guard of a page.

Pages of a pass (one browser): the img-src page, the keepalive page, the TAO page, for every arm.
"""
import argparse
import contextlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "wpt_bank"))
sys.path.insert(0, str(ROOT / "tests"))
import run as bank  # noqa: E402  wpt_bank/run.py

cells, retail = bank.cells, bank.retail

# name: the engine the client drives (new_page, then goto)
CLIENT = {"ours": "ours", "off": "off", "off-a": "off-a", "off-d": "off-d"}
# name: engine, tab or window per page, in a container of its own, no Juggler agents born in that container
MARIONETTE = {"m2": ("off", "tab", False, False), "m2-win": ("off", "win", False, False), "m2-win-a": ("off-a", "win", False, False), "m2-win-b": ("off-b", "win", False, False),
              "m2-win-c": ("off-c", "win", False, False), "m2-win-d": ("off-d", "win", False, False), "m2-win-e": ("off-e", "win", False, False),
              "m3-win": ("off-m3", "win", False, False), "m2-cont": ("off", "win", True, False), "n-cont": ("off-n", "win", True, True)}
ARMS = ("retail", "ours-paced", "ours")  # ours with retail's time between the birth of the window and the navigation, and as the bank runs it

IMG = "/content-security-policy/img-src/img-src-none-blocks-css-background-image.html"
KEEPALIVE = "/fetch/api/redirect/redirect-keepalive.https.any.html"
# The set-up of the failing sub-test (keepalive-helper.js, keepaliveRedirectTest), with both listeners set BEFORE the frame is added: when the frame's document
# begins (a message of its first script, before the fetch), when its message of load arrives, when its load event fires; with a frame of another site and of the same origin.
ORDER = {frame: "/fetch/api/redirect/probe-order-%s.https.any.html" % frame for frame in ("cross", "same")}
ORDER_JS = """// META: global=window
// META: timeout=long
// META: script=/common/utils.js
// META: script=/common/get-host-info.sub.js
// META: script=../resources/keepalive-helper.js
'use strict';
const {HTTP_NOTSAMESITE_ORIGIN, HTTPS_NOTSAMESITE_ORIGIN} = get_host_info();
promise_test(async (test) => {
  const tokenToStash = token();
  const seen = {frame: 'FRAME', start: null, message: null, load: null, childStart: null, childLoad: null, parentLoad: null, stash: null};
  const iframe = document.createElement('iframe');
  let url = getKeepAliveAndRedirectIframeUrl(tokenToStash, HTTPS_NOTSAMESITE_ORIGIN, HTTP_NOTSAMESITE_ORIGIN, false)
      .replace('keepalive-redirect-iframe.html', 'probe-order-iframe.html');
  if (seen.frame === 'same') url = location.origin + url.slice(url.indexOf('/fetch/'));
  iframe.src = url;
  let born = 0;
  window.addEventListener('message', (event) => {
    if (!event.data || event.data.token !== tokenToStash) return;
    if (event.data.probe === 'start') { seen.start = performance.now() - born; seen.childStart = event.data.at; }
    else { seen.message = performance.now() - born; seen.childLoad = event.data.at; }
  });
  iframe.addEventListener('load', () => { seen.load = performance.now() - born; seen.parentLoad = performance.timeOrigin + performance.now(); });
  born = performance.now();
  document.body.appendChild(iframe);
  await new Promise(resolve => test.step_timeout(resolve, 5000));
  seen.stash = await queryToken(tokenToStash);
  assert_unreached('ORDER ' + JSON.stringify(seen));
}, 'probe order');
"""
# keepalive-redirect-iframe.html with a message of its first script, and the two messages carrying the clock of the frame.
FRAME_HTML = """<!doctype html>
<html>
<meta charset="utf-8">
<script>
const SEARCH_PARAMS = new URL(location.href).searchParams;
const ORIGIN1 = SEARCH_PARAMS.get('origin1') || '';
const ORIGIN2 = SEARCH_PARAMS.get('origin2') || '';
const WITH_HEADERS = !!SEARCH_PARAMS.has('with-headers');
const TOKEN = SEARCH_PARAMS.get('token') || '';
window.parent.postMessage({probe: 'start', token: TOKEN, at: performance.timeOrigin + performance.now()}, '*');

const url =
    `${ORIGIN1}/fetch/api/resources/redirect.py?` +
    `delay=500&` +
    `allow_headers=foo&` +
    `location=${ORIGIN2}/fetch/api/resources/stash-put.py?key=${TOKEN}%26value=on`;

addEventListener('load', () => {
  const headers = WITH_HEADERS ? {'foo': 'bar'} : undefined;
  let p = fetch(url, {keepalive: true, headers});
  window.parent.postMessage({probe: 'load', token: TOKEN, at: performance.timeOrigin + performance.now()}, '*');
});
</script>
</html>
"""
TAO = "/resource-timing/object-not-found-after-TAO-cross-origin-redirect.html"

# A window with the same arguments the client's new_page gives it (TargetRegistry._newPageInternal), from one.py of the observer probe.
OPEN_WINDOW_JS = """
const [uc] = arguments;
const {AppConstants} = ChromeUtils.importESModule("resource://gre/modules/AppConstants.sys.mjs");
const principal = Services.scriptSecurityManager.getSystemPrincipal();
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
return "{}";
"""
STARTED_JS = 'return JSON.stringify({ready: [...Services.wm.getEnumerator("navigator:browser")].every(w => w.gBrowserInit && w.gBrowserInit.delayedStartupFinished)});'
NEW_CONTAINER_JS = """
const {ContextualIdentityService} = ChromeUtils.importESModule("moz-src:///toolkit/components/contextualidentity/ContextualIdentityService.sys.mjs");
return JSON.stringify({uc: ContextualIdentityService.create("probe", "fingerprint", "blue").userContextId});
"""
NO_AGENTS_JS = 'const [uc] = arguments; Services.prefs.setIntPref("probe.agents.off", uc); return "{}";'
# The tabs there are, with the container and the address of each (the smoke prints them: an arm that does not do what its name says is seen).
WHERE_JS = """
const out = [];
for (const win of Services.wm.getEnumerator("navigator:browser"))
  for (const tab of win.gBrowser.tabs)
    out.push({uc: tab.linkedBrowser.browsingContext.originAttributes.userContextId, path: tab.linkedBrowser.currentURI.filePath, tabs: win.gBrowser.tabs.length});
return JSON.stringify({windows: [...Services.wm.getEnumerator("navigator:browser")].length, pages: out});
"""


class Session:
    """A Marionette connection that remembers the context it is in, as retail.RetailSession does."""

    def __init__(self, marionette) -> None:
        self.marionette, self.context = marionette, None

    def call(self, context, command, params):
        if self.context != context:
            self.marionette.call("Marionette:SetContext", {"value": context})
            self.context = context
        return self.marionette.call(command, params)


def chrome_value(session, script: str, args=()):
    return json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": script, "args": list(args)})["value"])


def handles(session) -> list:
    answer = session.call("content", "WebDriver:GetWindowHandles", {})
    return answer["value"] if isinstance(answer, dict) else answer


def window_go(session, url: str, uc: int) -> None:
    """The page in a window of its own, as the client's new_page, then close of the old one, then goto."""
    session.call("chrome", "WebDriver:ExecuteScript", {"script": "Services.cookies.removeAll();", "args": []})
    before = set(handles(session))
    chrome_value(session, OPEN_WINDOW_JS, (uc,))
    deadline = time.monotonic() + 30
    while True:
        new = [handle for handle in handles(session) if handle not in before]
        if new and chrome_value(session, STARTED_JS)["ready"]:
            break
        if time.monotonic() > deadline:
            raise AssertionError("no window in container %d within 30 s" % uc)
        time.sleep(0.02)
    session.call("content", "WebDriver:CloseWindow", {})
    session.call("content", "WebDriver:SwitchToWindow", {"handle": new[0], "focus": True})
    session.call("content", "WebDriver:Navigate", {"url": url})


@contextlib.contextmanager
def product(arm: dict, trust_model: Path, dpr: float):
    """The client on the engine of <arm>, with the seal of that engine."""
    before = os.environ.get("INVISIBLE_SEAL_FILE"), bank.ENGINE
    os.environ["INVISIBLE_SEAL_FILE"], bank.ENGINE = arm["seal"], arm["binary"]
    try:
        with bank.ours(trust_model, dpr) as go:
            yield go
    finally:
        seal, bank.ENGINE = before
        if seal is None:
            os.environ.pop("INVISIBLE_SEAL_FILE", None)
        else:
            os.environ["INVISIBLE_SEAL_FILE"] = seal


def capture(arm: dict, trust_model: Path, dpr: float) -> dict:
    """The profile, the arguments and the environment the product launches with, taken where the client would start the process."""
    from invisible_core.juggler import connection

    kept = Path(tempfile.mkdtemp(prefix="probe-declared-")) / "profile"
    got = {"profile": str(kept)}

    def take(executable, argv, env):
        old = argv[argv.index("-profile") + 1]
        shutil.copytree(old, kept, ignore=shutil.ignore_patterns(".owner.lock", "parent.lock", ".parentlock", "lock"))
        got.update(executable=str(executable), argv=[str(a) for a in argv], env=dict(env), old=str(old))
        raise RuntimeError("probe: the launch is taken here")

    original = connection._spawn_windows, connection._spawn_posix
    connection._spawn_windows = connection._spawn_posix = take
    try:
        with product(arm, trust_model, dpr):
            pass
    except Exception:  # noqa: BLE001
        if "env" not in got:
            raise
    finally:
        connection._spawn_windows, connection._spawn_posix = original
    # Names only: the environment of a job holds its token.
    changed = sorted(name for name, value in got["env"].items() if os.environ.get(name) != value)
    print("m-ours: arguments of the product %s" % ["<profile>" if a == got["old"] else a for a in got["argv"][1:]], flush=True)
    print("m-ours: names of the environment the product adds or changes %s" % changed, flush=True)
    print("m-ours: files of its profile %s" % sorted(p.name for p in kept.iterdir()), flush=True)
    return got


class Declared(bank.Retail):
    """Our binary driven as retail is: Marionette and no Juggler pipe, with what the product declares."""

    def __init__(self, declared: dict, dpr: float, trust_model: Path) -> None:
        super().__init__(declared["executable"], dpr, trust_model)
        self.declared = declared

    def __enter__(self):
        given = self.declared
        try:
            self._profile = tempfile.mkdtemp(prefix="probe-declared-run-")
            shutil.copytree(given["profile"], self._profile, dirs_exist_ok=True)
            user = Path(self._profile, "user.js")
            user.write_text(retail._user_js(retail.PROFILE_PREFS) + user.read_text(encoding="utf-8") + "\n"
                            + retail._user_js({"marionette.port": 0, "remote.prefs.recommended": False}), encoding="utf-8")
            self._display = bank.OwnDisplay().__enter__()
            env = {name: value.replace(given["old"], self._profile) for name, value in given["env"].items() if name not in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "INVPW_DESKTOP")}
            env = self._display.environ(env)
            env.update(MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1", MOZ_CRASHREPORTER_DISABLE="1")
            log = bank.webfont_probe.open_launch_log(self._profile, self.executable, env)
            try:
                self._process = subprocess.Popen([self.executable, "-no-remote", "-profile", self._profile] + bank.MARIONETTE_ARGS + ["about:blank"], env=env, stdout=log, stderr=log)
            finally:
                log.close()
            port = bank.webfont_probe.marionette_active_port(Path(self._profile), timeout=120)
            self._marionette = bank.webfont_probe._Marionette(port)
            self._marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"pageLoadStrategy": "none"}}})
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self


class RetailWindow(bank.Retail):
    def go(self, url: str) -> None:
        window_go(self, url, 0)


class DeclaredWindow(Declared):
    def go(self, url: str) -> None:
        window_go(self, url, 0)


@contextlib.contextmanager
def session_of(arm: dict, trust_model: Path, **options):
    """The product on the engine of <arm>, with the profile that holds the CA of the server: (the session, its persistent context)."""
    from invisible_playwright import InvisiblePlaywright

    before = os.environ.get("INVISIBLE_SEAL_FILE")
    os.environ["INVISIBLE_SEAL_FILE"] = arm["seal"]
    profile = Path(tempfile.mkdtemp(prefix="probe-session-"))
    try:
        cells.copy_trust_model(trust_model, profile)
        session = InvisiblePlaywright(seed=bank.SEED, binary_path=arm["binary"], headless=True, humanize=False, show_cursor=False, profile_dir=profile,
                                      timezone=bank.ZONE, locale=bank.LANGUAGE, **options)
        with session as context:
            yield session, context, profile
    finally:
        if before is None:
            os.environ.pop("INVISIBLE_SEAL_FILE", None)
        else:
            os.environ["INVISIBLE_SEAL_FILE"] = before
        shutil.rmtree(profile, ignore_errors=True)


@contextlib.contextmanager
def new_context_side(arm: dict, trust_model: Path, dpr: float):
    """The client, in a context of its own of the same browser, with the context options of the product."""
    with session_of(arm, trust_model) as (session, context, _):
        other = context.browser.new_context(**session._default_context_kwargs())
        open_page = context.pages[0] if context.pages else other.new_page()

        def go(url):
            nonlocal open_page
            other.clear_cookies()
            page = other.new_page()
            open_page.close()
            open_page = page
            page.goto(url, wait_until="commit", timeout=30000)

        yield go


@contextlib.contextmanager
def marionette_side(arm: dict, shape: str, own_container: bool, no_agents: bool, smoke: bool, trust_model: Path, dpr: float):
    """The product with its Juggler pipe, the pages opened and driven through Marionette."""
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    with session_of(arm, trust_model, extra_args=list(bank.MARIONETTE_ARGS), extra_prefs={"marionette.port": 0}) as (session, context, profile):
        # The launch has no window. The client opens one with a page in a context of its own, which comes up also where the default container has no agents.
        context.browser.new_context(**session._default_context_kwargs()).new_page()
        marionette = bank.webfont_probe._Marionette(bank.webfont_probe.marionette_active_port(profile, timeout=120))
        try:
            marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"pageLoadStrategy": "none"}}})
            driver = Session(marionette)
            uc = chrome_value(driver, NEW_CONTAINER_JS)["uc"] if own_container else 0
            if no_agents:
                chrome_value(driver, NO_AGENTS_JS, (uc,))
            loads = 0

            def go(url):
                nonlocal loads
                if smoke and loads == 1:
                    print("where (container %d): %s" % (uc, chrome_value(driver, WHERE_JS)), flush=True)
                loads += 1
                if shape == "tab":
                    bank.Retail.go(driver, url)
                else:
                    window_go(driver, url, uc)

            yield go
        finally:
            marionette.close()


@contextlib.contextmanager
def crossed_side(arm: dict, opener: str, trust_model: Path, dpr: float):
    """Who opens the window and who drives it, crossed: the client opens and Marionette navigates, or the script of the Marionette arm opens and the client navigates."""
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    with session_of(arm, trust_model, extra_args=list(bank.MARIONETTE_ARGS), extra_prefs={"marionette.port": 0}) as (session, context, profile):
        open_page = context.pages[0] if context.pages else context.new_page()
        marionette = bank.webfont_probe._Marionette(bank.webfont_probe.marionette_active_port(profile, timeout=120))
        try:
            marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"pageLoadStrategy": "none"}}})
            driver = Session(marionette)

            def new_of(before_handles):
                deadline = time.monotonic() + 30
                while True:
                    new = [handle for handle in handles(driver) if handle not in before_handles]
                    if new and chrome_value(driver, STARTED_JS)["ready"]:
                        return new[0]
                    if time.monotonic() > deadline:
                        raise AssertionError("no new window within 30 s")
                    time.sleep(0.02)

            def go(url):
                nonlocal open_page
                context.clear_cookies()
                before = set(handles(driver))
                if opener == "client":
                    page = context.new_page()
                    handle = None
                    open_page.close()
                    deadline = time.monotonic() + 30
                    while handle is None:
                        left = [h for h in handles(driver) if h not in before]
                        handle = left[0] if left else None
                        if time.monotonic() > deadline:
                            raise AssertionError("the window of new_page is not seen by Marionette")
                        time.sleep(0.02)
                    open_page = page
                    driver.call("content", "WebDriver:SwitchToWindow", {"handle": handle, "focus": True})
                    driver.call("content", "WebDriver:Navigate", {"url": url})
                else:
                    pages = list(context.pages)
                    chrome_value(driver, OPEN_WINDOW_JS, (0,))
                    handle = new_of(before)
                    driver.call("content", "WebDriver:SwitchToWindow", {"handle": handle, "focus": True})
                    deadline = time.monotonic() + 30
                    while True:
                        fresh = [p for p in context.pages if p not in pages]
                        if fresh:
                            break
                        if time.monotonic() > deadline:
                            raise AssertionError("the client does not see the window Marionette opened")
                        open_page.wait_for_timeout(20)  # the client's events come only while a call of the client runs
                    open_page.close()
                    open_page = fresh[0]
                    open_page.goto(url, wait_until="commit", timeout=30000)

            yield go
        finally:
            marionette.close()


@contextlib.contextmanager
def bare_side(arm: dict, keep_options: bool, smoke: bool, trust_model: Path, dpr: float):
    """The client in a context of its own with no viewport: with the other context options of the product, or with none."""
    with session_of(arm, trust_model) as (session, context, _):
        kwargs = session._default_context_kwargs() if keep_options else {}
        for name in ("viewport", "screen"):
            kwargs.pop(name, None)
        other = context.browser.new_context(no_viewport=True, **kwargs)
        open_page = context.pages[0] if context.pages else other.new_page()
        loads = 0

        def go(url):
            nonlocal open_page, loads
            other.clear_cookies()
            page = other.new_page()
            open_page.close()
            open_page = page
            if smoke and loads == 0:
                print("shape (options %s): %s %s" % (sorted(kwargs), page.viewport_size, page.evaluate("[innerWidth, innerHeight, outerWidth, outerHeight]")), flush=True)
            loads += 1
            page.goto(url, wait_until="commit", timeout=30000)

        yield go


@contextlib.contextmanager
def evalnav_side(arm: dict, trust_model: Path, dpr: float):
    """The client's new_page as the bank's, the navigation started by the page itself and not by the client's goto."""
    with session_of(arm, trust_model) as (session, context, _):
        open_page = context.pages[0] if context.pages else context.new_page()

        def go(url):
            nonlocal open_page
            context.clear_cookies()
            page = context.new_page()
            open_page.close()
            open_page = page
            page.evaluate("url => { setTimeout(() => { location.href = url; }, 0); }", url)

        yield go


@contextlib.contextmanager
def paced_side(arm: dict, pause: float, late_close: bool, trust_model: Path, dpr: float):
    """The client's new_page and goto as the bank's, with one thing changed: <pause> seconds between the two, or the close of the old page after the navigation."""
    with session_of(arm, trust_model) as (session, context, _):
        open_page = context.pages[0] if context.pages else context.new_page()

        def go(url):
            nonlocal open_page
            context.clear_cookies()
            page = context.new_page()
            old, open_page = open_page, page
            if not late_close:
                old.close()
            if pause:
                page.wait_for_timeout(pause * 1000)
            page.goto(url, wait_until="commit", timeout=30000)
            if late_close:
                old.close()

        yield go


#: url -> milliseconds retail took, in this job, from the birth of the window of a page to its navigation
RETAIL_GAPS: dict = {}
GAPS_FILE: list = []


def note_gap(arm: str, url: str, birth_gap: float, client_gap: float) -> None:
    """``birth``: now less performance.timeOrigin of the about:blank of the new window; ``client``: since the command that opened it answered."""
    line = json.dumps({"arm": arm, "url": url.rsplit("/", 1)[-1], "birth": round(birth_gap, 1), "client": round(client_gap, 1)})
    GAPS_FILE[0].write(line + "\n")
    GAPS_FILE[0].flush()
    if not 0 < birth_gap < 20000:
        raise AssertionError("the birth of the window is not read: %s" % line)


class TimedRetail(bank.Retail):
    """The bank's retail go (a window per page, the old one closed, then the navigation), with the two instants read."""

    arm = "retail"

    def go(self, url: str) -> None:
        self.call("chrome", "WebDriver:ExecuteScript", {"script": "Services.cookies.removeAll();", "args": []})
        window = self.call("content", "WebDriver:NewWindow", {"type": "window", "focus": True})["handle"]
        born = time.monotonic()
        self.call("content", "WebDriver:CloseWindow", {})
        self.call("content", "WebDriver:SwitchToWindow", {"handle": window, "focus": True})
        origin = self.call("content", "WebDriver:ExecuteScript", {"script": "return performance.timeOrigin;", "args": []})["value"]
        gap, client = time.time() * 1000 - origin, (time.monotonic() - born) * 1000
        self.call("content", "WebDriver:Navigate", {"url": url})
        RETAIL_GAPS.setdefault(url, []).append(gap)
        note_gap(self.arm, url, gap, client)


class TimedRetailAgain(TimedRetail):
    arm = "retail2"


@contextlib.contextmanager
def timed_ours(name: str, arm: dict, paced: bool, trust_model: Path, dpr: float):
    """The bank's go of ours (new_page, the old page closed, goto); paced, the goto waits until the window is as old as retail's were at their navigation."""
    with session_of(arm, trust_model) as (session, context, _):
        open_page = context.pages[0] if context.pages else context.new_page()

        def go(url):
            nonlocal open_page
            context.clear_cookies()
            page = context.new_page()
            born = time.monotonic()
            old, open_page = open_page, page
            old.close()
            origin = page.evaluate("performance.timeOrigin")
            if paced:
                wait = statistics.median(RETAIL_GAPS[url]) - (time.time() * 1000 - origin)
                if wait > 0:
                    page.wait_for_timeout(wait)
            gap, client = time.time() * 1000 - origin, (time.monotonic() - born) * 1000
            page.goto(url, wait_until="commit", timeout=30000)
            note_gap(name, url, gap, client)

        yield go


def sides(arms: dict, declared: dict, smoke: bool) -> dict:
    @contextlib.contextmanager
    def m_ours(shape, trust_model, dpr):
        with (Declared if shape == "tab" else DeclaredWindow)(declared, dpr, trust_model) as session:
            yield session.go

    @contextlib.contextmanager
    def retail_window(trust_model, dpr):
        with RetailWindow(retail.retail_executable(), dpr, trust_model) as session:
            yield session.go

    out = {"retail": bank.real, "retail-win": retail_window,
           "m-ours": lambda trust_model, dpr: m_ours("tab", trust_model, dpr), "m-ours-win": lambda trust_model, dpr: m_ours("win", trust_model, dpr),
           "off-newctx": lambda trust_model, dpr: new_context_side(arms["off"], trust_model, dpr),
           "off-novp": lambda trust_model, dpr: bare_side(arms["off"], True, smoke, trust_model, dpr),
           "off-plain": lambda trust_model, dpr: bare_side(arms["off"], False, smoke, trust_model, dpr),
           "off-evalnav": lambda trust_model, dpr: evalnav_side(arms["off"], trust_model, dpr),
           "off-pause": lambda trust_model, dpr: paced_side(arms["off"], 0.5, False, trust_model, dpr),
           "off-lateclose": lambda trust_model, dpr: paced_side(arms["off"], 0, True, trust_model, dpr),
           "cli-mar": lambda trust_model, dpr: crossed_side(arms["off"], "client", trust_model, dpr),
           "mar-cli": lambda trust_model, dpr: crossed_side(arms["off"], "marionette", trust_model, dpr)}
    for name, engine in CLIENT.items():
        out[name] = lambda trust_model, dpr, engine=engine: product(arms[engine], trust_model, dpr)
    for name, (engine, shape, own, none) in MARIONETTE.items():
        out[name] = lambda trust_model, dpr, engine=engine, shape=shape, own=own, none=none: marionette_side(arms[engine], shape, own, none, smoke, trust_model, dpr)
    for name, retail_class in (("retail", TimedRetail), ("retail2", TimedRetailAgain)):
        @contextlib.contextmanager
        def timed_retail(trust_model, dpr, retail_class=retail_class):
            with retail_class(retail.retail_executable(), dpr, trust_model) as session:
                yield session.go

        out[name] = timed_retail
    out["ours"] = lambda trust_model, dpr: timed_ours("ours", arms["ours"], False, trust_model, dpr)
    out["ours-paced"] = lambda trust_model, dpr: timed_ours("ours-paced", arms["ours"], True, trust_model, dpr)
    missing = [name for name in ARMS if name not in out]
    if missing:
        raise SystemExit("FAIL probe: no side for %s" % missing)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--arms", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--passes", required=True, type=int)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--smoke", action="store_true", help="red if a page of any arm gave no report")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for frame in ORDER:
        (args.wpt / "fetch" / "api" / "redirect" / f"probe-order-{frame}.https.any.js").write_text(ORDER_JS.replace("FRAME", frame), encoding="utf-8", newline="\n")
    (args.wpt / "fetch" / "api" / "resources" / "probe-order-iframe.html").write_text(FRAME_HTML, encoding="utf-8", newline="\n")
    system = platform.system().lower()
    arms = json.loads(args.arms.read_text(encoding="utf-8"))
    work = Path(tempfile.mkdtemp(prefix="probe-keepalive-"))
    reports = work / "reports"
    reports.mkdir()
    trust_model = work / "trust"
    cells.prepare_trust_model(retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    silent = []
    with bank.server(args.wpt.resolve(), args.venv, reports, args.out / f"server-{system}-{args.shard}.log"), \
            open(args.out / f"results-{system}-{args.shard}.jsonl", "w", encoding="utf-8") as results:
        from invisible_playwright import InvisiblePlaywright

        os.environ["INVISIBLE_SEAL_FILE"] = arms["ours"]["seal"]
        with InvisiblePlaywright(seed=bank.SEED, binary_path=arms["ours"]["binary"], headless=True, timezone=bank.ZONE, locale=bank.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        del os.environ["INVISIBLE_SEAL_FILE"]
        print(f"device pixel ratio of ours: {dpr}", flush=True)
        bank.SIDES.clear()
        bank.SIDES.update(sides(arms, capture(arms["ours"], trust_model, dpr), args.smoke))
        retail_seconds: dict = {}
        GAPS_FILE.append(open(args.out / f"gaps-{system}-{args.shard}.txt", "w", encoding="utf-8"))
        for turn in range(args.passes):
            number = args.shard * args.passes + turn
            start = turn % len(ARMS)  # the first pass of every job begins with retail, whose gap the paced arm needs
            for side in ARMS[start:] + ARMS[:start]:
                pages = [IMG] + [ORDER[frame] for frame in (("cross", "same") if number % 2 == 0 else ("same", "cross"))]
                loaded = []
                begun = time.monotonic()

                def record(url, seconds, report, outcome):
                    results.write(json.dumps({"system": system, "arm": side, "pass": number, "position": len(loaded), "url": url,
                                              "seconds": round(seconds, 2), "report": report, "outcome": outcome}) + "\n")
                    results.flush()
                    loaded.append(url)
                    if report is None:
                        silent.append((side, url, outcome))
                    elif side == "retail":
                        retail_seconds.setdefault(url, seconds)

                try:
                    bank.one_pass(side, [{"url": url, "timeout": None} for url in pages], trust_model, dpr, reports, record, retail_seconds)
                except Exception as failure:  # noqa: BLE001  an arm whose browser does not start costs its own pass, not the job
                    silent.append((side, "launch", f"{type(failure).__name__}: {str(failure)[:300]}"))
                print(f"pass {number} {side}: {time.monotonic() - begun:.0f} s", flush=True)
    for side, url, outcome in silent:
        print(f"no report: {side} {url} {outcome}", flush=True)
    if args.smoke and silent:
        raise SystemExit("FAIL probe: %d pages gave no report" % len(silent))
    return 0


if __name__ == "__main__":
    sys.exit(main())
