"""Probe: where do the milliseconds go in a frame of another site (F290) and in the load of a long page (F372, F460)?

A measurement, not a test, never merged. The pages and the servers are those of the tests of the package (``tests/`` at the
commit the job checks out). All arms of a machine run at once, each with a browser of its own, and take turns, so the
differences are paired.

Arms of the frame scenarios
  ours            the package with the engine under test, unchanged, driven by its client.
  ours-<copy>     the same with a copy of probe/e2/variants.py.
  retail-user     Mozilla's release, a profile used once before, the address on the command line while it was closed,
                  nobody driving it.
  retail          Mozilla's release driven by its Marionette, as the test drives it.

Arms of long-new and long-same: every one is driven by Marionette with the same gesture (new window, sized as the page of
ours, SETTLE_S, Navigate), every profile is new.
  retail          Mozilla's release.
  engine          the engine under test with no package at all.
  ours-bare       the package, the copy whose page processes get no actors; its client attaches to no window.
  ours-unattached the package, unchanged; its client attaches to no window.
  ours            the package as it is used: its client attaches to every window.
  ours-<copy>     the same with a copy of probe/e2/variants.py.

Here (probe/e1) long-same has six arms: ours and ours-bare run the head of the driver; ours-keep the head that keeps the
debuggees of a destroyed context; ours-defer a stand-in where a tab that already has agents only notes a new document
and does the rest after its DOMContentLoaded; ours-all both; and retail. Every text carries the same profiler markers.
hot-same is long-same with a hundred inline scripts, compiled by their loops, in the head of the page. long-profile and
hot-profile are the two with the profiler on: rows of probe/e1/timeline.py, their times are not a measure.

Arms of long-new-settled: the gesture of the client against the one of retail, with and without SETTLE_S before the goto.

Phases: ``fresh`` right after the start of the browsers, ``rest`` after REST_S seconds in which every browser stood still.

Rows: ``TRIAL {json}``, numbers and names of arms only. Times in ms. The run ends red when an arm gave no reading, or
when in some turn the arms differ on "the page is in another process than the first document of its window".
``--smoke``: two loads per arm, to see that every arm works; its numbers are not a measure.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import queue
import re
import statistics
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRAPPER = Path(os.environ.get("WRAPPER_DIR") or "wrapper").resolve()
sys.path[:0] = [str(WRAPPER / "tests"), str(WRAPPER / "scripts"), str(HERE.parent / "e3"), str(HERE.parent / "e1"), str(HERE)]

import timeline  # noqa: E402
import variants  # noqa: E402

WINDOWS = sys.platform == "win32"
LEG = "win" if WINDOWS else "linux"
CASE = "1920x1080-dpr1.0"
#: arm -> the copy of the engine it runs; the arms of Mozilla's release run none
COPY = {"ours": "ours", "ours-keep": "keep", "ours-defer": "defer", "ours-all": "all", "ours-unattached": "ours",
        "ours-bare": "bare"}
#: every copy runs texts that are not published: an error of theirs may quote them, so only its type and the lines of
#: this repository it passed through leave the machine
UNPUBLISHED = tuple(COPY)
E1_ARMS = ("ours", "ours-keep", "ours-defer", "ours-all", "ours-bare", "retail")
ARMS_OF = {scenario: E1_ARMS for scenario in ("long-same", "long-profile", "hot-same", "hot-profile")}
#: the head of the page of hot-same and hot-profile: a hundred scripts whose functions stay alive and were run enough
#: to be compiled
HOT = "".join(
    "<script>(function(){function a(n){return n+%d}function b(n){return a(n)*2}function c(n){return b(n)-1}"
    "function d(n){return c(n)+b(n)}var s=0;for(var i=0;i<2000;i++)s+=d(i);(self.kept=self.kept||[]).push(d);"
    "self.hotSum=(self.hotSum||0)+s})()</script>" % i for i in range(100))
#: Turns of each phase: (fresh, rest).
TURNS = {"f290-new": (24, 64), "f290-warm": (64, 256), "long-new": (8, 24), "long-same": (10, 30), "long-new-settled": (8, 24), "long-profile": (2, 6), "hot-same": (10, 30), "hot-profile": (2, 6)}
REST_S = 30
SMOKE = False
LONG_READINGS = ("dom_content_loaded", "load", "longest_gap", "after_dcl")  # after_dcl: load minus DOMContentLoaded
#: The process of the document the selected tab of the newest window shows.
PID_JS = """const w = Array.from(Services.wm.getEnumerator("navigator:browser")).pop();
return JSON.stringify(w.gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.osPid);"""


def row(**values):
    values["leg"] = LEG
    print("TRIAL " + json.dumps(values, separators=(",", ":")), flush=True)


#: long-profile: {"folder": where the profiles are written, "windows": {arm: [...]}}
PROFILE = None


#: the times of the navigation, in ms from its start
TIMING_JS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return Object.fromEntries(['fetchStart', 'requestStart', 'responseStart', 'responseEnd', 'domInteractive',
    'domContentLoadedEventStart', 'domContentLoadedEventEnd', 'loadEventEnd'].map(k => [k, n[k]])); })()"""
