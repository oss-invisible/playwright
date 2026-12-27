"""A measure on a branch of its own, never merged: is the frame clock already on when the load of the long page starts, and does that cost the milliseconds.

Arms on one machine: ``retail`` (Firefox 162.0.2 through Marionette), ``plain`` (the browser of the run through Marionette, no pref of ours), ``plain60`` (plain with
``layout.frame_rate`` 60), ``ours`` (the browser of the run through the client), ``oursnoframe`` (ours with ``layout.frame_rate`` -1), ``oursnomove`` (ours without
the ``page.move`` of the test, so no pointer rests over the page). Retail and the plain arms stand on a hidden desktop of their own, as ours does; ``retailjob`` is retail on
the desktop of the job, to say what that position weighs.

The measured load is the second load of the same tab, in a window of its own, in one of two states of the start page:
``quiet``: nothing asks, moves or draws for ``PAUSE_S`` seconds before the navigation;
``raf``: the start page runs a ``requestAnimationFrame`` loop for the same ``PAUSE_S`` seconds and until the navigation.
Both send the same event to the page before the pause. Every load is read from a markers-only profile: the ticks of the refresh driver of the content process in the
500 ms before ``navigationStart``, from there to ``responseEnd``, and from ``responseEnd`` to ``load``; the reasons of those ticks (Mozilla's names, a closed list).
The profiles stay in a folder of their own and are not kept.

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

import _probe_desktop as desk
from test_probe_vsync_e2e import PREFS, PROFILER, VSYNC_MARKERS, WIDE, _markers, _settled, _written

pytestmark = pytest.mark.e2e

TESTS = Path(__file__).resolve().parent
ROUNDS = int(os.environ.get("PROBE_ROUNDS", "20"))
# The question of this run: what keeps the clock of the page on while nothing happens. ``*anim``: the animations of Windows on (the runner has them off, the core declares 0);
# ``*sb``: the overlay scrollbars of Windows 11 the core declares (a Windows Server has the classic ones); ``*both``: the two. ``ours*``: ours with one of them taken away.
ARMS = ("retail", "retailanim", "retailsb", "retailboth", "plain", "plainboth", "ours", "oursclassic", "oursreduced")
MODES = ("quiet",)
_SB = {"ui.useOverlayScrollbars": 1, "widget.non-native-theme.scrollbar.style": 5}
EXTRA = {"retailanim": {"ui.prefersReducedMotion": 0}, "retailsb": _SB, "retailboth": dict(_SB, **{"ui.prefersReducedMotion": 0}),
         "plainboth": dict(_SB, **{"ui.prefersReducedMotion": 0}), "oursclassic": {"ui.useOverlayScrollbars": 0}, "oursreduced": {"ui.prefersReducedMotion": 1}}
ANIMATIONS = ("(() => ({reduced: matchMedia('(prefers-reduced-motion: reduce)').matches, bar: innerWidth - document.documentElement.clientWidth, "
              "list: document.getAnimations({subtree: true}).map(a => [a.constructor.name, String(a.animationName || a.transitionProperty || ''), a.playState])}))()")
PAUSE_S = 0.8
BEFORE_MS = 500.0

PREP = ("<script>document.addEventListener('probe-quiet',()=>{sessionStorage.mode='quiet'});"
        "document.addEventListener('probe-raf',()=>{sessionStorage.mode='raf';const f=()=>requestAnimationFrame(f);requestAnimationFrame(f)});"
        "document.addEventListener('probe-idle',()=>{const got=[];const next=()=>requestIdleCallback(d=>{got.push(d.timeRemaining());"
        "if(got.length<50)next();else document.documentElement.dataset.idle=JSON.stringify(got)});next()})</script>")
MARK = ("<script>(()=>{const kind=sessionStorage.mode||'warm';sessionStorage.removeItem('mode');addEventListener('load',()=>setTimeout(()=>{"
        "const n=performance.getEntriesByType('navigation')[0],t=performance.now();"
        "performance.mark('probe|'+kind+'|'+t+'|'+[n.responseEnd,n.domContentLoadedEventEnd,n.loadEventEnd].join('|'))},50))})()</script>")
READ = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {v: [n.responseEnd, n.domContentLoadedEventEnd, n.loadEventEnd], dpr: devicePixelRatio, screen: [screen.width, screen.height], inner: [innerWidth, innerHeight]}; })()"""

