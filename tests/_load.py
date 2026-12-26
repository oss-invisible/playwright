"""The bench for the errors that only come with many browsers, many pages or a long session: the actions of a person, repeated a counted number of
times, and what the browser and its client still hold afterwards.

The unit of measure is the action, never an hour. The verdict of a long session is "what stock Playwright with its own Firefox holds, in the same job":
each side runs twice, in turns (stock, ours, stock, ours), and the growth per action of ours over that of stock may not reach a fixed limit per
count (the rule is in ``judge``). A session over a limit is measured a second round and judged on both (``judge_in_rounds``).

Temporary files are counted twice. While a browser is open, the files under the profile folder of a running Firefox are its own working files (cache
entries, security lists) and are left out, on both sides alike. Once the whole side is closed, every temporary file it left is counted
(``temp_files_left``), the profile folders included.

A side is the whole tree below this process plus the process itself: the stock client has a driver process of its own, ours runs in this process, so
"files, threads and processes held by the client" is only comparable as the whole tree. The browser's own processes are also counted apart.
"""
from __future__ import annotations

import contextlib
import functools
import gc
import http.server
import json
import os
import re
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter
from typing import Any, Callable, Dict, Iterator, List, Tuple

import psutil
from invisible_core import _engine_env

from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, stock_client
from _waits import open_by_key

#: Seconds a whole side may run before the bench calls it stuck. A guard: it decides no outcome of a healthy run.
GUARD_S = 900.0
#: The longest a reaper is waited for before a count (its own grace and timeout are a few seconds).
REAPER_S = 60.0
#: Seconds a person gives one action of a page: the client's own default.
USER_S = 30.0
#: The guard of one action while many pages act at once: only a stuck one reaches it, and it decides no outcome of a healthy run.
ACTION_GUARD_S = 120.0
#: The actions of one page of the load on one loop, in their order.
ACTIONS = ("first goto", "second goto", "selector", "download", "popup")
SIDES = ("stock", "ours", "stock", "ours")
#: What ours may not reach over stock, per action (``judge``).
COUNT_LIMIT = 0.5
MEMORY_LIMIT = 1024 * 1024
#: The folder, below the client's per-process directory, where Firefox's crash reporter keeps its own state on Linux (its ``config-home`` is
#: that directory, ``invisible_core/_engine_env.py``): written once per client process whatever the number of actions, removed with the
#: directory when the process ends. Stock's Firefox writes the same files under the home folder, which is not counted.
CRASH_REPORTER_STATE = os.path.join("config-home", "mozilla", "firefox", "Crash Reports", "glean") + os.sep

PAGE = b"""<!doctype html><title>p</title><img src="/img.svg"><a id="open" href="/popup" target="_blank">open</a>
<a id="dl" href="/file">file</a><script>fetch('/data').then(r => r.text()).then(t => document.body.dataset.data = t)</script>"""


class _Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        headers = {"Cache-Control": "no-store"}
        if path == "/img.svg":
            body, kind = b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>', "image/svg+xml"
        elif path == "/data":
            body, kind = b"x" * 4096, "text/plain"
        elif path == "/file":
            body, kind = b"y" * 65536, "application/octet-stream"
            headers["Content-Disposition"] = 'attachment; filename="f.bin"'
        elif path == "/popup":
            body, kind = b"<!doctype html><title>popup</title>popup", "text/html"
        else:
            body, kind = PAGE, "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


class Site:
    """The local site of the bench, on a thread of its own."""

    def __enter__(self) -> str:
        self._server = LocalServer(("127.0.0.1", 0), _Site)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return "http://127.0.0.1:%d" % self._server.server_address[1]

    def __exit__(self, *exc: Any) -> None:
        self._server.shutdown()
        self._server.server_close()


_LISTEN = ("() => { window.seen = []; for (const type of ['mousemove', 'mousedown', 'mouseup', 'click'])"
           " addEventListener(type, () => window.seen.push(type + ' ' + Math.round(performance.now())), true); }")
_RECEIVED = ("() => ({seen: window.seen, at: Math.round(performance.now()), shown: document.visibilityState,"
             " focus: document.hasFocus()})")


