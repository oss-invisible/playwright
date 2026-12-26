"""Probe (branch only): one browser in a process of its own. It takes commands as JSON lines on stdin and answers on stdout with lines that start with ``ARM ``.

    python probe/observer/one.py <chrome|plain> <retail|ours> <firefox or -> <bodies site> <long site>

``chrome`` is the browser with Marionette (the work of the cache and of the page of 100 scripts, as the test of the response bodies asks it); ``plain`` is the browser of the two looks
(the long page, no Marionette on ours; retail with the focus prefs).
"""
import json
import os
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


def serve(driver, chrome_mode, bodies_site, long_site):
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
                value = {"load": load["load"], "count": load["count"], "durations": load.get("durations")}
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


def main(mode, who, firefox, bodies_base, long_base):
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    import pytest

    import _lab_egress
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
    from _stock_twin import MARIONETTE_ARGS, RETAIL_FOCUS_PREFS, Chrome
    from _window_origin import CASES, launch_case
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

    bodies_site, long_site = Address(bodies_base), Address(long_base)
    chrome_mode = mode == "chrome"
    if who == "retail":
        prefs = {} if chrome_mode else {"prefs": RETAIL_FOCUS_PREFS}
        with RetailSession(retail_executable(), CASES[CASE][0], **prefs) as session:
            answer({"ready": True})
            serve(RetailDriver(session), chrome_mode, bodies_site, long_site)
        return
    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))     # as the tests have it (conftest): no launch asks the internet where it leaves from
    binary = None if firefox == "-" else firefox
    extra = {"extra_args": MARIONETTE_ARGS, "extra_prefs": {"marionette.port": 0}} if chrome_mode else {}
    try:
        with launch_case(binary, CASE, **extra) as browser:
            page = browser.new_context().new_page()
            chrome = Chrome(page) if chrome_mode else None
            answer({"ready": True})
            try:
                serve(PlaywrightDriver(page, chrome), chrome_mode, bodies_site, long_site)
            finally:
                if chrome is not None:
                    chrome.close()
    finally:
        patch.undo()


if __name__ == "__main__":
    main(*sys.argv[1:])
