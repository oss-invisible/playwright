"""Probe (branch only, never merged): one browser of one arm, in a process of its own. It loads the long page of the times test when asked and answers the times of the load.

    python probe/arms/one.py <arm> <engine executable of the arm> <inner size as JSON, or ->

A line of stdin is ``{"url": ..., "same_page": ...}``; the answer is a line of stdout that starts with ``ARM ``. The first ``ARM `` line says the browser is up. The load is ``_load``
of the long page on every arm: a window of its own, closed at its end; ``same_page`` judges the second ``goto`` of a page that is already open.

    a, a2   retail Firefox 162.0.2 driven by Marionette, the prefs of the reference of the times test
    b       our binary without Juggler's actor and without the pipe, driven as retail, with the environment, profile files and prefs the product launches with
    b0      the same, the prefs of retail only (environment and profile files of the product)
    b1      the same, without environment, profile files or prefs of the product
    b1f     b1 on a copy without the bundled fonts that retail does not ship
    p0..p6  b0 plus one group of the prefs of the product (GROUPS, in order; a pref goes to the first group whose pattern it matches)
    m_X     b without the part X of the last group of GROUPS (SETS)
    q_X     b0 plus the part X of the last group of GROUPS

``a`` and ``b0`` also say the value their browser has for every pref the product declares, so what differs from retail can be told apart from what does not.
    c       the product with the Juggler pipe on and no content agent in the default container, no client attached to it; windows opened and driven as retail
    d       the product as it is, no client attached to the default container, so without the two empty world scripts; windows opened and driven as retail
    d1      d with the client attached to the default container (``Browser.enable`` with ``attachToDefaultContext``, what the client sends)
    d2      d1 with the two empty world scripts declared to the default container
    es      the product driven by its client, a window on a display of the kind retail is on, with the two focus prefs of the reference (no occlusion tracking)
    esn     es without the two focus prefs
    esfr    es with layout.frame_rate -1 (hardware vsync, as retail); efr the same for e
    ef      e with the two focus prefs
    e, e2   the product as it is (headless: its own hidden desktop), driven by its client
"""
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

GROUPS = (r"(dom\.ipc\.|fission\.|browser\.tabs\.remote)", r"(gfx\.|layers\.|webgl\.|widget\.)", r"font\.", r"network\.", r"(media\.|dom\.media|dom\.webaudio)",
          r"(browser\.|extensions\.|toolkit\.|app\.|services\.|datareporting\.)", r"")


def group_of(name):
    return next(i for i, pattern in enumerate(GROUPS) if re.match(pattern, name))


_LAYOUT = r"layout\.|content\.|slider\.|general\.autoScroll|middlemouse\.|full-screen"
SETS = {"frame": r"layout\.frame_rate$", "scheme": r"layout\.css\.prefers-color-scheme\.content-override$", "ui": r"ui\.", "zoom": r"zoom\.", "layout": "(%s)" % _LAYOUT, "privacy": r"privacy\.",
        "rest": r"(?!ui\.|zoom\.|privacy\.|%s)" % _LAYOUT}


def part_of(name, part):
    return group_of(name) == len(GROUPS) - 1 and re.match(SETS[part], name) is not None


VALUES_JS = """
const out = {};
for (const name of arguments[0]) {
  const type = Services.prefs.getPrefType(name);
  out[name] = type == Services.prefs.PREF_STRING ? Services.prefs.getStringPref(name) : type == Services.prefs.PREF_INT ? Services.prefs.getIntPref(name)
    : type == Services.prefs.PREF_BOOL ? Services.prefs.getBoolPref(name) : null;
}
return JSON.stringify(out);
"""

# The container of the tab that loads: the noagents copy skips only the default one, so an arm that skipped nothing has to be seen.
CONTAINER_JS = ('return JSON.stringify({uc: Services.wm.getMostRecentWindow("navigator:browser")'
                '.gBrowser.selectedBrowser.browsingContext.originAttributes.userContextId});')
