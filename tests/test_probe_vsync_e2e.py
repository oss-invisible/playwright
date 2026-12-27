"""A measure on a branch of its own, never merged: the frame cadence of each arm, and whether a tick of the refresh driver falls inside the load of the long page.

Arms on one machine: ``retail`` (Firefox 162.0.2 through Marionette), ``plain`` (the browser of the run through Marionette, no pref of ours), ``plain60`` (plain with
``layout.frame_rate`` 60), ``ours`` (the browser of the run through the client), ``oursnoframe`` (ours with ``layout.frame_rate`` -1).

Part 1, one browser at a time: ``requestAnimationFrame`` in a still page, at a steady pace and after 200 ms of quiet.
Part 2, every browser open and alternated: the second load of the same tab, profiled (markers only); the ticks of the refresh driver of the content process between
``responseEnd`` and ``domContentLoadedEventEnd``. The profiles stay in a folder of their own and are not kept.

Each browser of ours runs in a process of its own: ``python <this file> <firefox>``.
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pytest

pytestmark = pytest.mark.e2e

TESTS = Path(__file__).resolve().parent
ROUNDS = int(os.environ.get("PROBE_ROUNDS", "20"))
ARMS = ("retail", "plain", "plain60", "ours", "oursnoframe")
EXTRA = {"plain60": {"layout.frame_rate": 60}, "oursnoframe": {"layout.frame_rate": -1}}
WIDE = (1920, 947)
PROFILER = {"MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_ENTRIES": str(1 << 23), "MOZ_PROFILER_STARTUP_FEATURES": "nostacksampling,nomarkerstacks",
            "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain,Vsync"}
# suppressPingsender: the shutdown ping is sent by a second process of the engine, which inherits MOZ_PROFILER_SHUTDOWN and overwrites the profile
PREFS = {"privacy.reduceTimerPrecision": False, "toolkit.telemetry.testing.suppressPingsender": True}
VSYNC_MARKERS = ("WaitForVBlank", "SoftwareVsync", "LongVBlank", "EarlyWake", "DwmFlush")

MARK = ("<script>(()=>{const kind=sessionStorage.seen?'nav':'warm';sessionStorage.seen='1';addEventListener('load',()=>setTimeout(()=>{"
        "const n=performance.getEntriesByType('navigation')[0],t=performance.now();"
        "performance.mark(kind+'|'+t+'|'+[n.responseEnd,n.domContentLoadedEventEnd,n.loadEventEnd].join('|'))},50))})()</script>")
RAF = ("<script>addEventListener('load',()=>setTimeout(async()=>{"
       "const frame=()=>new Promise(r=>requestAnimationFrame(s=>r([s,performance.now()])));"
       "const wait=ms=>new Promise(r=>setTimeout(r,ms));"
       "let last=await frame();const steady=[];"
       "for(let i=0;i<120;i++){const now=await frame();steady.push([now[0]-last[0],now[1]-last[1]]);last=now;}"
       "const still=[];"
       "for(let i=0;i<50;i++){await wait(200);const asked=performance.now();const a=await frame();const b=await frame();still.push([a[1]-asked,b[1]-a[1],b[0]-a[0]]);}"
       "window.raf_done=JSON.stringify({steady,still});},5000))</script>")
READ = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {v: [n.responseEnd, n.domContentLoadedEventEnd, n.loadEventEnd], dpr: devicePixelRatio, screen: [screen.width, screen.height], inner: [innerWidth, innerHeight]}; })()"""


def _settled(page: Any) -> None:
    from _waits import wait_until
    from _window_origin import DEADLINE_S

    wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))


def _load(driver: Any, url: str, size: Any) -> Dict[str, Any]:
    """The second load of the same tab, in a window of its own, as the arms probe does it."""
    from _waits import wait_until
    from _window_origin import DEADLINE_S
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

    with _new_window(driver) as page:
        page.goto(url)
        if page.kind == "ours":
            page.move(960, 540)
        if size:
            from _hundred_scripts import size_as_page

            _settled(page)
            size_as_page(page, size)
            page.wait_for_timeout(300)
        _settled(page)
        page.goto(url)
        _settled(page)
        wait_until(lambda: page.eval("window.frames_ms.length >= 26"), DEADLINE_S, lambda: page.wait_for_timeout(100))
        return page.eval(READ)