#: written by the browser while it runs: the file that MOZ_PROFILER_SHUTDOWN writes at the quit does not parse
DUMP_JS = """const done = arguments[arguments.length - 1];
Services.profiler.dumpProfileToFileAsync(arguments[0]).then(() => done("written"), error => done(String(error.name)));"""


def profiled():
    """The variables that make the browser launched now record itself."""
    return {"MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_INTERVAL": "0.25", "MOZ_PROFILER_STARTUP_FEATURES": "js,cpu,ipcmessages,jsallocations",
            "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain", "MOZ_PROFILER_STARTUP_ENTRIES": "33554432"}


def dump_profiles(scenario, machine, drivers, failed):
    """Each recorded browser writes what it has in its buffers, asked from its own chrome."""
    for arm, driver in drivers.items():
        try:
            session = driver.session
            session.call("chrome", "WebDriver:SetTimeouts", {"script": 240000})
            path = os.path.join(PROFILE["folder"], arm + ".json")
            said = session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": DUMP_JS, "args": [path]})["value"]
            row(kind="note", scenario=scenario, machine=machine, arm=arm, dump=said)
        except Exception as error:  # noqa: BLE001
            failed.add(arm, error)


def profile_report(scenario, machine, arms, failed):
    names = timeline.Names()
    for arm in sorted(arms, key=lambda arm: arm not in timeline.ARMS_WITH_PUBLIC_NAMES):  # the release first
        path = os.path.join(PROFILE["folder"], arm + ".json")
        try:
            row(kind="note", scenario=scenario, machine=machine, arm=arm, profile_bytes=os.path.getsize(path))
            profile, items = timeline.read(path)
            if profile is not None:
                if arm in timeline.ARMS_WITH_PUBLIC_NAMES:
                    names.learn(profile)
                items = list(timeline.rows(profile, PROFILE["windows"][arm], names))
            for item in items:
                row(scenario=scenario, machine=machine, arm=arm, **item)
            del profile
            if not any(item.get("found") for item in items):
                raise RuntimeError("no document is found in the profile")
        except Exception as error:  # noqa: BLE001
            failed.add(arm, error)
        finally:
            with contextlib.suppress(OSError):
                os.remove(path)


def told(error):
    """The first line of an error and where it was raised: no key and no address inside the browser leaves the machine."""
    first = (str(error).splitlines() or [""])[0]
    frames = ["%s:%d" % (Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)][-5:]
    return "%s at %s: %s" % (type(error).__name__, " ".join(frames), re.sub(r"tk1\.[\w.-]+|(chrome|resource)://\S+", "[cut]", first)[:200])


def middle(values):
    ordered = sorted(values)
    cut = len(ordered) // 4
    return statistics.fmean(ordered[cut:len(ordered) - cut])