# Whether Juggler's actor is registered in this browser (the noactor copy has to say no), and the version.
ACTOR_JS = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
let actor = "yes";
try { win.gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.getActor("JugglerFrame"); } catch (e) { actor = "no"; }
return JSON.stringify({actor, version: Services.appinfo.version});
"""


class Address:
    """What ``_load`` asks of a site, when the server is in another process."""

    def __init__(self, url):
        self._url = url

    def url(self, path):
        return self._url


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


def client_default_context(arm):
    """What the client says to the default container at its start: ``c`` and ``d`` do not attach to it, ``d2`` also declares the two world scripts to it."""
    from invisible_core.juggler import connection
    from invisible_core.juggler.injected import init_script_list

    original = connection.Connection.startup_send
    done = []

    def said(self, method, params):
        if method != "Browser.enable":
            return original(self, method, params)
        if arm in ("c", "d"):
            params = dict(params, attachToDefaultContext=False)
        result = original(self, method, params)
        if arm == "d2":
            original(self, "Browser.setInitScripts", {"scripts": init_script_list(())})
        done.append(params["attachToDefaultContext"])
        return result

    connection.Connection.startup_send = said
    return done


def main(arm, firefox, inner_json):
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    if os.environ.get("MOZ_PROFILER_SHUTDOWN"):
        from invisible_core import environment          # the core drops every MOZ_* of the shell from the engine

        environment.FAMILIES_PASSED += tuple(k for k in os.environ if k.startswith("MOZ_PROFILER_"))
    import pytest

    import _lab_egress
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as page_test
    import webfont_probe
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable, size_by_content
    import _marionette
    from _stock_twin import RETAIL_FOCUS_PREFS, Chrome, OwnDisplay
    from _window_origin import CASES, launch_case
    from invisible_playwright import InvisiblePlaywright

    inner = None if inner_json == "-" else json.loads(inner_json)
    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))     # as the tests have it (conftest): no launch asks the internet where it leaves from
    dpr, panel = CASES[page_test.CASE]
    page_test.READ_JS = "Object.assign(%s, {inner: [innerWidth, innerHeight], nav: performance.getEntriesByType('navigation')[0].toJSON()})" % page_test.READ_JS
    seen, looked = {}, []

    def priorities():
        """The kind and the priority class of every Firefox process below this one."""
        import psutil

        out = []
        for child in psutil.Process().children(recursive=True):
            try:
                if child.name().lower().startswith("firefox"):
                    line = child.cmdline()
                    out.append([line[-1] if "-contentproc" in line else "parent", int(child.nice())])
            except psutil.Error:
                pass
        return sorted(out)

    def serve(driver, ready):
        answer(dict(ready, ready=True))
        for line in sys.stdin:
            ask = json.loads(line)
            seen.clear()
            if "raf" in ask:
                try:
                    with page_test._new_window(driver) as page:
                        page.goto(ask["raf"])
                        page_test.wait_until(lambda: page.eval("!!window.raf"), page_test.DEADLINE_S, lambda: page.wait_for_timeout(200))
                        answer({"raf": page.eval("window.raf")})
                except Exception as exc:        # noqa: BLE001
                    answer({"error": "%s: %s" % (type(exc).__name__, exc)})
                continue
            try:
                load = page_test._load(Address(ask["url"]), driver, ask["same_page"], False)
            except Exception as exc:        # noqa: BLE001
                answer({"error": "%s: %s" % (type(exc).__name__, exc)})
                continue
            if len(looked) < 3:
                looked.append(1)
                seen["prio"] = priorities()
            answer(dict(seen, times=load["times"], inner=load["inner"], nav=load["nav"], snapshots=len(load["snapshots"])))

    offset = [0, 0]     # the chrome inner less the page inner, learned on the first window

    def size_page(page):
        """The page of the arm has the inner size of the product's page."""
        for _ in range(4):
            chrome = size_by_content(page.session, [inner[0] + offset[0], inner[1] + offset[1]])[1]["inner"]
            for _ in range(20):         # the page of a tab is resized after its window
                have = page.eval("[innerWidth, innerHeight]")
                if have == inner:
                    return
                time.sleep(0.1)
            offset[:] = [chrome[i] - have[i] for i in (0, 1)]
        raise RuntimeError("page inner %s, wanted %s (chrome inner %s)" % (have, inner, chrome))

    def driven_as_retail(driver, ready):
        """Every window the load opens gets the content size of the product's."""
        original = page_test._new_window

        @contextlib.contextmanager
        def sized(of):
            with original(of) as page:
                if inner is not None:
                    size_page(page)
                seen.update(page.chrome.script(CONTAINER_JS))
                yield page

        page_test._new_window = sized
        names = ready.pop("ask", None)
        if names:
            ready["values"] = driver.chrome.script(VALUES_JS, (names,))
        serve(driver, dict(ready, **driver.chrome.script(ACTOR_JS)))

    def retail(executable, prefs, **extra):
        with RetailSession(executable, dpr, prefs=prefs) as session:
            driven_as_retail(RetailDriver(session), dict(extra, prefs=len(prefs)))
            if os.environ.get("MOZ_PROFILER_SHUTDOWN"):
                session.quit()         # the profile is written by a browser that ends by itself

    class Session:
        """The commands of the retail driver over the Marionette connection of the product."""

        set_inner_size = RetailSession.set_inner_size

        def __init__(self, chrome):
            self.marionette, self.context = chrome._m, "chrome"

        def call(self, context, command, params):
            if self.context != context:
                self.marionette.call("Marionette:SetContext", {"value": context})
                self.context = context
            return self.marionette.call(command, params)

    def on_a_display():
        display = OwnDisplay().__enter__()
        os.environ.update(display.environ())
        return display

    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    if arm in ("a", "a2"):
        extra = {"ask": sorted(declared(os.environ["FF"], page_test.CASE, launch_case)[0])} if arm == "a" else {}
        retail(retail_executable(), dict(RETAIL_FOCUS_PREFS), **extra)
    elif arm in ("b", "b0", "b1", "b1f") or re.fullmatch(r"p\d|[mq]_\w+", arm):
        prefs = dict(RETAIL_FOCUS_PREFS)
        extra = {}
        if arm not in ("b1", "b1f"):
            ours, env, kept = declared(os.environ["FF"], page_test.CASE, launch_case)
            os.environ.update(env)
            plain_log = webfont_probe.open_launch_log

            def with_declared_files(profile, *rest):
                shutil.copytree(kept, profile, ignore=shutil.ignore_patterns("user.js"), dirs_exist_ok=True)
                return plain_log(profile, *rest)

            webfont_probe.open_launch_log = with_declared_files
            if arm == "b":
                prefs = dict(ours, **RETAIL_FOCUS_PREFS)
                extra = {"declared": ours}
            elif arm == "b0":
                extra = {"ask": sorted(ours)}
            elif arm[0] == "m":
                prefs = dict({k: v for k, v in ours.items() if not part_of(k, arm[2:])}, **RETAIL_FOCUS_PREFS)
                extra = {"names": sorted(k for k in ours if part_of(k, arm[2:]))}
            elif arm[0] == "q":
                part = {k: v for k, v in ours.items() if part_of(k, arm[2:])}
                prefs = dict(part, **RETAIL_FOCUS_PREFS)
                extra = {"names": sorted(part)}
            else:
                group = {k: v for k, v in ours.items() if group_of(k) == int(arm[1])}
                prefs = dict(group, **RETAIL_FOCUS_PREFS)
                extra = {"group": GROUPS[int(arm[1])], "names": sorted(group)}
        retail(firefox, prefs, **extra)
    elif arm in ("c", "d", "d1", "d2"):
        done = client_default_context(arm)
        display = on_a_display()
        try:
            with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox, headless=False, humanize=False,
                                     **_marionette.launch(RETAIL_FOCUS_PREFS)) as browser:
                chrome = Chrome(browser.new_context().new_page())       # a page of the client in a container of its own: Marionette needs a window
                try:
                    driven_as_retail(RetailDriver(Session(chrome)), {"attached_to_default": done})
                finally:
                    chrome.close()
        finally:
            display.__exit__(None, None, None)
    elif arm in ("es", "esn", "esfr"):
        display = on_a_display()
        try:
            focus = {} if arm == "esn" else {"extra_prefs": dict(RETAIL_FOCUS_PREFS, **({"layout.frame_rate": -1} if arm == "esfr" else {}))}
            with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox, headless=False, humanize=False, **focus) as browser:
                serve(PlaywrightDriver(browser.new_context().new_page(), None), {"version": browser.version})
        finally:
            display.__exit__(None, None, None)
    elif arm in ("e", "e2", "ef", "efr"):
        more = {"ef": dict(RETAIL_FOCUS_PREFS), "efr": {"layout.frame_rate": -1}}.get(arm)
        with launch_case(firefox, page_test.CASE, **({"extra_prefs": more} if more else {})) as browser:
            serve(PlaywrightDriver(browser.new_context().new_page(), None), {"version": browser.version})
    else:
        raise SystemExit("unknown arm %r" % arm)
    patch.undo()


if __name__ == "__main__":
    main(*sys.argv[1:])