REASONS = ("HasObservers", "HasImageAnimations", "HasPendingRenderingSteps", "RootNeedsMoreTicksForUserInput")
PHASES = ("Reveal", "Flush autofocus candidates", "Resize steps", "Scroll steps", "Evaluate media queries and report changes", "Update animations and send events",
          "Fullscreen steps", "Animation and video frame callbacks", "Layout, content-visibility and resize observers", "View transition operations",
          "Update intersection observations", "Paint")
OBSERVERS = ("Synthetic mouse move event", "Coalesced input move flusher", "Smooth scroll animation", "Smooth scroll (MSD) animation", "Accessibility notifications",
             "L10n mutations", "Waiting for paint")


def _load(driver: Any, url: str, size: Any, mode: str) -> Dict[str, Any]:
    from _waits import wait_until
    from _window_origin import DEADLINE_S
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

    with _new_window(driver) as page:
        page.goto(url)
        if page.kind == "ours" and not os.environ.get("PROBE_NOMOVE"):
            page.move(960, 540)
        if size:
            from _hundred_scripts import size_as_page

            _settled(page)
            size_as_page(page, size)
            page.wait_for_timeout(300)
        _settled(page)
        page.eval("document.dispatchEvent(new Event('probe-%s'))" % mode)
        time.sleep(PAUSE_S)        # nothing asks, moves or waits on the browser
        page.goto(url)
        _settled(page)
        wait_until(lambda: page.eval("window.frames_ms.length >= 26"), DEADLINE_S, lambda: page.wait_for_timeout(100))
        read = page.eval(READ)
        time.sleep(PAUSE_S)        # the measured page at rest, then what a page can read of its clock
        animations = page.eval(ANIMATIONS)
        page.eval("document.dispatchEvent(new Event('probe-idle'))")
        wait_until(lambda: page.eval("!!document.documentElement.dataset.idle"), DEADLINE_S, lambda: time.sleep(0.2))
        return dict(read, idle=page.eval("JSON.parse(document.documentElement.dataset.idle)"), animations=animations)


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
                print("ARM " + json.dumps(_load(driver, asked["url"], None, asked["mode"])), flush=True)
    finally:
        patch.undo()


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

    def ask(self, url: str, mode: str) -> Dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps({"url": url, "mode": mode}) + "\n")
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

    def ask(self, url: str, mode: str) -> Dict[str, Any]:
        return _load(self.driver, url, WIDE, mode)

    def close(self, profile: Optional[Path] = None) -> None:
        try:
            if profile:
                self.session.quit()
                _written(profile)
        finally:
            self.session.__exit__(None, None, None)


class _HiddenTwin(_Twin):
    """``_Twin``, its browser on a hidden desktop of its own, as ours is."""

    def __init__(self, executable: str, extra: Dict[str, Any], env: Dict[str, str]) -> None:
        from _retail_reference import RetailDriver
        from _stock_twin import RETAIL_FOCUS_PREFS
        from _window_origin import CASES
        from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

        self.display = desk.own_desktop()
        patch = pytest.MonkeyPatch()
        try:
            for name, value in env.items():
                patch.setenv(name, value)
            self.session = desk.hidden_session(executable, CASES[CASE][0], {**PREFS, **extra, **RETAIL_FOCUS_PREFS}, self.display.name)
            self.session.__enter__()
        except BaseException:
            self.display.stop()
            raise
        finally:
            patch.undo()
        self.driver = RetailDriver(self.session)

    def close(self, profile: Optional[Path] = None) -> None:
        try:
            super().close(profile)
        finally:
            self.display.stop()


def _processes(profile: Dict[str, Any], root: bool = True) -> Iterator[Tuple[float, bool, Dict[str, Any]]]:
    """Every thread of the profile with the epoch ms its times start from: each process counts from its own start."""
    start = float(profile.get("meta", {}).get("startTime", 0.0))
    for thread in profile.get("threads", []):
        yield start, root, thread
    for process in profile.get("processes", []):
        yield from _processes(process, False)