def orders(names):
    """A Williams square, as ``tests/test_the_times_of_a_long_page_e2e.py``."""
    n = len(names)
    first = [0] + [(i + 1) // 2 if i % 2 else n - i // 2 for i in range(1, n)]
    rows = [[(place + shift) % n for place in first] for shift in range(n)]
    if n % 2:
        rows += [line[::-1] for line in rows]
    return [tuple(names[i] for i in line) for line in rows]


# --- the browsers --------------------------------------------------------------------------------------------------

class Own:
    """One browser of the package in a thread of its own: the sync client allows one per thread."""

    def __init__(self):
        self.todo, self.done = queue.Queue(), queue.Queue()
        self.launch = self.browser = None
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            job = self.todo.get()
            try:
                self.done.put((True, job()))
            except BaseException as error:  # noqa: BLE001
                self.done.put((False, error))

    def call(self, job):
        self.todo.put(job)
        ok, value = self.done.get(timeout=300)
        if ok:
            return value
        raise value

    def open(self, arm, **extra):
        from _window_origin import launch_case

        copies = Path(os.environ["VARIANTS_DIR"])
        os.environ["INVISIBLE_SEAL_FILE"] = str(copies / (COPY[arm] + ".seal.json"))  # read by the launch
        self.launch = launch_case(binary_of(COPY[arm]), CASE, **extra)
        self.browser = self.call(self.launch.__enter__)

    def close(self):
        if self.browser is not None:
            try:
                self.call(lambda: self.launch.__exit__(None, None, None))
            except Exception:  # noqa: BLE001  a browser that does not close must not take the rows with it
                pass


def binary_of(copy):
    return str(Path(os.environ["VARIANTS_DIR"]) / copy / ("firefox.exe" if WINDOWS else "firefox"))


def user_release(binary, extra):
    """A ``Release`` of ``third_load`` with a profile used once before; on Windows on a desktop of its own, as ours."""
    import third_load
    from _retail_reference import HIDDEN_PREFS, PROFILE_PREFS

    prefs = dict(PROFILE_PREFS)
    prefs.pop("marionette.port")
    prefs.update(third_load.USED)
    prefs.update(HIDDEN_PREFS)
    prefs.update(extra)

    class UserRelease(third_load.Release):
        desktop = None
        log = None

        def start(self, *args, waiting=True, log=True):
            if self.desktop is None:
                return super().start(*args, waiting=waiting, log=log)
            from _hidden_desktop import popen_on

            command = [self.binary, "-profile", self.profile, *args]
            if waiting:
                command.insert(1, "-wait-for-browser")
            process = popen_on(self.desktop.name, command, dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1"), self.log)
            self.processes.append(process)
            return process

    release = UserRelease(binary, prefs)
    if WINDOWS:
        from invisible_core import make_virtual_display

        release.desktop = make_virtual_display()
        release.desktop.start()
        release.log = tempfile.TemporaryFile()
    asyncio.run(third_load.warm_up(release, prefs))
    release.write(prefs)
    return release


def window_of(release, shape):
    """The window the release opens next: at the origin, with the outer size of the window of ours."""
    window = {"screenX": "0", "screenY": "0", "width": str(int(shape[0])), "height": str(int(shape[1])), "sizemode": "normal"}
    Path(release.profile, "xulstore.json").write_text(
        json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": window}}), encoding="utf-8")


#: variables of the display of a session are its own, never those of another browser
OWN_DISPLAY = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")


def of_the_package():
    """The preferences in ``user.js`` of the browser ``ours`` runs, and what its environment has more than ours: what the
    package gives the engine. Neither is ever printed."""
    import psutil

    under = os.path.normcase(os.path.realpath(Path(binary_of("ours")).parent)) + os.sep
    for process in psutil.process_iter(["exe", "cmdline"]):
        exe, line = process.info["exe"], process.info["cmdline"] or []
        if (exe and os.path.normcase(os.path.realpath(exe)).startswith(under) and "-contentproc" not in line
                and "-profile" in line[:-1]):
            text = Path(line[line.index("-profile") + 1], "user.js").read_text("utf-8")
            prefs = dict(json.loads("[%s]" % inner) for inner in re.findall(r"^user_pref\((.*)\);\r?$", text, re.M))
            variables = {name: value for name, value in process.environ().items()
                         if os.environ.get(name) != value and name not in OWN_DISPLAY}
            return prefs, variables
    raise RuntimeError("the browser of ours was not found")


@contextlib.contextmanager
def with_variables(variables):
    before = {name: os.environ.get(name) for name in variables}
    os.environ.update(variables)
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def on_the_command_line(address, shape):
    """The arguments that open ``address`` in a window of the outer size of ours; one argument each, as the client asks."""
    return ["--new-window=" + address, "--width=%d" % shape[0], "--height=%d" % shape[1], "--left=0", "--top=0"]


class Failed:
    """The arms that failed: one row each, and no more turns for them."""

    def __init__(self, scenario, machine):
        self.scenario, self.machine, self.arms = scenario, machine, set()

    def add(self, arm, error):
        self.arms.add(arm)
        if arm in UNPUBLISHED:
            lines = ["%s:%d" % (Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)]
            text = "%s at %s" % (type(error).__name__, " ".join(lines[-6:]))
        else:
            text = told(error)
        row(kind="error", scenario=self.scenario, machine=self.machine, arm=arm, error=text)


def take_turns(scenario, machine, visit, failed, pause, keep, summarise):
    """``visit(arm)`` for every arm in a Williams square, the fresh turns and then, after the rest, the others."""
    fresh, rest = (1, 1) if SMOKE else TURNS[scenario]
    square = orders(list(ARMS_OF[scenario]))
    turn = (machine - 1) % len(square)
    for phase, turns in (("fresh", fresh), ("rest", rest)):
        if phase == "rest":
            threading.Event().wait(2 if SMOKE else REST_S)
        for _ in range(turns):
            pause()
            for arm in square[turn % len(square)]:
                if arm in failed.arms:
                    continue
                try:
                    keep(phase, arm, visit(arm))
                except Exception as error:  # noqa: BLE001  one arm that fails leaves the others
                    failed.add(arm, error)
            turn += 1
        summarise(phase)


def arm_rows(scenario, machine, phase, reading, by_arm):
    for arm, values in by_arm.items():
        if values:
            row(kind="arm", scenario=scenario, machine=machine, phase=phase, arm=arm, reading=reading, n=len(values),
                middle=round(middle(values), 3))
            row(kind="raw", scenario=scenario, machine=machine, phase=phase, arm=arm, reading=reading,
                values=[round(v, 2) for v in values])


# --- F290: a frame of another site -------------------------------------------------------------------------------

def f290(scenario, machine, failed):
    import test_a_frame_of_another_site_starts_as_on_retail_e2e as case
    from _retail_reference import RetailSession, retail_executable
    from _window_origin import CASES, DEADLINE_S

    keep_site = scenario == "f290-warm"
    arms = ARMS_OF[scenario]
    driven, alone = tuple(a for a in arms if a in COPY), ("retail-user",)
    # Every arm reads the same bytes: the answer to the post is empty for the driven arms and the next address for the others.
    sent = b"body: JSON.stringify(e.data)});"
    assert case._PAGES["/top"].count(sent) == 1, "the page of the test changed"
    case._PAGES["/top"] = case._PAGES["/top"].replace(
        sent, b"body: JSON.stringify(e.data)}).then(r => r.text()).then(t => { if (t) location.href = t; });")

    class Onward(case._Handler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            visit = case.parse_qs(case.urlsplit(self.path).query)["visit"][0]
            self.server.times[visit] = json.loads(body)
            self.server.arrived.setdefault(visit, threading.Event()).set()
            try:
                address = self.server.onward.get(timeout=900)
            except queue.Empty:
                address = ""
            self._send("200 OK", address.encode("ascii"))

    class OnwardSite(case._Site):
        def __init__(self):
            case.LocalServer.__init__(self, ("0.0.0.0", 0), Onward)
            self.times, self.arrived, self.onward = {}, {}, queue.Queue()

    sites = {arm: OnwardSite() if arm in alone else case._Site() for arm in arms}
    for site in sites.values():
        threading.Thread(target=site.serve_forever, daemon=True).start()
    times = {phase: {arm: [] for arm in arms} for phase in ("fresh", "rest")}
    counter = [0]

    def address():
        counter[0] += 1
        return "127.0.0.2" if keep_site else "127.0.%d.%d" % (1 + counter[0] // 250, 1 + counter[0] % 250)

    def url_of(arm, name):
        return "http://127.0.0.1:%d/top?visit=%s&site=%s%s" % (
            sites[arm].server_port, name, address(), "&keep=1" if keep_site else "")

    def first(arm, started):
        arrived = sites[arm].arrived["u0"] = threading.Event()
        started(url_of(arm, "u0"))
        assert arrived.wait(90), "told no time after its start"

    own, releases, pages = {}, [], {}
    try:
        for arm in driven:
            try:
                own[arm] = Own()
                own[arm].open(arm)
                pages[arm] = own[arm].call(own[arm].browser.new_page)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        shape = own["ours"].call(lambda: pages["ours"].evaluate("[outerWidth, outerHeight]"))
        row(kind="note", scenario=scenario, machine=machine, outer=shape)
        for arm in alone:
            try:
                release = user_release(retail_executable(), {})
                releases.append(release)
                window_of(release, shape)
                first(arm, release.start)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        reference = RetailSession(retail_executable(), CASES[CASE][0], hidden=True)
        reference.warm = True
        with reference as session:
            session.set_window_size(tuple(shape))
            served = dict.fromkeys(arms, 0)

            def visit(arm):
                served[arm] += 1
                if arm in alone:
                    name = "u%d" % served[arm]
                    arrived = sites[arm].arrived[name] = threading.Event()
                    sites[arm].onward.put(url_of(arm, name))
                    assert arrived.wait(DEADLINE_S), "visit %s told no time" % name
                    return sites[arm].times[name]
                name = "%s-%d" % (arm, served[arm])
                if arm == "retail":
                    return sites[arm].visit(lambda url: session.call("content", "WebDriver:Navigate", {"url": url}),
                                            name, address(), keep_site)
                where = address()
                return own[arm].call(lambda: sites[arm].visit(pages[arm].goto, name, where, keep_site))

            def keep(phase, arm, got):
                times[phase][arm].append(got)

            def pause():
                if not keep_site:
                    threading.Event().wait(case.PAUSE_MS / 1000)

            take_turns(scenario, machine, visit, failed, pause, keep,
                       lambda phase: arm_rows(scenario, machine, phase, "ms", times[phase]))
    finally:
        for arm in alone:
            sites[arm].onward.put("")
        for release in releases:
            release.remove()
        for browser in own.values():
            browser.close()
        for site in sites.values():
            site.shutdown()
            site.server_close()
    return [arm for arm in arms if not times["rest"][arm]]


# --- F372 and F460: a long page in another language ---------------------------------------------------------------

def profiles_of(folder):
    """The ``-profile`` folders of the running engine processes whose executable is under ``folder``."""
    import psutil

    under = os.path.normcase(os.path.realpath(folder)) + os.sep
    found = set()
    for process in psutil.process_iter(["exe", "cmdline"]):
        exe, command = process.info["exe"], process.info["cmdline"]
        if exe and command and "-profile" in command[:-1] and os.path.normcase(os.path.realpath(exe)).startswith(under):
            found.add(command[command.index("-profile") + 1])
    return found


def attached(profile):
    """A Marionette session on a browser that is already running, and the driver the test has for retail."""
    import webfont_probe
    from _retail_reference import RetailDriver, RetailSession

    session = RetailSession.__new__(RetailSession)
    session._marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port(Path(profile), timeout=120))
    session._context = None
    session._marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
    return RetailDriver(session)


def pid_of(session):
    return json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": PID_JS, "args": []})["value"])


def unlike(changes):
    """The turns in which the arms do not agree on "the process changed after the answer": ``changes`` is
    {turn: {arm: True or False}}."""
    return sorted(turn for turn, by_arm in changes.items() if len(set(by_arm.values())) > 1)


def process_rows(scenario, machine, changes):
    """One row per arm and one for the check. True when some turn differs."""
    arms = sorted({arm for by_arm in changes.values() for arm in by_arm})
    for arm in arms:
        seen = [by_arm[arm] for by_arm in changes.values() if arm in by_arm]
        row(kind="process", scenario=scenario, machine=machine, arm=arm, changed=sum(seen), n=len(seen))
    differ = unlike(changes)
    row(kind="check", scenario=scenario, machine=machine, turns=len(changes), differ=len(differ),
        first=[["%s-%d" % turn, changes[turn]] for turn in differ[:3]])
    return bool(differ)


def long_page(scenario, machine, failed):
    import _marionette
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case
    from _hundred_scripts import PAGE_SIZE, SETTLE_S, size_as_page
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
    from _stock_twin import PRODUCT_FOCUS_PREFS, RETAIL_FOCUS_PREFS
    from _waits import wait_until
    from _window_origin import CASES, DEADLINE_S
    from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import _fresh_page

    arms = ARMS_OF[scenario]
    same_page = scenario in ("long-same", "long-profile", "hot-same", "hot-profile")
    #: ms between the window and the goto of the arm
    delays = {arm: 0 if arm in ("ours-client", "retail-0s") else int(SETTLE_S * 1000) for arm in arms}
    sites = {arm: case._Site(HOT) if scenario.startswith("hot-") else case._Site() for arm in arms}
    times = {phase: {reading: {arm: [] for arm in arms} for reading in LONG_READINGS} for phase in ("fresh", "rest")}
    sizes, changes = {}, {}
    own, sessions, drivers = {}, {}, {}
    for site in sites.values():
        site.__enter__()

    def ready(page):
        wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))

    def launch(arm, persistent, extra_args=()):
        folder = Path(os.environ["VARIANTS_DIR"]) / COPY[arm]
        before = profiles_of(folder)
        extra = _marionette.launch(PRODUCT_FOCUS_PREFS)
        extra["extra_args"] += list(extra_args)
        if persistent:
            extra["profile_dir"] = tempfile.mkdtemp(prefix="e2-profile-")
        own[arm] = Own()
        with with_variables(profiled() if PROFILE else {}):
            own[arm].open(arm, **extra)
        if persistent:
            return extra["profile_dir"]
        if not extra_args:                  # no window at start-up: Marionette answers once there is one
            page = own[arm].call(lambda: own[arm].browser.new_context().new_page())
            drivers[arm] = PlaywrightDriver(page, None)
        wait_until(lambda: profiles_of(folder) - before, 60, lambda: threading.Event().wait(0.2))
        new = profiles_of(folder) - before
        assert len(new) == 1, "%d new profiles" % len(new)
        return new.pop()

    def release(arm, binary, package=None):
        prefs, variables = package or ({}, {})
        reference = RetailSession(binary, CASES[CASE][0], prefs=dict(RETAIL_FOCUS_PREFS, **prefs), hidden=True)
        with with_variables(variables):
            reference.__enter__()
        sessions[arm] = reference
        drivers[arm] = RetailDriver(reference)

    def client_visit(arm):
        def steps():                        # in the thread of the client of this arm
            with _fresh_page(drivers[arm]) as page:
                session, first = marionettes[arm].session, None
                if delays[arm]:
                    first = pid_of(session)
                    page.wait_for_timeout(delays[arm])
                page.goto(sites[arm].url("/page"))
                page.move(960, 540)
                ready(page)
                after = None if first is None else pid_of(session)
                return page.eval(case.READ_JS)["times"], page.eval(PAGE_SIZE), None if first is None else after != first

        return own[arm].call(steps)

    def marionette_visit(arm, size):
        driver = drivers[arm] if arm in sessions else marionettes[arm]
        session = driver.session
        with case._new_window(driver) as page:
            size_as_page(page, size)
            first = None
            if delays[arm]:
                if not same_page:
                    first = pid_of(session)
                page.wait_for_timeout(delays[arm])
            if same_page:
                page.goto(sites[arm].url("/page"))
                ready(page)
                first = pid_of(session)
            asked = time.time() * 1000
            page.goto(sites[arm].url("/page"))
            ready(page)
            read = time.time() * 1000
            after = None if first is None else pid_of(session)
            readings = page.eval(case.READ_JS)["times"]
            if PROFILE:
                timing = page.eval(TIMING_JS)
                PROFILE["windows"][arm].append((asked, read, pid_of(session), timing))
            return readings, page.eval(PAGE_SIZE), None if first is None else after != first

    marionettes, size, shape, red = {}, None, None, False
    try:
        if PROFILE:
            PROFILE["windows"] = {arm: [] for arm in arms}
        for arm in arms:                    # the first arm of ours gives the size every window is sized to
            if arm not in ("ours", "ours-keep", "ours-defer", "ours-all", "ours-client", "ours-client-2s"):
                continue
            try:
                persistent = arm in ("ours", "ours-keep", "ours-defer", "ours-all")
                profile = launch(arm, persistent)
                # NewSession is answered only once a window exists, and the engine starts with none (-silent). The first
                # window stays open, as the one Mozilla's release holds: the session asks NewWindow from it.
                page = own[arm].call(own[arm].browser.new_page) if persistent else drivers[arm].page
                marionettes[arm] = attached(profile)
                if size is None:
                    size = own[arm].call(lambda: page.evaluate("[innerWidth, innerHeight]"))
                    shape = own[arm].call(lambda: page.evaluate("[outerWidth, outerHeight]"))
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        row(kind="note", scenario=scenario, machine=machine, size=size, outer=shape)
        package = None
        if "engine-prefs" in arms:
            try:
                package = of_the_package()      # read while the browser of ours is the only one of its copy
                row(kind="note", scenario=scenario, machine=machine, preferences=len(package[0]), variables=len(package[1]))
            except Exception as error:  # noqa: BLE001
                failed.add("engine-prefs", error)
        for arm in arms:
            try:
                if arm in failed.arms:
                    continue
                if arm in ("ours-bare", "ours-unattached") or arm.startswith("bare-"):
                    marionettes[arm] = attached(launch(arm, False, on_the_command_line("about:blank", shape)))
                elif arm == "engine":
                    release(arm, binary_of("ours"))
                elif arm == "engine-prefs":
                    release(arm, binary_of("ours"), package)
                elif arm.startswith("retail"):
                    release(arm, retail_executable(), ({}, profiled()) if PROFILE else None)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        served = dict.fromkeys(arms, 0)

        def visit(arm):
            served[arm] += 1
            if arm.startswith("ours-client"):
                return client_visit(arm)
            return marionette_visit(arm, size)

        def keep(phase, arm, got):
            times_of, sizes[arm], changed = got
            times_of["after_dcl"] = times_of["load"] - times_of["dom_content_loaded"]
            for reading in LONG_READINGS:
                times[phase][reading][arm].append(times_of[reading])
            if changed is not None:
                changes.setdefault((phase, len(times[phase]["load"][arm])), {})[arm] = changed

        def summarise(phase):
            for reading in LONG_READINGS:
                arm_rows(scenario, machine, phase, reading, times[phase][reading])

        take_turns(scenario, machine, visit, failed, lambda: None, keep, summarise)
        row(kind="note", scenario=scenario, machine=machine, inner=sizes, served=served)
        red = process_rows(scenario, machine, changes)
        if PROFILE:
            dump_profiles(scenario, machine, dict({arm: drivers[arm] for arm in sessions}, **marionettes), failed)
    finally:
        for driver in marionettes.values():
            driver.session._marionette.close()
        for reference in sessions.values():
            try:
                reference.__exit__(None, None, None)
            except Exception as error:  # noqa: BLE001
                row(kind="error", scenario=scenario, machine=machine, arm="close", error=type(error).__name__)
        for browser in own.values():
            browser.close()
        for site in sites.values():
            site.__exit__(None, None, None)
    if PROFILE:
        profile_report(scenario, machine, arms, failed)
    if red:
        RED.append("process")
    return [arm for arm in arms if not times["rest"]["load"][arm]]


# --- the table ----------------------------------------------------------------------------------------------------

#: part of the time -> the two arms whose difference it is
PARTS = (
    ("debuggees kept: gain", "ours-keep", "ours"),
    ("agents after DOMContentLoaded: gain", "ours-defer", "ours"),
    ("both: gain", "ours-all", "ours"),
    ("page actors, agents and client", "ours", "ours-bare"),
    ("the same with both", "ours-all", "ours-bare"),
    ("package without actors - retail", "ours-bare", "retail"),
    ("TOTAL ours - retail", "ours", "retail"),
    ("TOTAL ours-all - retail", "ours-all", "retail"),
)


def report(folder):
    cells, others = {}, []
    for path in sorted(Path(folder).rglob("probe.log")):
        for line in path.read_text("utf-8", "replace").splitlines():
            if not line.startswith("TRIAL "):
                continue
            item = json.loads(line[6:])
            if "scenario" not in item:
                continue
            if item["kind"] == "arm":
                key = (item["scenario"], item["reading"], item["phase"], item["leg"])
                cells.setdefault(key, {}).setdefault(item["machine"], {})[item["arm"]] = item["middle"]
            elif item["kind"] in ("error", "note", "process", "check", "coverage", "profile", "handler", "self"):
                others.append(item)
    for key, machines in sorted(cells.items()):
        print("== %s %s %s %s" % key)
        arms = {arm: [m[arm] for m in machines.values() if arm in m] for arm in ARMS_OF[key[0]]}
        print("   ms, mean of the machines: " + ", ".join("%s %.2f" % (arm, statistics.fmean(v)) for arm, v in arms.items() if v))
        for name, a, b in PARTS:
            pairs = [m[a] - m[b] for m in machines.values() if a in m and b in m]
            if pairs:
                print("   PART %-42s %+8.2f ms  (%s - %s; machines %s)" % (
                    name, statistics.fmean(pairs), a, b, ", ".join("%+.2f" % v for v in pairs)))
    for item in others:
        print(item["kind"], json.dumps(item, separators=(",", ":"))[:600])


SCENARIOS = {"f290-new": f290, "f290-warm": f290, "long-new": long_page, "long-same": long_page, "long-new-settled": long_page, "long-profile": long_page,
             "hot-same": long_page, "hot-profile": long_page}
#: what made the run red besides an arm with no reading
RED = []


def main():
    global SMOKE, PROFILE
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--machine", type=int, default=1)
    parser.add_argument("--report", default="")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.report:
        report(args.report)
        return
    SMOKE = args.smoke
    if args.scenario in ("long-profile", "hot-profile"):
        PROFILE = {"folder": tempfile.mkdtemp(prefix="e1-profile-"), "windows": {}}
        from invisible_core import environment

        # the package keeps the MOZ_ variables of the machine out of the engine's environment: those of the measure pass
        environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(profiled())
    failed = Failed(args.scenario, args.machine)
    try:
        without = SCENARIOS[args.scenario](args.scenario, args.machine, failed)
    except BaseException as error:  # noqa: BLE001
        row(kind="error", scenario=args.scenario, machine=args.machine, arm="all", error=type(error).__name__)
        without = ["all"]
    row(kind="note", scenario=args.scenario, machine=args.machine, arms_without_a_number=without, arms_failed=sorted(failed.arms), red=RED)
    sys.stdout.flush()
    os._exit(1 if without or failed.arms or RED else 0)


if __name__ == "__main__":
    main()
