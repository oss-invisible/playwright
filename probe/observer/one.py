"""Probe (branch only): one browser in a process of its own. It takes commands as JSON lines on stdin and answers on stdout with lines that start with ``ARM ``.

    python probe/observer/one.py <chrome> <ours|m-ours|off-shown|m2|m2-shown|retail> <firefox> <bodies site>

The browser is driven with Marionette in scope (the work of the cache and of the pages of 100 scripts, as the test of the response bodies asks it). ``ours`` and ``off-shown`` are driven by
the client; ``m-ours`` is our executable driven as retail is, with no Juggler pipe, with the profile and the environment the product launches with; ``m2`` and ``m2-shown`` are the product
with its Juggler pipe, the pages opened and driven as retail is. ``-shown`` is the product with a window on a display of the kind retail is on. ``retail`` is the stock Firefox of the job.
"""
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


def serve(driver, bodies_site):
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as bodies

    waited = False
    for line in sys.stdin:
        ask = json.loads(line)
        what = ask["cmd"]
        started = time.monotonic()
        if what == "hits":
            with bodies._fresh_page(driver) as page:
                page.goto(bodies_site.url("/page-a"))
                bodies._settle(page, "window.probe.fetchOne(%s)" % json.dumps(bodies.CACHED), "the first fetch")
                if not waited:
                    bodies._startup_work(page)
                    waited = True
                value = [hit["duration"] for hit in bodies._hits(page, 1)]
        elif what in ("scripts", "big"):
            kind = "small" if what == "scripts" else "big"
            with bodies._fresh_page(driver) as page:
                load = bodies._load(bodies_site, page, kind)
                value = {"load": load["load"], "count": load["count"]}
                if what == "scripts":
                    value["uc"] = page.chrome.script(CONTAINER_JS)["uc"]
                else:
                    value["y"] = statistics.median(load["durations"])
                if load["count"] != bodies.BODIES:
                    value["doubled"] = page.eval(DOUBLED_JS % {"marker": json.dumps("/script-%s/" % kind)})
        else:
            raise SystemExit("unknown command %r" % what)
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

    if who == "retail":
        from _retail_reference import ENV_VARIABLE

        with RetailSession(os.environ[ENV_VARIABLE], CASES[CASE][0]) as session:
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

    extra = {"extra_args": MARIONETTE_ARGS, "extra_prefs": {"marionette.port": 0}}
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
            driver = RetailDriver(Session(chrome)) if who.startswith("m2") else PlaywrightDriver(page, chrome)
            answer({"ready": True})
            try:
                serve(driver, bodies_site)
            finally:
                chrome.close()
    finally:
        if display is not None:
            display.__exit__(None, None, None)
        patch.undo()


if __name__ == "__main__":
    main(*sys.argv[1:])
