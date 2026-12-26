"""Probe (branch only): one browser in a process of its own. It takes commands as JSON lines on stdin and answers on stdout with lines that start with ``ARM ``.

    python probe/observer/one.py <chrome|plain> <retail|ours|m-plain|m-ours|off-shown> <firefox or -> <bodies site> <long site> <identity site>

``chrome`` is the browser with Marionette (the work of the cache and of the pages of 100 scripts, as the test of the response bodies asks it); ``plain`` is the browser of the two looks
(the long page, no Marionette on ours; retail with the focus prefs). ``m-plain`` and ``m-ours`` are our executable driven as retail is, with no Juggler pipe: ``m-plain`` with the preferences
of retail only, ``m-ours`` with the profile and the environment the product launches with. ``off-shown`` is the product with a window on a display of the kind retail is on.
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


def serve(driver, chrome_mode, bodies_site, long_site, identity_base, browser=None, recorder=None):
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as long_test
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
        elif what == "scripts":
            with bodies._fresh_page(driver) as page:
                load = bodies._load(bodies_site, page, "small")
                value = {"load": load["load"], "count": load["count"]}
        elif what == "big":
            with bodies._fresh_page(driver) as page:
                load = bodies._load(bodies_site, page, "big")
                value = {"load": load["load"], "count": load["count"], "y": statistics.median(load["durations"])}
        elif what == "identity":
            import identity

            answers = identity.scenario(browser, identity_base, recorder)
            Path(ask["path"]).write_text(json.dumps({"answers": answers, "messages": recorder.take()}), encoding="utf-8")
            value = len(answers)
        elif what == "long":
            value = long_test._load(long_site, driver, ask["same_page"], False)["times"]
        elif what == "profile_start":
            value = driver.chrome.script(
                "return Services.profiler.StartProfiler(Math.pow(2, 23), 0.25, ['js', 'stackwalk', 'cpu'], ['GeckoMain'])"
                ".then(() => JSON.stringify({on: Services.profiler.IsActive()}))")
        elif what == "profile_stop":
            driver.chrome._m.call("WebDriver:SetTimeouts", {"script": 600000})     # writing the profile out is longer than the 30 s of a script
            value = driver.chrome.script(
                "const path = arguments[0]; return Services.profiler.dumpProfileToFileAsync(path)"
                ".then(() => { Services.profiler.StopProfiler(); return JSON.stringify({path}); })", (ask["path"],))
        else:
            raise SystemExit("unknown command %r" % what)
        answer({"value": value, "seconds": time.monotonic() - started})


def main(mode, who, firefox, bodies_base, long_base, identity_base):
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    import pytest

    import _lab_egress
    import identity
    import webfont_probe
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
    from _stock_twin import MARIONETTE_ARGS, RETAIL_FOCUS_PREFS, Chrome, OwnDisplay
    from _window_origin import CASES, launch_case
    from invisible_playwright import InvisiblePlaywright
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

    bodies_site, long_site = Address(bodies_base), Address(long_base)
    chrome_mode = mode == "chrome"
    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))     # as the tests have it (conftest): no launch asks the internet where it leaves from
    binary = None if firefox == "-" else firefox

    if who in ("retail", "m-plain", "m-ours"):
        prefs = {} if chrome_mode else dict(RETAIL_FOCUS_PREFS)
        executable = retail_executable() if who == "retail" else firefox
        if who == "m-ours":
            ours, env, kept = declared(firefox, CASE, launch_case)
            prefs = dict(ours, **prefs)
            os.environ.update(env)
            plain_log = webfont_probe.open_launch_log

            def with_declared_files(profile, *rest):
                shutil.copytree(kept, profile, ignore=shutil.ignore_patterns("user.js"), dirs_exist_ok=True)
                return plain_log(profile, *rest)

            webfont_probe.open_launch_log = with_declared_files
            print("m-ours: %d declared prefs, files %s" % (len(ours), sorted(p.name for p in kept.iterdir())), file=sys.stderr, flush=True)
        with RetailSession(executable, CASES[CASE][0], prefs=prefs) as session:
            answer({"ready": True})
            serve(RetailDriver(session), chrome_mode, bodies_site, long_site, identity_base)
        patch.undo()
        return

    recorder = identity.Recorder()
    extra = {"extra_args": MARIONETTE_ARGS, "extra_prefs": {"marionette.port": 0}} if chrome_mode else {}
    display = None
    try:
        if who == "off-shown":
            display = OwnDisplay().__enter__()
            os.environ.update(display.environ())
            dpr, panel = CASES[CASE]
            launching = InvisiblePlaywright(seed=42, pin={"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}, binary_path=binary, headless=False,
                                            humanize=False, **extra)
        else:
            launching = launch_case(binary, CASE, **extra)
        with launching as browser:
            page = browser.new_context().new_page()
            chrome = Chrome(page) if chrome_mode else None
            answer({"ready": True})
            try:
                serve(PlaywrightDriver(page, chrome), chrome_mode, bodies_site, long_site, identity_base, browser, recorder)
            finally:
                if chrome is not None:
                    chrome.close()
    finally:
        if display is not None:
            display.__exit__(None, None, None)
        patch.undo()


if __name__ == "__main__":
    main(*sys.argv[1:])