def _reasons(text: str) -> str:
    """The reasons of a tick, only words of Mozilla's own lists."""
    found = [word for word in REASONS if word in text]
    if "HasPendingRenderingSteps(" in text:
        steps = text.split("HasPendingRenderingSteps(", 1)[1].split(")", 1)[0]
        found += ["step:" + word for word in PHASES if word in steps]
    if "HasObservers (" in text:
        found += ["observer:" + word for word in OBSERVERS if word in text]
    return " + ".join(found) or "none of the lists"


def _profile(path: Path) -> List[Dict[str, Any]]:
    """The measured loads of the profile, with the ticks around each and the markers of the vsync threads in the pause before it."""
    data = json.loads(path.read_bytes())
    ticks_of: List[Tuple[Any, ...]] = []
    vsync: List[Tuple[float, str]] = []
    parent_ticks: List[float] = []
    other_ticks: List[float] = []
    animations: List[Tuple[float, float, str, str]] = []      # start, end, process, what
    for start, parent, thread in _processes(data):
        name = str(thread.get("name"))
        if "Vsync" in name:
            for marker, at, _, _ in _markers(thread):
                if at is not None:
                    vsync.append((start + at, marker if marker in VSYNC_MARKERS else "other"))
            continue
        if name != "GeckoMain":
            continue
        strings = thread.get("stringTable", [])
        ticks: List[Tuple[float, str]] = []
        marks: List[Tuple[str, float, List[float]]] = []
        for marker, at, end, payload in _markers(thread):
            if not isinstance(payload, dict):
                payload = {}
            text = payload.get("name")
            text = strings[text] if isinstance(text, int) and 0 <= text < len(strings) else text
            if marker in ("CSS animation", "CSS animation iteration", "CSS transition") and at is not None:
                said = [payload.get(key) for key in ("Name", "Target", "properties", "property")]
                said = [strings[one] if isinstance(one, int) and not isinstance(one, bool) and 0 <= one < len(strings) else one for one in said]
                what = "%s %s" % (marker, " ".join(str(one)[:60] for one in said if one))
                animations.append((start + at, start + (end or at), "parent" if parent else "content:%s" % thread.get("pid"), what))
            if marker == "RefreshDriverTick" and at is not None:
                ticks.append((start + at, _reasons(text if isinstance(text, str) else "")))
            elif payload.get("type") == "UserTiming" and isinstance(text, str) and text.startswith("probe|"):
                parts = text.split("|")
                marks.append((parts[1], start + (at if at is not None else end) - float(parts[2]), [float(part) for part in parts[3:]]))
        if marks:
            ticks_of.append((ticks, marks, str(thread.get("pid")), parent))
        else:
            (parent_ticks if parent else other_ticks).extend(at for at, _ in ticks)
    loads: List[Dict[str, Any]] = []
    for ticks, marks, pid, parent in ticks_of:
        for mode, origin, (response_end, dcl, load) in marks:
            if mode not in MODES:
                continue
            before = [why for at, why in ticks if origin - BEFORE_MS <= at < origin]
            early = [why for at, why in ticks if origin <= at < origin + response_end]
            inside = [(at - origin - response_end, why) for at, why in ticks if origin + response_end <= at <= origin + load]
            loads.append({"mode": mode, "load": load - response_end, "dcl": dcl - response_end, "request": response_end, "before": len(before), "early": len(early),
                          "ticks": len(inside), "first": inside[0][0] if inside else None, "why": [why for _, why in inside], "why_before": before[-3:],
                          "vsync": sum(origin - BEFORE_MS <= at < origin for at, _ in vsync), "page_is_parent": parent,
                          "before_parent": sum(origin - BEFORE_MS <= at < origin for at in parent_ticks),
                          "before_other": sum(origin - BEFORE_MS <= at < origin for at in other_ticks),
                          "anim": [[round(began - origin), round(ended - origin), where if where == "parent" else ("page" if where == "content:%s" % pid else "other"), what]
                                   for began, ended, where, what in animations if ended >= origin - 2000 and began <= origin + load]})
    return loads


