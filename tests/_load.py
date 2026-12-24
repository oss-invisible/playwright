"""The bench for the errors that only come with many browsers, many pages or a long session: the actions of a person, repeated a counted number of
times, and what the browser and its client still hold afterwards.

The unit of measure is the action, never an hour. The verdict of a long session is "what stock Playwright with its own Firefox holds, in the same job":
each side runs twice, in turns (stock, ours, stock, ours), and the growth per action of ours may pass the larger of the two of stock by no more than
what stock's own two runs move by (the formula is in ``judge``).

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
import math
import os
import re
import statistics
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter
from typing import Any, Callable, Dict, List, Tuple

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
SIDES = ("stock", "ours", "stock", "ours")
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
    """One visit of a person: a page with its resources, the same through an interception, a popup, a download.

    ``downloads_to``: the folder a client of a served browser saves its download in (it has no path of the server's file)."""
    page.goto(base + "/")
    page.route("**/again*", lambda route: route.continue_())
    page.goto(base + "/again")
    page.wait_for_selector("body[data-data]")
    with page.expect_popup() as popup:
        open_by_key(page, "#open")
    popup.value.wait_for_load_state()
    popup.value.close()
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


def _born_content_process(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, int]:
    """The one content process the browser has more at ``after`` than at ``before``, with what it holds: empty unless more content processes
    were born than died. One is born once, a few actions into a session, and stays (run 51551035724: 8 to 9 processes on Linux, 9 to 10 on
    Windows, then flat up to action 60, the same in 77.65.2; stock stays flat). The smallest of the new ones, and never more than one."""
    born = [held for pid, held in after.get("tabs", {}).items() if pid not in before.get("tabs", {})]
    gone = [pid for pid in before.get("tabs", {}) if pid not in after.get("tabs", {})]
    return min(born, key=lambda held: held.get("memory", 0)) if len(born) > len(gone) else {}


def growth_on_the_floor(floors: List[Dict[str, Any]], step: int) -> Dict[str, Any]:
    """The growth of a session whose floors were taken every ``step`` actions from action 0, in two halves.

    The second half is what an action keeps: for memory, processes, handles and threads, the growth per action over its intervals with the
    largest one left out (something done once late in a session is in one interval, what each action keeps is in the others too). ``noise``
    is the standard error of the kept intervals' slopes: how far this run's own floors are from a straight line. ``late`` is the same half
    as a total, last floor minus middle one, nothing left out: one jump cannot hide in it.

    The first half (``early``, a total) also holds what is done once; the one content process born in it (``_born_content_process``) is taken
    out with its own memory, handles and threads. What is not one of those four counts (temporary files, names) is taken from the first floor
    to the last."""
    half = len(floors) // 2
    out = growth(floors[0], floors[-1], step * (len(floors) - 1))
    out["noise"], out["early"], out["late"], out["late_noise"] = {}, {}, {}, {}
    born = _born_content_process(floors[0], floors[half])
    out["half_actions"] = step * half
    for key in list(out):
        if key.endswith(("_memory", "_processes", "_handles", "_threads")):
            values = [one.get(key, 0) for one in floors]
            slopes = [(after - before) / step for before, after in zip(values[half:], values[half + 1:])]
            span = step * len(slopes)
            slopes.remove(max(slopes))
            out[key] = sum(slopes) / len(slopes)
            out["noise"][key] = statistics.stdev(slopes) / math.sqrt(len(slopes))
            out["late"][key] = values[-1] - values[half]
            out["late_noise"][key] = out["noise"][key] * span
            out["early"][key] = values[half] - values[0] - born.get(key.rsplit("_", 1)[1], 0)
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


def judge(name: str, runs: List[Dict[str, Any]], declared: Dict[str, int] = {}) -> List[str]:
    """``runs``: the growth of each entry of ``SIDES``, in order. Prints the tables; returns what ours passes stock on.

    The same formula for every count. With s1, s2 the growth of the two stock runs and e the larger ``noise`` of them (0 for a run that is
    not taken on floors): the growth of ours (the mean of its two runs) may not pass max(max(s1, s2) + max(|s1 - s2|, e), e). It judges
    the growth per action and, on a run taken on floors, the total of the second half. On the total of the first half, where the one content
    process born once is already taken out, ours may pass the larger of stock by no more than |s1 - s2|.

    ``declared``: what ours holds more than stock per action for a difference with a known cause, given by the caller with that cause; each
    of the three limits gets it, times the actions it spans."""
    print("\n%s: growth per action (stock, ours, stock, ours)" % name)
    over = []
    for side, run in zip(SIDES, runs):
        print("  new names held at the end, %s: %s" % (side, json.dumps(run.get("new", {}), sort_keys=True)))
        if "early_by_process" in run:
            print("  first half by process, %s: %s" % (side, json.dumps(run["early_by_process"], sort_keys=True)))

    def of(side_wanted: str, values: List[Any]) -> List[Any]:
        return [value for side, value in zip(SIDES, values) if side == side_wanted]

    actions = max(run.get("half_actions", 0) for run in runs)

    def compare(label: str, values: List[float], noises: List[float], extra: float) -> None:
        stock, ours = of("stock", values), of("ours", values)
        print("  %-32s stock %14.2f %14.2f   ours %14.2f %14.2f" % (label, stock[0], stock[1], ours[0], ours[1]))
        noise = max(of("stock", noises))
        # The noise is never negative: a negative or zero growth of ours holds nothing more, whatever stock does.
        limit = max(max(stock) + max(abs(stock[0] - stock[1]), noise), noise) + extra
        if sum(ours) / len(ours) > limit:
            over.append("%s: ours %.2f, stock at most %.2f" % (label, sum(ours) / len(ours), limit))

    for key in sorted(set().union(*runs) - {"new", "noise", "early", "late", "late_noise", "early_by_process", "half_actions"}):
        compare(key, [run.get(key, 0.0) for run in runs], [run.get("noise", {}).get(key, 0.0) for run in runs], declared.get(key, 0))
    for key in sorted(set().union(*(run.get("late", {}) for run in runs))):
        compare("second half " + key, [run.get("late", {}).get(key, 0) for run in runs], [run.get("late_noise", {}).get(key, 0.0) for run in runs],
                declared.get(key, 0) * actions)
    for key in sorted(set().union(*(run.get("early", {}) for run in runs))):
        values = [run.get("early", {}).get(key, 0) for run in runs]
        stock, ours = of("stock", values), of("ours", values)
        allowed = declared.get(key, 0) * actions
        print("  first half %-21s stock %14.0f %14.0f   ours %14.0f %14.0f   declared %.0f" % (key, stock[0], stock[1], ours[0], ours[1], allowed))
        limit = max(stock) + abs(stock[0] - stock[1]) + allowed
        if sum(ours) / len(ours) > limit:
            over.append("%s, first half: ours %.0f, stock at most %.0f" % (key, sum(ours) / len(ours), limit))
    if os.environ.get("RUNNER_TEMP"):
        evidence = os.path.join(os.environ["RUNNER_TEMP"], "invpw-evidence", "load")
        os.makedirs(evidence, exist_ok=True)
        with open(os.path.join(evidence, "load-%s.json" % name), "w", encoding="utf-8") as out:
            json.dump({"sides": SIDES, "growth": runs, "over": over}, out, indent=1)
    return over