def _raf(driver: Any, url: str, size: Any) -> Dict[str, Any]:
    from _waits import wait_until
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

    with _new_window(driver) as page:
        page.goto(url)
        if size:
            from _hundred_scripts import size_as_page

            size_as_page(page, size)
        page.wait_for_timeout(24000)        # nothing asks the page anything while it measures
        assert wait_until(lambda: page.eval("window.raf_done || null") is not None, 150, lambda: page.wait_for_timeout(1000)), "no frame reading"
        read = page.eval(READ)
        read.update(json.loads(page.eval("window.raf_done")))
        return read


def _arm(binary: str) -> None:
    import invisible_core.environment as environment
    from invisible_playwright import InvisiblePlaywright

    import _lab_egress
    from _retail_reference import PlaywrightDriver
    from _window_origin import CASES
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

    environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(PROFILER) + ("MOZ_PROFILER_SHUTDOWN",)    # the core drops every other MOZ_ of the caller
    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))
    dpr, panel = CASES[CASE]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    try:
        extra = dict(PREFS, **json.loads(os.environ.get("PROBE_PREFS") or "{}"))
        launcher = InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=True, humanize=False, extra_prefs=extra)
        with launcher as browser:
            driver = PlaywrightDriver(browser.new_context().new_page(), None)
            print("ARM " + json.dumps({"frame_rate": launcher._build_prefs().get("layout.frame_rate")}), flush=True)
            for line in sys.stdin:
                asked = json.loads(line)
                print("ARM " + json.dumps((_raf if asked["what"] == "raf" else _load)(driver, asked["url"], None)), flush=True)
    finally:
        patch.undo()


def _written(path: Path, seconds: float = 180.0) -> None:
    end, last, since = time.time() + seconds, -1, time.time()
    while time.time() < end:
        size = path.stat().st_size if path.exists() else -1
        if size != last:
            last, since = size, time.time()
        elif size > 0 and time.time() - since > 3:
            return
        time.sleep(0.25)
    raise RuntimeError("no profile after %.0f s" % seconds)


class _Ours:
    def __init__(self, binary: str, env: Dict[str, str], cwd: Path) -> None:
        self.process = subprocess.Popen([sys.executable, "-u", str(Path(__file__).resolve()), binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONPATH=str(TESTS), **env), cwd=str(cwd))
        self.ready = self._answer()

    def _answer(self) -> Dict[str, Any]:
        assert self.process.stdout is not None
        timer = threading.Timer(300, self.process.kill)
        timer.start()
        try:
            for line in self.process.stdout:
                if line.startswith("ARM "):
                    return json.loads(line[4:])
                sys.stderr.write(line)
        finally:
            timer.cancel()
        raise RuntimeError("an arm ended with %r" % self.process.wait(60))

    def ask(self, what: str, url: str) -> Dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps({"what": what, "url": url}) + "\n")
        self.process.stdin.flush()
        return self._answer()

    def close(self, profile: Optional[Path] = None) -> None:
        if self.process.poll() is None:
            assert self.process.stdin is not None
            try:
                self.process.stdin.close()
                self.process.wait(150)
            except (OSError, subprocess.TimeoutExpired):
                self.process.kill()
        if profile:
            _written(profile)


class _Twin:
    """A browser driven by Marionette, with the content area of ours."""

    def __init__(self, executable: str, extra: Dict[str, Any], env: Dict[str, str]) -> None:
        from _retail_reference import RetailDriver, RetailSession
        from _stock_twin import RETAIL_FOCUS_PREFS
        from _window_origin import CASES
        from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

        patch = pytest.MonkeyPatch()
        try:
            for name, value in env.items():
                patch.setenv(name, value)
            self.session = RetailSession(executable, CASES[CASE][0], prefs={**PREFS, **extra, **RETAIL_FOCUS_PREFS})
            self.session.__enter__()
        finally:
            patch.undo()
        self.driver = RetailDriver(self.session)

    def ask(self, what: str, url: str) -> Dict[str, Any]:
        return (_raf if what == "raf" else _load)(self.driver, url, WIDE)

    def close(self, profile: Optional[Path] = None) -> None:
        try:
            if profile:
                self.session.quit()
                _written(profile)
        finally:
            self.session.__exit__(None, None, None)


