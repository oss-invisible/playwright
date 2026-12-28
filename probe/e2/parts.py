"""Probe: where do the milliseconds go in a frame of another site (F290) and in the load of a long page (F372, F460)?

A measurement, not a test, never merged. The pages and the servers are those of the tests of the package (``tests/`` at the
commit the job checks out). Every arm takes parts of the engine's JavaScript away; all arms of a machine run at once and
take turns, so the differences are paired.

Arms
  ours            the package with the engine under test, unchanged.
  ours-<copy>     the same with a copy of probe/e2/variants.py: the calls its edits name do nothing.
                  A copy whose pages no client can drive (``variants.PAGELESS``) gets its first address on its command
                  line, and the page takes every next step from the answer to its own post.
  engine-user     the unchanged copy started as retail-user: no client at all.
  retail-user     Mozilla's release, a profile used once before, the address on the command line while it was closed,
                  nobody driving it.
  retail          Mozilla's release driven by its Marionette, as the test drives it.

Phases: ``fresh`` right after the start of the browsers, ``rest`` after REST_S seconds in which every browser stood still.

Rows: ``TRIAL {json}``, numbers and names of arms only. Times in ms. The run ends red when an arm gave no reading.
``--smoke``: two loads per arm, to see that every arm works; its numbers are not a measure.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import queue
import re
import statistics
import sys
import tempfile
import threading
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRAPPER = Path(os.environ.get("WRAPPER_DIR") or "wrapper").resolve()
sys.path[:0] = [str(WRAPPER / "tests"), str(WRAPPER / "scripts"), str(HERE.parent / "e3"), str(HERE)]

import variants  # noqa: E402

WINDOWS = sys.platform == "win32"
LEG = "win" if WINDOWS else "linux"
CASE = "1920x1080-dpr1.0"
#: arm of the package -> the copy it runs
COPY = {("ours" if name == "ours" else "ours-" + name): name for name in variants.VARIANTS}
PAGELESS = tuple(arm for arm, copy in COPY.items() if copy in variants.PAGELESS)
DRIVEN = tuple(arm for arm in COPY if arm not in PAGELESS)
#: arms whose edits are not published: an error of theirs may quote them, so only its type leaves the machine
UNPUBLISHED = tuple(arm for arm, copy in COPY.items() if variants.VARIANTS[copy] == variants.PRIVATE)
SELF = PAGELESS + ("engine-user", "retail-user")        # driven by their own page
ARMS = DRIVEN + SELF + ("retail",)
#: Turns of each phase: (fresh, rest).
TURNS = {"f290-new": (24, 64), "f290-warm": (64, 256), "long-new": (8, 24), "long-same": (8, 24)}
REST_S = 30
#: arms a scenario runs without: the frame scenarios take the first change alone, and with the second one the frame of
#: another site never told its time (run 52328032586, 4 of 4 jobs)
LEFT_OUT = {"f290-new": ("ours-p12",), "f290-warm": ("ours-p12",)}
SMOKE = False
LONG_READINGS = ("dom_content_loaded", "load", "longest_gap")


def row(**values):
    values["leg"] = LEG
    print("TRIAL " + json.dumps(values, separators=(",", ":")), flush=True)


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


def on_the_command_line(address, shape):
    """The arguments that open ``address`` in a window of the outer size of ours; one argument each, as the client asks."""
    return ["--new-window=" + address, "--width=%d" % shape[0], "--height=%d" % shape[1], "--left=0", "--top=0"]


class Failed:
    """The arms that failed: one row each, and no more turns for them."""

    def __init__(self, scenario, machine):
        self.scenario, self.machine, self.arms = scenario, machine, set()

    def add(self, arm, error):
        self.arms.add(arm)
        row(kind="error", scenario=self.scenario, machine=self.machine, arm=arm,
            error=type(error).__name__ if arm in UNPUBLISHED else told(error))


def take_turns(scenario, machine, visit, failed, pause, times, keep, summarise):
    """``visit(arm)`` for every arm in a Williams square, the fresh turns and then, after the rest, the others."""
    fresh, rest = (1, 1) if SMOKE else TURNS[scenario]
    square = orders(list(ARMS))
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

    sites = {arm: OnwardSite() if arm in SELF else case._Site() for arm in ARMS}
    for site in sites.values():
        threading.Thread(target=site.serve_forever, daemon=True).start()
    times = {phase: {arm: [] for arm in ARMS} for phase in ("fresh", "rest")}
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
        for arm in DRIVEN:
            try:
                own[arm] = Own()
                own[arm].open(arm)
                pages[arm] = own[arm].call(own[arm].browser.new_page)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        shape = own["ours"].call(lambda: pages["ours"].evaluate("[outerWidth, outerHeight]"))
        row(kind="note", scenario=scenario, machine=machine, outer=shape)
        for arm in PAGELESS:
            try:
                own[arm] = Own()
                first(arm, lambda url, arm=arm: own[arm].open(arm, extra_args=on_the_command_line(url, shape)))
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        for arm, binary in (("engine-user", binary_of("ours")), ("retail-user", retail_executable())):
            try:
                release = user_release(binary, {})
                releases.append(release)
                window_of(release, shape)
                first(arm, release.start)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        reference = RetailSession(retail_executable(), CASES[CASE][0], hidden=True)
        reference.warm = True
        with reference as session:
            session.set_window_size(tuple(shape))
            served = dict.fromkeys(ARMS, 0)

            def visit(arm):
                served[arm] += 1
                if arm in SELF:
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

            take_turns(scenario, machine, visit, failed, pause, times, keep,
                       lambda phase: arm_rows(scenario, machine, phase, "ms", times[phase]))
    finally:
        for arm in SELF:
            if isinstance(sites[arm], OnwardSite):
                sites[arm].onward.put("")
        for release in releases:
            release.remove()
        for browser in own.values():
            browser.close()
        for site in sites.values():
            site.shutdown()
            site.server_close()
    return [arm for arm in ARMS if not times["rest"][arm]]


# --- F372 and F460: a long page in another language ---------------------------------------------------------------

#: What the page tells by itself, 2.1 s after its load: the times of ``READ_JS`` of the test. Before the script of the test, in every arm.
REPORTER = """<script>addEventListener('load', () => setTimeout(() => {
  const n = performance.getEntriesByType('navigation')[0], p = window.probe;
  fetch('/report', {method: 'POST', body: JSON.stringify({dom_content_loaded: n.domContentLoadedEventEnd - n.responseEnd,
    load: n.loadEventEnd - n.responseEnd, longest_gap: p.gap, inner: [innerWidth, innerHeight], shown: document.visibilityState})})
  .then(r => r.text()).then(t => {
    if (t === 'again') location.href = location.href;
    else if (t === 'close') close();
    else if (t === 'next') { open(location.href, '_blank', 'noopener'); close(); }
  });
}, 2100));</script>"""
#: What an arm that opens its next window itself needs.
OPENS_ITSELF = {"dom.disable_open_during_load": False, "browser.link.open_newwindow": 2, "dom.allow_scripts_to_close_windows": True}


def long_page(scenario, machine, failed):
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
    from _stock_twin import RETAIL_FOCUS_PREFS
    from _window_origin import CASES

    same_page = scenario == "long-same"

    def reporting(site, arm):
        site.reports, site.answers = queue.Queue(), queue.Queue()

        def do_POST(handler):
            body = handler.rfile.read(int(handler.headers.get("Content-Length", 0)))
            answer = ""
            if arm in SELF:  # the page waits for its next step
                site.reports.put(json.loads(body))
                try:
                    answer = site.answers.get(timeout=900)
                except queue.Empty:
                    pass
            data = answer.encode("ascii")
            handler.send_response(200)
            handler.send_header("Content-Type", "text/plain")
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data)

        site._handler = type("Reporting", (site._handler,), {"do_POST": do_POST})
        return site

    sites = {arm: reporting(case._Site(REPORTER), arm) for arm in ARMS}
    times = {phase: {reading: {arm: [] for arm in ARMS} for reading in LONG_READINGS} for phase in ("fresh", "rest")}
    sizes, shown = {}, {}
    for site in sites.values():
        site.__enter__()
    own, releases, drivers = {}, {}, {}

    def report_of(arm):
        told_by_page = sites[arm].reports.get(timeout=90)
        sizes[arm] = told_by_page["inner"]
        shown.setdefault(arm, {}).setdefault(told_by_page["shown"], 0)
        shown[arm][told_by_page["shown"]] += 1
        return told_by_page

    try:
        for arm in DRIVEN:
            try:
                own[arm] = Own()
                own[arm].open(arm)

                def base(arm=arm):
                    page = own[arm].browser.new_context().new_page()
                    drivers[arm] = PlaywrightDriver(page, None)
                    return page

                page = own[arm].call(base)
                if arm == "ours":
                    shape = own[arm].call(lambda: page.evaluate("[outerWidth, outerHeight]"))
                got = own[arm].call(lambda arm=arm: case._load(sites[arm], drivers[arm], False, False))
                sizes[arm] = got["inner"]
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        size = sizes["ours"]
        for arm in PAGELESS:
            try:
                own[arm] = Own()
                own[arm].open(arm, extra_args=on_the_command_line(sites[arm].url("/page"), shape), extra_prefs=OPENS_ITSELF)
                report_of(arm)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        for arm, binary in (("engine-user", binary_of("ours")), ("retail-user", retail_executable())):
            try:
                releases[arm] = user_release(binary, {"dom.allow_scripts_to_close_windows": True})
                window_of(releases[arm], shape)
                sites[arm].answers.put("")          # the first window stays open
                releases[arm].start(sites[arm].url("/page"))
                report_of(arm)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        reference = RetailSession(retail_executable(), CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS, hidden=True)
        reference.warm = True
        with reference as session:
            retail = RetailDriver(session)
            got = case._load(sites["retail"], retail, False, False, size)
            sizes["retail"] = got["inner"]

            def visit(arm):
                if arm in releases:
                    while not sites[arm].reports.empty():
                        sites[arm].reports.get_nowait()
                    for answer in (("again", "close") if same_page else ("close",)):
                        sites[arm].answers.put(answer)
                    releases[arm].start("-new-window", sites[arm].url("/page"), waiting=False, log=False)
                    for _ in range(2 if same_page else 1):
                        told_by_page = report_of(arm)
                    threading.Event().wait(0.5)     # the window closes itself after the answer
                    return told_by_page
                if arm in PAGELESS:                 # its page is waiting for the answer
                    sites[arm].answers.put("again" if same_page else "next")
                    told_by_page = report_of(arm)
                    threading.Event().wait(0.5)
                    return told_by_page
                if arm == "retail":
                    got = case._load(sites[arm], retail, same_page, False, size)
                else:
                    got = own[arm].call(lambda: case._load(sites[arm], drivers[arm], same_page, False))
                sizes[arm] = got["inner"]
                return got["times"]

            def keep(phase, arm, got):
                for reading in LONG_READINGS:
                    times[phase][reading][arm].append(got[reading])

            def summarise(phase):
                for reading in LONG_READINGS:
                    arm_rows(scenario, machine, phase, reading, times[phase][reading])

            take_turns(scenario, machine, visit, failed, lambda: None, times, keep, summarise)
            row(kind="note", scenario=scenario, machine=machine, inner=sizes, shown=shown)
    finally:
        for arm in SELF:
            sites[arm].answers.put("")
        for release in releases.values():
            release.remove()
        for browser in own.values():
            browser.close()
        for site in sites.values():
            site.__exit__(None, None, None)
    return [arm for arm in ARMS if not times["rest"]["load"][arm]]


# --- the table ----------------------------------------------------------------------------------------------------

#: part of the time -> the two arms whose difference it is
PARTS = (
    ("P1 taken away", "ours", "ours-p1"),
    ("P1 and P2 taken away", "ours", "ours-p12"),
    ("P2 on top of P1", "ours-p1", "ours-p12"),
    ("proxy filter and network tap", "ours", "ours-neither"),
    ("actors in the page process", "ours-neither", "ours-noactors"),
    ("P1 and P2 against no actors at all", "ours-p12", "ours-noactors"),
    ("binary, against retail", "engine-user", "retail-user"),
    ("TOTAL ours - retail opened from a link", "ours", "retail-user"),
    ("TOTAL P1 - retail opened from a link", "ours-p1", "retail-user"),
    ("TOTAL P1+P2 - retail opened from a link", "ours-p12", "retail-user"),
    ("TOTAL ours - retail of the test", "ours", "retail"),
    ("TOTAL P1 - retail of the test", "ours-p1", "retail"),
    ("TOTAL P1+P2 - retail of the test", "ours-p12", "retail"),
)


def parts_of():
    named = {arm for _, a, b in PARTS for arm in (a, b)}
    return PARTS + tuple(("copy " + COPY[arm], "ours", arm) for arm in DRIVEN + PAGELESS if arm not in named)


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
            elif item["kind"] in ("error", "note"):
                others.append(item)
    for key, machines in sorted(cells.items()):
        print("== %s %s %s %s" % key)
        arms = {arm: [m[arm] for m in machines.values() if arm in m] for arm in ARMS}
        print("   ms, mean of the machines: " + ", ".join("%s %.2f" % (arm, statistics.fmean(v)) for arm, v in arms.items() if v))
        for name, a, b in parts_of():
            pairs = [m[a] - m[b] for m in machines.values() if a in m and b in m]
            if pairs:
                print("   PART %-40s %+8.2f ms  (%s - %s; machines %s)" % (
                    name, statistics.fmean(pairs), a, b, ", ".join("%+.2f" % v for v in pairs)))
    for item in others:
        print(item["kind"], json.dumps(item, separators=(",", ":"))[:600])


SCENARIOS = {"f290-new": f290, "f290-warm": f290, "long-new": long_page, "long-same": long_page}


def main():
    global SMOKE, DRIVEN, ARMS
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
    left_out = LEFT_OUT.get(args.scenario, ())
    DRIVEN = tuple(arm for arm in DRIVEN if arm not in left_out)
    ARMS = tuple(arm for arm in ARMS if arm not in left_out)
    failed = Failed(args.scenario, args.machine)
    try:
        without = SCENARIOS[args.scenario](args.scenario, args.machine, failed)
    except BaseException as error:  # noqa: BLE001
        row(kind="error", scenario=args.scenario, machine=args.machine, arm="all", error=type(error).__name__)
        without = ["all"]
    row(kind="note", scenario=args.scenario, machine=args.machine, arms_without_a_number=without, arms_failed=sorted(failed.arms))
    sys.stdout.flush()
    os._exit(1 if without or failed.arms else 0)


if __name__ == "__main__":
    main()