def visit(page: Any, base: str, downloads_to: str = "") -> None:
    """One visit of a person: a page with its resources, the same through an interception, a download, a popup.

    THE POPUP IS LAST. When it closes, its opener is brought back to the front, and Firefox before 162 can then leave that page without painting for up to 30 s under load
    (bug 2093688, a defect of stock Firefox: the engine takes the fix with the port). A click waits for a frame, so nothing is clicked there after a popup.

    ``downloads_to``: the folder a client of a served browser saves its download in (it has no path of the server's file)."""
    page.goto(base + "/")
    page.route("**/again*", lambda route: route.continue_())
    page.goto(base + "/again")
    page.wait_for_selector("body[data-data]")
    page.evaluate(_LISTEN)
    with page.expect_download() as download:
        try:
            page.click("#dl")
        except Exception as error:
            # Late or lost: what the page had received when the click gave up, and ten seconds after.
            then = page.evaluate(_RECEIVED)
            with contextlib.suppress(Exception):
                page.wait_for_function("() => window.seen.some(one => one.startsWith('click '))", timeout=30000)
            raise AssertionError("%s; the page had %s; once it had the click or thirty seconds had passed %s" % (error, then, page.evaluate(_RECEIVED))) from error
    if downloads_to:
        saved = os.path.join(downloads_to, "f-%s.bin" % uuid.uuid4().hex)
        download.value.save_as(saved)
    else:
        saved = download.value.path()
    assert os.path.getsize(saved) == 65536
    with page.expect_popup() as popup:
        open_by_key(page, "#open")
    popup.value.wait_for_load_state()
    popup.value.close()


def context_cycle(browser: Any, base: str) -> None:
    context = browser.new_context()
    try:
        visit(context.new_page(), base)
    finally:
        context.close()


def _of(process: psutil.Process) -> Dict[str, int]:
    out = {"memory": 0, "handles": 0, "threads": 0, "processes": 0}
    try:
        with process.oneshot():
            out["memory"] = process.memory_full_info().uss
            out["handles"] = process.num_handles() if os.name == "nt" else process.num_fds()
            out["threads"] = process.num_threads()
            out["processes"] = 1
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        pass
    return out


def _temp_names() -> List[str]:
    found = [os.path.join(root, name) for root, _dirs, files in os.walk(tempfile.gettempdir(), onerror=lambda error: None) for name in files]
    return [path for path in found if CRASH_REPORTER_STATE not in path]