def _threads(profile: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
    yield from profile.get("threads", [])
    for process in profile.get("processes", []):
        yield from _threads(process)


def _markers(thread: Dict[str, Any]) -> Iterator[Tuple[str, Optional[float], Optional[float], Any]]:
    table = thread.get("markers") or {}
    if not table.get("data"):
        return
    schema, strings = table["schema"], thread["stringTable"]
    for row in table["data"]:
        cell = {key: (row[index] if len(row) > index else None) for key, index in schema.items()}
        yield strings[cell["name"]], cell["startTime"], cell["endTime"], cell.get("data")


def _profile(path: Path) -> Tuple[List[Dict[str, Any]], Counter, List[float]]:
    """The measured loads (the marks ``nav|``) with the ticks of their thread inside them; the markers of the vsync threads; the length of each wait for a vblank."""
    loads: List[Dict[str, Any]] = []
    vsync: Counter = Counter()
    waits: List[float] = []
    for thread in _threads(json.loads(path.read_bytes())):
        name = str(thread.get("name"))
        if "Vsync" in name:
            for marker, start, end, _ in _markers(thread):
                key = marker if marker in VSYNC_MARKERS else "other"
                vsync[key] += 1
                if key == "WaitForVBlank" and start and end:
                    waits.append(end - start)
            continue
        if name != "GeckoMain":
            continue
        strings = thread.get("stringTable", [])
        ticks: List[Tuple[float, float]] = []
        marks: List[Tuple[float, List[float]]] = []
        for marker, start, end, data in _markers(thread):
            if marker == "RefreshDriverTick" and start is not None:
                ticks.append((start, (end - start) if end else 0.0))
            elif isinstance(data, dict) and data.get("type") == "UserTiming":
                text = data.get("name")
                text = strings[text] if isinstance(text, int) else text
                if isinstance(text, str) and text.startswith("nav|"):
                    parts = [float(part) for part in text.split("|")[1:]]
                    marks.append(((start if start is not None else end) - parts[0], parts[1:]))
        for origin, (response_end, dcl, load) in marks:
            inside = [(at - origin - response_end, length) for at, length in ticks if origin + response_end <= at <= origin + dcl]
            loads.append({"dcl": dcl - response_end, "load": load - response_end, "ticks": len(inside), "tick_ms": sum(length for _, length in inside),
                          "first": inside[0][0] if inside else None, "to_load": sum(origin + response_end <= at <= origin + load for at, _ in ticks)})
    return loads, vsync, waits


def _q(values: List[float]) -> str:
    if not values:
        return "-"
    ordered = sorted(values)
    return "%.2f [%.2f, %.2f]" % (statistics.median(ordered), ordered[len(ordered) // 4], ordered[(3 * len(ordered)) // 4])


def _mean(loads: List[Dict[str, Any]], key: str) -> str:
    return "%.2f" % statistics.mean(one[key] for one in loads) if loads else "-"


def _report(arm: str, got: Dict[str, Any]) -> None:
    print("=== %s" % arm)
    raf = got.get("raf")
    if raf:
        print("  still page: dpr %s screen %s content %s" % (raf["dpr"], raf["screen"], raf["inner"]))
        print("  steady, ms between frames: callback %s | timestamp %s (n=%d)" % (_q([b for _, b in raf["steady"]]), _q([a for a, _ in raf["steady"]]), len(raf["steady"])))
        print("  after 200 ms still: asked>1st %s | 1st>2nd callback %s | 1st>2nd timestamp %s | 1st>2nd under 12 ms %d/%d" % (
            _q([a for a, _, _ in raf["still"]]), _q([b for _, b, _ in raf["still"]]), _q([c for _, _, c in raf["still"]]),
            sum(b < 12 for _, b, _ in raf["still"]), len(raf["still"])))
    pages = got.get("pages")
    if pages:
        print("  loads n=%d, page: end>dcl %s | end>load %s | dpr %s screen %s content %s" % (
            len(pages), _q([p["v"][1] - p["v"][0] for p in pages]), _q([p["v"][2] - p["v"][0] for p in pages]), pages[0]["dpr"], pages[0]["screen"], pages[0]["inner"]))
    loads = got.get("profile")
    if loads is not None:
        with_, without = [one for one in loads if one["ticks"]], [one for one in loads if not one["ticks"]]
        print("  profile: %d loads found | ticks in [responseEnd, DCL]: %s | ticks in [responseEnd, load] %s" % (
            len(loads), dict(sorted(Counter(one["ticks"] for one in loads).items())), dict(sorted(Counter(one["to_load"] for one in loads).items()))))
        print("  WITH a tick n=%d: end>load %s end>dcl %s, tick ms inside %s, first tick after responseEnd %s" % (
            len(with_), _mean(with_, "load"), _mean(with_, "dcl"), _mean(with_, "tick_ms"), _q([one["first"] for one in with_])))
        print("  WITHOUT      n=%d: end>load %s end>dcl %s" % (len(without), _mean(without, "load"), _mean(without, "dcl")))
    if got.get("vsync") is not None:
        print("  vsync threads: markers %s | WaitForVBlank ms %s" % (got["vsync"], _q(got["waits"])))


def test_probe_the_ticks_inside_the_load(firefox_binary, monkeypatch):
    from _retail_reference import retail_executable
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _Site
    from test_probe_load_arms_e2e import FRAMES, _launch_that_says_why

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    _launch_that_says_why(monkeypatch)
    names = tuple(os.environ.get("PROBE_ARMS", ",".join(ARMS)).split(","))
    machine = os.environ.get("PROBE_MACHINE", "0")
    raw = Path(tempfile.mkdtemp(prefix="invpw-profiles-"))          # never uploaded
    result: Dict[str, Dict[str, Any]] = {arm: {} for arm in names}
    with tempfile.TemporaryDirectory(prefix="invpw-arms-", ignore_cleanup_errors=True) as away:
        def launch(arm: str, profile: Optional[Path]) -> Any:
            env = dict(PROFILER, MOZ_PROFILER_SHUTDOWN=str(profile)) if profile else {}
            if arm.startswith("ours"):
                if arm in EXTRA:
                    env["PROBE_PREFS"] = json.dumps(EXTRA[arm])
                one = _Ours(firefox_binary, env, Path(away))
                print("%s: layout.frame_rate %s" % (arm, one.ready["frame_rate"]))
                return one
            return _Twin(retail_executable() if arm == "retail" else firefox_binary, EXTRA.get(arm, {}), env)

        with _Site(head=RAF) as site:                                # part 1: one browser at a time
            for arm in names:
                try:
                    one = launch(arm, None)
                    try:
                        result[arm]["raf"] = one.ask("raf", site.url("/page"))
                    finally:
                        one.close()
                    _report(arm, result[arm])
                except Exception as error:      # noqa: BLE001
                    print("part 1, arm %s: %s %s" % (arm, type(error).__name__, str(error)[:200]))

        sites = {arm: _Site(head=MARK + FRAMES) for arm in names}    # part 2: every browser open, alternated
        for site in sites.values():
            site.__enter__()
        alive: Dict[str, Any] = {}
        try:
            for arm in names:
                try:
                    alive[arm] = launch(arm, raw / (arm + ".json"))
                    result[arm]["pages"] = []
                except Exception as error:      # noqa: BLE001
                    print("part 2, arm %s not started: %s %s" % (arm, type(error).__name__, str(error)[:200]))
            orders = [names[turn:] + names[:turn] for turn in range(len(names))]
            orders += [tuple(reversed(order)) for order in orders]
            for turn in range(ROUNDS):
                for arm in orders[turn % len(orders)]:
                    if arm not in alive:
                        continue
                    try:
                        result[arm]["pages"].append(alive[arm].ask("load", sites[arm].url("/page")))
                    except Exception as error:      # noqa: BLE001
                        print("part 2, arm %s failed a load: %s %s" % (arm, type(error).__name__, str(error)[:200]))
                        alive.pop(arm).close()
        finally:
            for arm, one in alive.items():
                profile = raw / (arm + ".json")
                try:
                    one.close(profile)
                    loads, vsync, waits = _profile(profile)
                    result[arm].update(profile=loads, vsync=dict(vsync), waits=waits)
                except Exception as error:      # noqa: BLE001
                    print("part 2, arm %s, profile: %s %s" % (arm, type(error).__name__, str(error)[:200]))
            for site in sites.values():
                site.__exit__(None, None, None)
    print("##### machine %s" % machine)
    for arm in names:
        _report(arm, result[arm])
    out = Path(os.environ.get("PROBE_OUT") or tempfile.mkdtemp())
    out.mkdir(parents=True, exist_ok=True)
    (out / ("vsync-%s.json" % machine)).write_text(json.dumps(result), encoding="utf-8")
    assert any(result[arm].get("profile") for arm in names), "no load was found in any profile"


if __name__ == "__main__":
    _arm(sys.argv[1])