def _q(values: List[float]) -> str:
    if not values:
        return "-"
    ordered = sorted(values)
    return "%.2f [%.2f, %.2f]" % (statistics.median(ordered), ordered[len(ordered) // 4], ordered[(3 * len(ordered)) // 4])


def _mean(values: List[float]) -> str:
    return "%.2f" % statistics.mean(values) if values else "-"


def _counts(loads: List[Dict[str, Any]], key: str) -> Dict[int, int]:
    return dict(sorted(Counter(one[key] for one in loads).items()))


def _report(arm: str, got: Dict[str, Any]) -> None:
    print("=== %s" % arm)
    for mode in MODES:
        pages = got.get("pages", {}).get(mode, [])
        if pages:
            print("  [%s] page n=%d: end>load mean %s median %s | end>dcl mean %s | navStart>responseEnd median %s | dpr %s screen %s content %s" % (
                mode, len(pages), _mean([p["v"][2] - p["v"][0] for p in pages]), _q([p["v"][2] - p["v"][0] for p in pages]),
                _mean([p["v"][1] - p["v"][0] for p in pages]), _q([p["v"][0] for p in pages]), pages[0]["dpr"], pages[0]["screen"], pages[0]["inner"]))
        if pages:
            idle = [value for p in pages for value in p["idle"]]
            print("  [%s] page at rest: timeRemaining() under 17 ms in %d of %d calls, median %.2f, p90 %.2f | reduced motion %s, scrollbar width %s | getAnimations %s" % (
                mode, sum(value < 17 for value in idle), len(idle), statistics.median(idle), sorted(idle)[(9 * len(idle)) // 10],
                sorted({p["animations"]["reduced"] for p in pages}), sorted({p["animations"]["bar"] for p in pages}),
                dict(Counter(json.dumps(p["animations"]["list"])[:200] for p in pages).most_common(3))))
        loads = [one for one in got.get("profile", []) if one["mode"] == mode]
        if not loads:
            continue
        print("  [%s] profile n=%d: ticks in the %d ms before navStart %s | navStart..responseEnd %s | responseEnd..load %s | vsync thread markers before %s" % (
            mode, len(loads), int(BEFORE_MS), _counts(loads, "before"), _counts(loads, "early"), _counts(loads, "ticks"), _q([one["vsync"] for one in loads])))
        with_, without = [one for one in loads if one["ticks"]], [one for one in loads if not one["ticks"]]
        print("  [%s]   end>load with a tick inside %s (n=%d) | without %s (n=%d) | first tick after responseEnd %s" % (
            mode, _mean([one["load"] for one in with_]), len(with_), _mean([one["load"] for one in without]), len(without), _q([one["first"] for one in with_])))
        print("  [%s]   ticks in the %d ms before navStart: page %s | parent %s | other processes %s | page in the parent %s" % (
            mode, int(BEFORE_MS), _counts(loads, "before"), _counts(loads, "before_parent"), _counts(loads, "before_other"), _counts(loads, "page_is_parent")))
        seen = Counter((one_anim[2], one_anim[3]) for one in loads for one_anim in one["anim"])
        for (where, what), number in seen.most_common(12):
            times = [(one_anim[0], one_anim[1]) for one in loads for one_anim in one["anim"] if (one_anim[2], one_anim[3]) == (where, what)]
            print("  [%s]   marker x%d in %s: %s | ms from navStart, start median %d end median %d" % (
                mode, number, where, what, statistics.median([a for a, _ in times]), statistics.median([b for _, b in times])))
        for label, key in (("inside the load", "why"), ("before navStart (last 3)", "why_before")):
            seen = Counter(why for one in loads for why in one[key])
            for why, number in seen.most_common(4):
                print("  [%s]   tick %s, %d: %s" % (mode, label, number, why))


def test_probe_is_the_clock_on_when_the_load_starts(firefox_binary, monkeypatch):
    from _retail_reference import retail_executable
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _Site
    from test_probe_load_arms_e2e import FRAMES, _launch_that_says_why

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    _launch_that_says_why(monkeypatch)
    names = tuple(os.environ.get("PROBE_ARMS", ",".join(ARMS)).split(","))
    machine = os.environ.get("PROBE_MACHINE", "0")
    raw = Path(tempfile.mkdtemp(prefix="invpw-profiles-"))          # never uploaded
    result: Dict[str, Dict[str, Any]] = {arm: {"pages": {mode: [] for mode in MODES}} for arm in names}
    with tempfile.TemporaryDirectory(prefix="invpw-arms-", ignore_cleanup_errors=True) as away:
        def launch(arm: str) -> Any:
            env = dict(PROFILER, MOZ_PROFILER_SHUTDOWN=str(raw / (arm + ".json")))
            if arm.startswith("ours"):
                if arm in EXTRA:
                    env["PROBE_PREFS"] = json.dumps(EXTRA[arm])
                if arm == "oursnomove":
                    env["PROBE_NOMOVE"] = "1"
                one = _Ours(firefox_binary, env, Path(away))
                print("%s: layout.frame_rate %s" % (arm, one.ready["frame_rate"]))
                return one
            if arm == "retailjob":
                return _Twin(retail_executable(), {}, env)
            return _HiddenTwin(retail_executable() if arm == "retail" else firefox_binary, EXTRA.get(arm, {}), env)

        sites = {arm: _Site(head=PREP + MARK + FRAMES) for arm in names}    # every browser open, alternated
        for site in sites.values():
            site.__enter__()
        alive: Dict[str, Any] = {}
        try:
            for arm in names:
                try:
                    before = desk.browser_windows()
                    alive[arm] = launch(arm)
                    display = getattr(alive[arm], "display", None)
                    print("%s: windows added to the desktop of the job %d, on its own desktop %s" % (
                        arm, desk.browser_windows() - before, desk.browser_windows(display._handle) if display is not None else "-"))
                except Exception as error:      # noqa: BLE001
                    print("arm %s not started: %s %s" % (arm, type(error).__name__, str(error)[:200]))
            orders = [names[turn:] + names[:turn] for turn in range(len(names))]
            orders += [tuple(reversed(order)) for order in orders]
            for turn in range(ROUNDS):
                for arm in orders[turn % len(orders)]:
                    for mode in (MODES if turn % 2 == 0 else tuple(reversed(MODES))):
                        if arm not in alive:
                            continue
                        try:
                            result[arm]["pages"][mode].append(alive[arm].ask(sites[arm].url("/page"), mode))
                        except Exception as error:      # noqa: BLE001
                            print("arm %s failed a load: %s %s" % (arm, type(error).__name__, str(error)[:200]))
                            alive.pop(arm).close()
        finally:
            for arm, one in alive.items():
                profile = raw / (arm + ".json")
                try:
                    one.close(profile)
                    result[arm]["profile"] = _profile(profile)
                except Exception as error:      # noqa: BLE001
                    print("arm %s, profile: %s %s" % (arm, type(error).__name__, str(error)[:200]))
            for site in sites.values():
                site.__exit__(None, None, None)
    print("##### machine %s" % machine)
    for arm in names:
        _report(arm, result[arm])
    for mode in MODES:
        means = {arm: statistics.mean(p["v"][2] - p["v"][0] for p in result[arm]["pages"][mode]) for arm in names if result[arm]["pages"][mode]}
        if "retail" in means:
            print("table [%s] end>load mean: %s" % (mode, " | ".join("%s %.2f (%+.2f on retail)" % (arm, value, value - means["retail"]) for arm, value in means.items())))
    out = Path(os.environ.get("PROBE_OUT") or tempfile.mkdtemp())
    out.mkdir(parents=True, exist_ok=True)
    (out / ("quiet-%s.json" % machine)).write_text(json.dumps(result), encoding="utf-8")
    assert any(result[arm].get("profile") for arm in names), "no load was found in any profile"


if __name__ == "__main__":
    _arm(sys.argv[1])