def _real(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _profile_of(process: psutil.Process) -> str:
    """The profile folder a Firefox process was started with, or "" (its content processes name none: the browser's own does)."""
    try:
        argv = process.cmdline()
    except psutil.Error:
        return ""
    for flag, value in zip(argv, argv[1:]):
        if flag == "-profile":
            return _real(value)
    return ""


def _type_of(process: psutil.Process, name: str) -> Tuple[bool, str]:
    """Whether the process is Firefox's, and its kind. A child of Firefox is known by ``-contentproc`` in its command line, not by its name
    (Linux names them "Web Content", "Isolated Web Co"); the last word of that line is its type (``tab`` is a content process)."""
    try:
        argv = process.cmdline()
    except psutil.Error:
        argv = []
    if "-contentproc" in argv:
        return True, "firefox %s" % argv[-1]
    return "firefox" in name, name


def _temp_names_outside(profiles: List[str]) -> List[str]:
    folders = tuple(profile + os.sep for profile in profiles)
    if not folders:
        return _temp_names()
    # The temporary folder is resolved once: it may be spelled short (RUNNER~1) where the command line spells it long.
    top = tempfile.gettempdir()
    real = _real(top)
    return [path for path in _temp_names() if not os.path.normcase(os.path.join(real, os.path.relpath(path, top))).startswith(folders)]


def _open_fds(process: psutil.Process) -> List[str]:
    """What each descriptor of a process points at, where the system says it (Linux): the name of a leaked one is the first fact of its cause."""
    folder = "/proc/%d/fd" % process.pid
    try:
        name, numbers = process.name(), os.listdir(folder)
    except (OSError, psutil.Error):
        return []
    out = []
    for fd in numbers:
        # One by one: the descriptor of this very listing is gone by now, and must not take the others with it.
        try:
            out.append("fd %s %s" % (name, os.readlink(os.path.join(folder, fd))))
        except OSError:
            pass
    return out


def _wait_for_the_reapers() -> None:
    """What follows the close of our browser runs on threads of its own (the core's reaper: the tree, then the session's folders), so
    a count taken before they end counts the last session as held. Waited on the threads, never a fixed time."""
    for thread in threading.enumerate():
        if thread.name.startswith("invisible-reaper"):
            thread.join(REAPER_S)


def _launch_objects_alive() -> List[str]:
    """The launch's objects still alive in this process, each with what refers to it: one kept alive keeps its pipes and handles."""
    alive = [o for o in gc.get_objects() if type(o).__name__ in ("Popen", "Connection") and type(o).__module__.startswith(("subprocess", "invisible_core"))]
    out = []
    for found in alive:
        referrers = sorted({type(r).__name__ for r in gc.get_referrers(found) if r is not alive and r is not sys._getframe()})
        out.append("alive %s referred to by %s" % (type(found).__name__, ",".join(referrers) or "nothing"))
    return out


def sample() -> Dict[str, Any]:
    """What this process and everything below it holds now: ``all_*`` for the whole tree, ``browser_*`` for the processes of Firefox. ``names``
    are the temporary files and (on Linux) the targets of the open descriptors."""
    _wait_for_the_reapers()
    gc.collect()
    me = psutil.Process()
    out: Dict[str, Any] = {}
    names: List[str] = []
    profiles: List[str] = []
    tabs: Dict[str, Dict[str, int]] = {}
    by_process: Dict[str, Counter] = {}
    for process in [me] + me.children(recursive=True):
        held = _of(process)
        try:
            name = process.name().lower()
        except psutil.Error:
            continue
        names.extend(_open_fds(process))
        firefox, kind = _type_of(process, name)
        if firefox and _profile_of(process):
            profiles.append(_profile_of(process))
        if firefox and kind.endswith(" tab"):
            tabs[str(process.pid)] = held
        by_process.setdefault(kind, Counter()).update(held)
        for key, value in held.items():
            out["all_" + key] = out.get("all_" + key, 0) + value
            if firefox:
                out["browser_" + key] = out.get("browser_" + key, 0) + value
    if os.name == "nt":
        import _handles_nt

        names.extend("handle python %s" % handle for handle in _handles_nt.handles())
    names.extend(_launch_objects_alive())
    out["tabs"] = tabs
    out["by_process"] = by_process
    temp = _temp_names_outside(profiles)
    out["temp_files"] = len(temp)
    out["names"] = names + ["temp " + os.path.relpath(path, tempfile.gettempdir()) for path in temp]
    return out


def _kind(name: str) -> str:
    """A name with every run of letters and digits that holds a digit replaced by N: the names of one kind of thing count together."""
    return re.sub(r"[0-9A-Za-z_]*[0-9][0-9A-Za-z_]*", "N", name)


def growth(before: Dict[str, Any], after: Dict[str, Any], actions: int) -> Dict[str, Any]:
    out: Dict[str, Any] = {key: (after.get(key, 0) - before.get(key, 0)) / actions for key in sorted(set(before) | set(after)) if key not in ("names", "tabs", "by_process")}
    new = Counter(_kind(name) for name in after["names"]) - Counter(_kind(name) for name in before["names"])
    out["new"] = dict(new.most_common(60))
    return out


def floor(page: Any) -> Dict[str, Any]:
    """``sample()`` once the browser has let go of all it can: Firefox's own GC and cycle collection, asked for through Playwright's
    ``page.request_gc()`` on both sides, three rounds (a closed chrome window leaves in one and its memory in the next). Without it a count
    holds whatever Firefox has not collected yet, which follows its collector's clock and not the number of actions."""
    for _ in range(3):
        page.request_gc()
    return sample()


def growth_on_the_floor(floors: List[Dict[str, Any]], step: int) -> Dict[str, Any]:
    """The growth of a session whose floors were taken every ``step`` actions from action 0, in two halves.

    The second half is what an action keeps, and the only one judged: for memory, processes, handles, threads and temporary files, the growth
    per action over its intervals with the largest one left out (something done once late in a session is in one interval, what each action
    keeps is in the others too). The first half is the warm-up of the browser and of the client, where content processes, pools and caches are
    born once: ``early`` (its totals), ``early_by_process`` and ``late`` (the second half's totals) are printed, never judged. What is not one
    of those counts (names) is taken from the first floor to the last."""
    half = len(floors) // 2
    out = growth(floors[0], floors[-1], step * (len(floors) - 1))
    out["early"], out["late"] = {}, {}
    out["half_actions"] = step * half
    for key in list(out):
        if key.endswith(("_memory", "_processes", "_handles", "_threads", "_files")):
            values = [one.get(key, 0) for one in floors]
            slopes = [(after - before) / step for before, after in zip(values[half:], values[half + 1:])]
            slopes.remove(max(slopes))
            out[key] = sum(slopes) / len(slopes)
            out["late"][key] = values[-1] - values[half]
            out["early"][key] = values[half] - values[0]
    first, middle = floors[0].get("by_process", {}), floors[half].get("by_process", {})
    out["early_by_process"] = {kind: {count: middle.get(kind, {}).get(count, 0) - first.get(kind, {}).get(count, 0)
                                      for count in ("handles", "threads", "processes")} for kind in sorted(set(first) | set(middle))}
    return out


def on_side(side: str, firefox_binary: str, use: Callable[[Callable[[], Any]], Any]) -> Any:
    """``use(launch)`` on one side, in a thread of its own; ``launch()`` is a context manager of one browser of that side."""
    import contextlib

    from invisible_playwright import InvisiblePlaywright

    def run() -> Any:
        if side == "ours":
            return use(functools.partial(InvisiblePlaywright, seed=20260723, binary_path=firefox_binary, headless=True))
        with stock_client()() as playwright, OwnDisplay() as display:

            @contextlib.contextmanager
            def launch():
                browser = playwright.firefox.launch(headless=False, env=display.environ())
                try:
                    yield browser
                finally:
                    browser.close()

            return use(launch)

    def run_and_count_what_is_left() -> Any:
        # The core's one directory per CLIENT PROCESS (``_engine_env.away_from_the_host``: made by the first launch, the same for every
        # later one, removed when the process ends) is made before the files are listed: it is not something a side leaves behind.
        _engine_env.away_from_the_host()
        before = set(_temp_names())
        result = run()
        _wait_for_the_reapers()
        if isinstance(result, dict):
            left = [path for path in _temp_names() if path not in before]
            result["temp_files_left"] = len(left)
            kinds = Counter(_kind("left temp " + os.path.relpath(path, tempfile.gettempdir())) for path in left)
            result["new"] = dict(result.get("new", {}), **dict(kinds.most_common(60)))
        return result

    started = time.monotonic()
    result = in_a_thread_of_its_own(run_and_count_what_is_left, timeout=GUARD_S)
    print("side %s took %.0f s" % (side, time.monotonic() - started), flush=True)
    return result


def judge(name: str, runs: List[Dict[str, Any]], declared: Dict[str, int] = {}, first_over: Any = None) -> List[str]:
    """``runs``: the growth of each entry of ``SIDES``, in order, for one round or for two. Prints the tables; returns what ours holds over stock.
    ``first_over``: what the first round alone was over, when a second one was measured; it is kept in the evidence.

    One rule for every count: the growth per action of ours (the mean of all its runs; on a run taken on floors, of the second half) less
    that of stock's runs, never taken below zero (a side that gives back holds nothing more, so stock giving back is no allowance and no
    debt), may not reach the limit of the count.

    Handles, threads, processes and temporary files: ``COUNT_LIMIT``, half a thing per action. A leak that takes one thing at every action
    grows by one per action. THE BENCH DOES NOT SEE ONE BELOW HALF PER ACTION (one every three actions or fewer passes). Under the limit the
    two sides' own floors move: in run 51581546833 the second half's threads of the contexts session on Windows grew by 0.18 per action on
    ours and 0.13 on stock. ``temp_files_left`` is a total of a whole side, not a rate, held to the same number: one file more than stock in
    one of our runs is red, after a second round too (the totals are added up over the rounds, never averaged with them).

    Memory: ``MEMORY_LIMIT``, one megabyte per action. THE BENCH DOES NOT SEE A MEMORY LEAK SMALLER THAN THAT. The second half's slope of
    stock alone spread (largest minus smallest of its runs, MB per action) by: contexts 0.28 on Linux and 1.03 on Windows, pages 1.13 and 0.35,
    launches 0.09 and 0.53, in runs 51570750581, 51571275684, 51578173396 and 51581546833, where ours held 0.1 to 0.7 over stock.

    The first half is not judged: what is born once there (content processes, pools, caches) is as large as dozens of actions' worth of a leak
    and says nothing about what an action keeps, and a leak that only the first half had would still be there in the second.

    ``declared``: what ours holds more than stock per action for a difference with a known cause, given by the caller with that cause."""
    assert runs and not len(runs) % len(SIDES), "%d runs are not whole rounds of %s" % (len(runs), SIDES)
    sides = SIDES * (len(runs) // len(SIDES))
    print("\n%s: growth per action (%s)" % (name, ", ".join(sides)))
    over = []
    for side, run in zip(sides, runs):
        print("  new names held at the end, %s: %s" % (side, json.dumps(run.get("new", {}), sort_keys=True)))
        if "early_by_process" in run:
            print("  first half by process, %s: %s" % (side, json.dumps(run["early_by_process"], sort_keys=True)))

    def of(side_wanted: str, values: List[Any]) -> List[Any]:
        return [value for side, value in zip(sides, values) if side == side_wanted]

    def show(label: str, values: List[float]) -> None:
        stock, ours = of("stock", values), of("ours", values)
        print("  %-32s stock %s   ours %s" % (label, " ".join("%14.2f" % one for one in stock), " ".join("%14.2f" % one for one in ours)))

    for key in sorted(set().union(*runs) - {"new", "early", "late", "early_by_process", "half_actions"}):
        values = [run.get(key, 0.0) for run in runs]
        show(key, values)
        stock, ours = of("stock", values), of("ours", values)
        limit = MEMORY_LIMIT if key.endswith("_memory") else COUNT_LIMIT
        runs_of_a_side = len(SIDES) // 2 if key == "temp_files_left" else len(ours)
        more = sum(ours) / runs_of_a_side - max(sum(stock) / runs_of_a_side, 0) - declared.get(key, 0)
        if more >= limit:
            over.append("%s: ours holds %.2f per action more than stock, limit %.2f" % (key, more, limit))
    for half, label in (("early", "first half "), ("late", "second half ")):
        for key in sorted(set().union(*(run.get(half, {}) for run in runs))):
            show(label + key, [run.get(half, {}).get(key, 0) for run in runs])
    _keep(name, {"sides": sides, "growth": runs, "first_over": first_over, "over": over})
    return over


def _keep(name: str, content: Any) -> None:
    """``content`` as ``load-<name>.json`` among the evidence of the job, on a runner."""
    if os.environ.get("RUNNER_TEMP"):
        folder = os.path.join(os.environ["RUNNER_TEMP"], "invpw-evidence", "load")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "load-%s.json" % name), "w", encoding="utf-8") as out:
            json.dump(content, out, indent=1)


@contextlib.contextmanager
def timed(durations: Dict[str, List[float]], kind: str) -> Iterator[None]:
    """The seconds of one action of ``kind``, kept only when it finishes."""
    started = time.monotonic()
    yield
    durations[kind].append(time.monotonic() - started)


def judge_times(durations: Dict[str, List[float]], started: int) -> List[str]:
    """``durations``: the seconds of every finished action of each kind of ``ACTIONS``; ``started``: how many of each kind the pages had to make. Of each kind at least
    nine in ten finish within the ``USER_S`` a person waits; returns the kinds where they do not.

    Not each action: with 30 pages at once on a Windows runner the first goto takes 6 s in the median and up to 23 s (runs 51550221064 and 51563333686), so the client's
    30 s is the tail of the load, and one job of 63 met it on one goto (run 51876814581, job 160386760899). The slowness this load is there to catch is one of many
    actions at once: with an empty security state the ninth decile of a goto was 37 to 59 s."""
    over = []
    for kind in ACTIONS:
        within = sum(1 for seconds in durations.get(kind, []) if seconds <= USER_S)
        if within * 10 < started * 9:
            over.append("%s: %d of %d finished within %.0f s" % (kind, within, started, USER_S))
    _keep("loop-actions", {"durations": durations, "started": started, "over": over})
    return over


def judge_in_rounds(name: str, measure: Callable[[str], Dict[str, Any]], declared: Dict[str, int] = {}) -> List[str]:
    """One round of ``SIDES`` (``measure(side)`` once for each, in order), judged. When a count is over its limit a second round is measured and all
    the runs of both are judged together, with the same limits: never the new ones alone, so what the first round held stays in the verdict.

    The cause: a count of a whole session moves with the machine it runs on. Over 62 jobs of the pages session ours held 13.28 handles per page
    (standard deviation 0.64) on every machine, and stock from 13.2 to 23.8 with the machine: the one red is where stock was at its lowest and
    ours within its own spread (run 51870536723)."""
    runs = [measure(side) for side in SIDES]
    first_over = judge(name, runs, declared)
    if not first_over:
        return first_over
    print("\n%s: over a limit on one round: a second one is measured, and both are judged" % name, flush=True)
    runs += [measure(side) for side in SIDES]
    return judge(name, runs, declared, first_over)
