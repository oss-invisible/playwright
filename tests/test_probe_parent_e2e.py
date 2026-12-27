"""A measure on a branch of its own, never merged: what the parent process draws inside a load of the long page, and where the time of a load goes, arm by arm.

Arms: ``retail`` (Firefox 162.0.2 through Marionette), ``plain`` (the browser of the run through Marionette), ``plain60`` (plain with ``layout.frame_rate`` 60),
``ours`` (the browser of the run through the client), ``oursnoframe`` (ours with ``layout.frame_rate`` -1). All of them stand on a hidden desktop of their own, as ours does;
``retailjob`` is retail on the desktop of the job, to say what that position weighs. The load is the second load of the same tab, as before.

``PROBE_PART=marks``: first one browser at a time, the finest resolution of the system timer while it loads; then every browser open and alternated, profiled with
markers only (sampler at 20 ms, which does not raise the resolution of the timer): per load the phases, the refresh ticks of the parent and of the page inside it, and
the busy time of the drawing threads; loads with and without a tick of the parent apart.
``PROBE_PART=cpu``: one browser at a time, a sampled profile (1 ms, CPU per sample): per window of a load the CPU time of each group of threads and the categories of
the samples of the two main threads.

Prints only times, counts and the names of Mozilla's own lists. The profiles stay in a folder of their own and are not kept.
"""
from __future__ import annotations

import bisect
import ctypes
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pytest

import _probe_desktop as desk
import test_probe_vsync_e2e as vp

pytestmark = pytest.mark.e2e

TESTS = Path(__file__).resolve().parent
PART = os.environ.get("PROBE_PART", "marks")
ARMS = ("retail", "retailjob", "plain", "plain60", "ours", "oursnoframe")
THREADS = "GeckoMain,Vsync,Compositor,Renderer,SwComposite,RenderBackend,SceneBuilder,WRWorker,HTML5"
MARKS = dict(vp.PROFILER, MOZ_PROFILER_STARTUP_FEATURES="ipcmessages,nostacksampling,nomarkerstacks", MOZ_PROFILER_STARTUP_INTERVAL="20",
             MOZ_PROFILER_STARTUP_FILTERS=THREADS)
CPU = dict(vp.PROFILER, MOZ_PROFILER_STARTUP_FEATURES="ipcmessages,cpu,nomarkerstacks", MOZ_PROFILER_STARTUP_INTERVAL="1",
           MOZ_PROFILER_STARTUP_ENTRIES=str(1 << 24), MOZ_PROFILER_STARTUP_FILTERS=THREADS)

REASONS = ("HasObservers", "HasImageAnimations", "HasPendingRenderingSteps", "RootNeedsMoreTicksForUserInput")
STEPS_OF_TICK = ("Reveal", "Flush autofocus candidates", "Resize steps", "Scroll steps", "Evaluate media queries and report changes", "Update animations and send events",
                 "Fullscreen steps", "Animation and video frame callbacks", "Layout, content-visibility and resize observers", "View transition operations",
                 "Update intersection observations", "Paint")
OBSERVERS = ("Synthetic mouse move event", "Coalesced input move flusher", "Smooth scroll animation", "Smooth scroll (MSD) animation", "Accessibility notifications",
             "L10n mutations", "Waiting for paint")
POINTS = ("n0", "osr", "redir", "reply", "sent", "ch", "cre", "tree", "di", "dcl", "load")
STEP_NAMES = {"osr": "request->parent OnStart", "redir": "OnStart->redirect sent", "reply": "redirect->content reply", "sent": "reply->document sent",
              "ch": "sent->read by content", "cre": "read->window created", "tree": "window->first DOM ops", "di": "first ops->interactive", "dcl": "interactive->DCL",
              "load": "DCL->load"}
WINDOWS = (("n0", "osr"), ("osr", "cre"), ("cre", "di"), ("di", "dcl"), ("dcl", "load"), ("n0", "load"))
GROUPS = ("page", "parent", "draw", "vsync", "html5", "other")


def _all(profile: Dict[str, Any]) -> Iterator[Tuple[float, Dict[str, Any]]]:
    """Every thread with the epoch ms its times start from: each process counts from its own start."""
    start = float(profile.get("meta", {}).get("startTime", 0.0))
    for thread in profile.get("threads", []):
        yield start, thread
    for process in profile.get("processes", []):
        yield from _all(process)


def _rows(base: float, thread: Dict[str, Any]) -> List[Tuple[float, Optional[float], str, Dict[str, Any]]]:
    table = thread.get("markers") or {}
    if not table.get("data"):
        return []
    schema, strings = table["schema"], thread["stringTable"]
    name_at, start_at, end_at, phase_at, data_at = [schema[key] for key in ("name", "startTime", "endTime", "phase", "data")]
    out: List[Tuple[float, Optional[float], str, Dict[str, Any]]] = []
    begun: Dict[str, List[Tuple[float, Any]]] = defaultdict(list)
    for row in table["data"]:
        name, phase, start, end = strings[row[name_at]], row[phase_at], row[start_at], row[end_at]
        data = row[data_at] if len(row) > data_at else None
        if phase == 2:
            begun[name].append((start, data))
            continue
        if phase == 3:
            if not begun[name]:
                continue
            start, first = begun[name].pop()
            data = data or first
        if start is None:
            continue
        out.append((base + start, base + end if end else None, name, data if isinstance(data, dict) else {}))
    out.sort(key=lambda row: row[0])
    return out


def _group(name: str) -> str:
    if "Vsync" in name:
        return "vsync"
    if name.startswith(("Renderer", "SwComposite", "Compositor", "WRRender", "WRScene", "WRWorker")):
        return "draw"
    if name.startswith("HTML5"):
        return "html5"
    return "other"


def _text(data: Dict[str, Any], strings: List[str]) -> str:
    text = data.get("name")
    text = strings[text] if isinstance(text, int) and 0 <= text < len(strings) else text
    return text if isinstance(text, str) else ""


def _reasons(text: str) -> str:
    """The reasons of a tick, only words of Mozilla's own lists."""
    found = [word for word in REASONS if word in text]
    if "HasPendingRenderingSteps(" in text:
        steps = text.split("HasPendingRenderingSteps(", 1)[1].split(")", 1)[0]
        found += ["step:" + word for word in STEPS_OF_TICK if word in steps]
    if "HasObservers (" in text:
        found += ["observer:" + word for word in OBSERVERS if word in text]
    return " + ".join(found) or "none of the lists"


def _busy(spans: List[Tuple[float, float]], start: float, end: float) -> float:
    """The union of the spans inside [start, end]."""
    total, reached = 0.0, start
    for a, z in sorted(spans):
        a, z = max(a, reached), min(z, end)
        if z > a:
            total, reached = total + z - a, z
    return total


class _Samples:
    """The samples of one thread: time, CPU since the one before, category of the innermost frame that has one."""

    def __init__(self, base: float, thread: Dict[str, Any], categories: List[str]) -> None:
        table = thread.get("samples") or {}
        rows = table.get("data") or []
        self.times: List[float] = []
        self.cpu: List[float] = []
        self.kind: List[str] = []
        if not rows:
            return
        schema = table["schema"]
        stack_at, time_at, cpu_at = schema["stack"], schema["time"], schema.get("threadCPUDelta")
        stacks, frames = thread["stackTable"], thread["frameTable"]
        prefix_at, frame_at, category_at = stacks["schema"]["prefix"], stacks["schema"]["frame"], frames["schema"]["category"]
        memo: Dict[int, str] = {}
        for row in rows:
            stack = row[stack_at] if len(row) > stack_at else None
            walked, kind = [], "no stack"
            while stack is not None:
                if stack in memo:
                    kind = memo[stack]
                    break
                walked.append(stack)
                entry = stacks["data"][stack]
                frame = frames["data"][entry[frame_at]]
                category = frame[category_at] if len(frame) > category_at else None
                if category is not None:
                    kind = categories[category]
                    break
                stack = entry[prefix_at]
            for one in walked:
                memo[one] = kind
            self.times.append(base + row[time_at])
            self.cpu.append(float(row[cpu_at] or 0) if cpu_at is not None and len(row) > cpu_at else 0.0)
            self.kind.append(kind)

    def span(self, start: float, end: float) -> Tuple[float, Counter]:
        first, last = bisect.bisect_right(self.times, start), bisect.bisect_right(self.times, end)
        return sum(self.cpu[first:last]), Counter(self.kind[first:last])

    def rates(self) -> List[float]:
        return [self.cpu[i] / (self.times[i] - self.times[i - 1]) for i in range(1, len(self.times)) if 0.7 <= self.times[i] - self.times[i - 1] <= 3.0 and self.cpu[i] > 0]


def _ipc(rows: List[Tuple[float, Optional[float], str, Dict[str, Any]]], message: str, pid: str, start: float, end: float) -> Optional[float]:
    for at, _, name, data in rows:
        if name == "IPC" and start <= at <= end and str(data.get("messageType", "")).endswith(message) and str(data.get("otherPid")) == pid \
                and data.get("side") == "parent" and data.get("phase") == "endpoint":
            return at
    return None


def _profile(path: Path) -> List[Dict[str, Any]]:
    profile = json.loads(path.read_bytes())
    categories = [str(one.get("name")) for one in profile.get("meta", {}).get("categories", [])]
    parents: List[Tuple[float, Dict[str, Any]]] = []
    pages: List[Tuple[float, Dict[str, Any]]] = []
    others: List[Tuple[str, float, Dict[str, Any]]] = []
    for base, thread in _all(profile):
        name = str(thread.get("name"))
        if name == "GeckoMain" and thread.get("processName") == "Parent Process":
            parents.append((base, thread))
        elif name == "GeckoMain" and thread.get("processName") == "GPU Process":
            others.append(("draw", base, thread))
        elif name == "GeckoMain":
            pages.append((base, thread))
        else:
            others.append((_group(name), base, thread))
    if not parents:
        raise RuntimeError("no main thread of the parent in the profile")
    print("   drawing and vsync threads by process: %s" % dict(Counter(
        "%s/%s" % (thread.get("processName"), group) for group, _, thread in others if group in ("draw", "vsync"))))
    parent = _rows(*parents[0])
    strings = parents[0][1]["stringTable"]
    ticks = [(at, end if end else at, _reasons(_text(data, strings))) for at, end, name, data in parent if name == "RefreshDriverTick"]
    draw: List[Tuple[float, float]] = []
    for group, base, thread in others:
        if group == "draw":
            draw += [(at, end) for at, end, _, _ in _rows(base, thread) if end and end - at > 0.02]
    parent_samples = _Samples(parents[0][0], parents[0][1], categories) if PART == "cpu" else None
    other_samples = [(group, _Samples(base, thread, categories)) for group, base, thread in others] if PART == "cpu" else []
    loads: List[Dict[str, Any]] = []
    for base, thread in pages:
        rows = _rows(base, thread)
        names = thread.get("stringTable", [])
        marks = []
        for at, _, _, data in rows:
            if data.get("type") == "UserTiming" and _text(data, names).startswith("nav|"):
                parts = [float(part) for part in _text(data, names).split("|")[1:]]
                marks.append((at - parts[0], parts[1:]))
        if not marks:
            continue
        pid = str(thread.get("pid"))
        page_samples = _Samples(base, thread, categories) if PART == "cpu" else None
        for origin, (response_end, dcl, load) in marks:
            point: Dict[str, Optional[float]] = {"n0": origin, "dcl": origin + dcl, "load": origin + load}
            resp, end = origin + response_end, origin + load

            def first(name: str, key: str = "", value: Any = None, after: float = origin) -> Optional[Tuple[float, Optional[float], str, Dict[str, Any]]]:
                for row in rows:
                    if row[2] == name and after <= row[0] <= end and (not key or row[3].get(key) == value):
                        return row
                return None

            interactive = first("Navigation::DOMInteractive")
            point["di"] = interactive[0] if interactive else None
            uid = interactive[3].get("innerWindowID") if interactive else None
            osr = next((at for at, _, name, _ in parent if name == "nsHttpChannel::OnStartRequest" and origin <= at <= (point["di"] or end)), None)
            point["osr"] = osr
            until = point["di"] or end
            point["redir"] = _ipc(parent, "Msg_RedirectToRealChannel", pid, origin, until)
            point["reply"] = _ipc(parent, "Reply_RedirectToRealChannel", pid, origin, until)
            point["sent"] = _ipc(parent, "PHttpBackgroundChannel::Msg_OnStartRequest", pid, origin, until)
            channel = first("ChannelEvent", after=point["sent"] or origin)
            point["ch"] = channel[0] if channel else None
            created = next((row for row in rows if row[2] == "DOMEvent" and origin <= row[0] <= end and row[3].get("eventType") == "DOMWindowCreated"
                            and row[3].get("innerWindowID") == uid), None)
            point["cre"] = created[0] if created else None
            operations = first("HTMLParserTreeOps", "innerWindowID", uid)
            point["tree"] = operations[0] if operations else None
            inside = [(at, z, why) for at, z, why in ticks if origin <= at < end]
            one: Dict[str, Any] = {
                "at": point, "resp_load": load - response_end, "resp_dcl": dcl - response_end,
                "parent_ticks": len(inside), "parent_tick_ms": sum(z - at for at, z, _ in inside), "parent_offsets": [at - origin for at, _, _ in inside][:3],
                "parent_core": sum(point["osr"] is not None and point["di"] is not None and point["osr"] <= at < point["di"] for at, _, _ in ticks), "parent_before": sum(origin - 300 <= at < origin for at, _, _ in ticks),
                "parent_why": [why for _, _, why in inside], "parent_why_before": [why for at, _, why in ticks if origin - 300 <= at < origin][-3:],
                "page_ticks": sum(resp <= at <= end for at, _, name, _ in rows if name == "RefreshDriverTick"),
                "draw_ms": _busy(draw, origin, end),
            }
            if PART == "cpu":
                windows = {}
                for a, z in WINDOWS:
                    if point.get(a) is None or point.get(z) is None:
                        continue
                    cpu: Dict[str, float] = defaultdict(float)
                    kinds: Dict[str, Counter] = {"page": Counter(), "parent": Counter()}
                    for group, samples in [("page", page_samples), ("parent", parent_samples)] + other_samples:
                        spent, seen = samples.span(point[a], point[z])
                        cpu[group] += spent
                        if group in kinds:
                            kinds[group].update(seen)
                    windows[a + "->" + z] = {"ms": point[z] - point[a], "cpu": dict(cpu), "kinds": {k: dict(v) for k, v in kinds.items()}}
                one["windows"] = windows
            loads.append(one)
    if PART == "cpu":
        rates = []
        for samples in [parent_samples] + [_Samples(base, thread, categories) for base, thread in pages]:
            rates += samples.rates()
        full = sorted(rates)[int(0.99 * (len(rates) - 1))] if rates else 0.0
        for one in loads:
            for window in one["windows"].values():
                window["cpu"] = {k: (v / full if full else 0.0) for k, v in window["cpu"].items()}
    return loads


def _resolution() -> float:
    finest, coarsest, now = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_ulong()
    ctypes.windll.ntdll.NtQueryTimerResolution(ctypes.byref(coarsest), ctypes.byref(finest), ctypes.byref(now))
    return now.value / 10000.0


def _med(values: List[float]) -> str:
    return "%.2f" % statistics.median(values) if values else "-"


def _avg(values: List[float]) -> str:
    return "%.2f" % statistics.mean(values) if values else "-"


def _report_marks(names: Tuple[str, ...], loads: Dict[str, List[Dict[str, Any]]]) -> None:
    def table(title: str, lines: List[Tuple[str, List[str]]]) -> None:
        print("-- %s" % title)
        print("   %-32s %s" % ("", " ".join("%12s" % arm for arm in names)))
        for label, cells in lines:
            print("   %-32s %s" % (label, " ".join("%12s" % cell for cell in cells)))

    def step(arm: str, a: str, z: str) -> List[float]:
        return [one["at"][z] - one["at"][a] for one in loads[arm] if one["at"].get(a) is not None and one["at"].get(z) is not None]

    table("n loads", [("n", [str(len(loads[arm])) for arm in names])])
    table("phases, median ms (from the point before)", [(STEP_NAMES[z], ["%s/%d" % (_med(step(arm, a, z)), len(step(arm, a, z))) for arm in names])
                                                        for a, z in zip(POINTS, POINTS[1:])])
    table("totals, median ms", [("OnStart->interactive", [_med(step(arm, "osr", "di")) for arm in names]),
                                ("navStart->DCL", [_med(step(arm, "n0", "dcl")) for arm in names]),
                                ("navStart->load", [_med(step(arm, "n0", "load")) for arm in names]),
                                ("responseEnd->load", [_med([one["resp_load"] for one in loads[arm]]) for arm in names]),
                                ("responseEnd->DCL", [_med([one["resp_dcl"] for one in loads[arm]]) for arm in names])])
    for label, key in (("navStart->load", None), ("responseEnd->load", "resp_load")):
        def value(one: Dict[str, Any]) -> float:
            return one[key] if key else one["at"]["load"] - one["at"]["n0"]

        lines = []
        for least, most in ((0, 0), (1, 1), (2, 99)):
            picked = {arm: [value(one) for one in loads[arm] if least <= one["parent_ticks"] <= most] for arm in names}
            lines.append(("parent ticks %s: mean (n)" % (str(least) if least == most else "2+"), ["%s (%d)" % (_avg(picked[arm]), len(picked[arm])) for arm in names]))
        lines.append(("all: mean", [_avg([value(one) for one in loads[arm]]) for arm in names]))
        table("%s by the ticks of the parent in [navStart, load]" % label, lines)
    lines = []
    for with_one in (False, True):
        picked = {arm: [one["at"]["di"] - one["at"]["osr"] for one in loads[arm]
                        if one["at"].get("di") is not None and one["at"].get("osr") is not None and bool(one["parent_core"]) == with_one] for arm in names}
        word = "with" if with_one else "without"
        lines.append(("%s a tick: mean (n)" % word, ["%s (%d)" % (_avg(picked[arm]), len(picked[arm])) for arm in names]))
        lines.append(("%s a tick: median" % word, [_med(picked[arm]) for arm in names]))
    table("OnStart->interactive by a tick of the parent between the two", lines)
    table("the drawing inside a load, means", [("parent ticks in [navStart,load]", [_avg([one["parent_ticks"] for one in loads[arm]]) for arm in names]),
                                              ("their ms", [_avg([one["parent_tick_ms"] for one in loads[arm]]) for arm in names]),
                                              ("first tick after navStart, median", [_med([one["parent_offsets"][0] for one in loads[arm] if one["parent_offsets"]]) for arm in names]),
                                              ("second tick, median", [_med([one["parent_offsets"][1] for one in loads[arm] if len(one["parent_offsets"]) > 1]) for arm in names]),
                                              ("parent ticks in the 300 ms before", [_avg([one["parent_before"] for one in loads[arm]]) for arm in names]),
                                              ("page ticks in [responseEnd,load]", [_avg([one["page_ticks"] for one in loads[arm]]) for arm in names]),
                                              ("busy ms of the drawing threads", [_avg([one["draw_ms"] for one in loads[arm]]) for arm in names])])
    for arm in names:
        print("-- reasons of the parent's ticks, %s: inside %s | before %s" % (
            arm, Counter(why for one in loads[arm] for why in one["parent_why"]).most_common(5),
            Counter(why for one in loads[arm] for why in one["parent_why_before"]).most_common(5)))


def _report_cpu(names: Tuple[str, ...], loads: Dict[str, List[Dict[str, Any]]]) -> None:
    for a, z in WINDOWS:
        key = a + "->" + z
        print("-- window %s: wall ms and CPU ms per load by group of threads (mean)" % key)
        print("   %-12s %s" % ("", " ".join("%12s" % arm for arm in names)))
        got = {arm: [one["windows"][key] for one in loads[arm] if key in one["windows"]] for arm in names}
        print("   %-12s %s" % ("n", " ".join("%12d" % len(got[arm]) for arm in names)))
        print("   %-12s %s" % ("wall", " ".join("%12s" % _avg([w["ms"] for w in got[arm]]) for arm in names)))
        for group in GROUPS:
            print("   %-12s %s" % (group, " ".join("%12s" % _avg([w["cpu"].get(group, 0.0) for w in got[arm]]) for arm in names)))
        for group in ("page", "parent"):
            for arm in names:
                total: Counter = Counter()
                for window in got[arm]:
                    total.update(window["kinds"].get(group, {}))
                count = sum(total.values())
                if count:
                    print("   samples of %s, %s: %s" % (group, arm, ", ".join("%s %d%%" % (k, round(100 * v / count)) for k, v in total.most_common(5))))


def _launch(arm: str, binary: str, env: Dict[str, str], away: Path) -> Any:
    from _retail_reference import retail_executable

    if arm.startswith("ours"):
        if arm in vp.EXTRA:
            env = dict(env, PROBE_PREFS=json.dumps(vp.EXTRA[arm]))
        one = _Mine(binary, env, away)
        print("%s: layout.frame_rate %s" % (arm, one.ready["frame_rate"]))
    elif arm == "retailjob":
        one = vp._Twin(retail_executable(), {}, env)
    else:
        one = _HiddenTwin(retail_executable() if arm == "retail" else binary, vp.EXTRA.get(arm, {}), env)
    return one


def _where(arm: str, one: Any, before: int) -> None:
    """The proof of the position: how many windows of a browser the launch added to the desktop of the job, and how many its own desktop holds."""
    display = getattr(one, "display", None)
    print("%s: windows added to the desktop of the job %d, on its own desktop %s" % (
        arm, desk.browser_windows() - before, desk.browser_windows(display._handle) if display is not None else "-"))


class _HiddenTwin(vp._Twin):
    """``vp._Twin``, its browser on a hidden desktop of its own, as ours is."""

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
            self.session = desk.hidden_session(executable, CASES[CASE][0], {**vp.PREFS, **extra, **RETAIL_FOCUS_PREFS}, self.display.name)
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


class _Mine(vp._Ours):
    def __init__(self, binary: str, env: Dict[str, str], cwd: Path) -> None:
        self.process = subprocess.Popen([sys.executable, "-u", str(Path(__file__).resolve()), binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONPATH=str(TESTS), **env), cwd=str(cwd))
        self.ready = self._answer()


def test_probe_the_parent_inside_the_load(firefox_binary, monkeypatch):
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _Site
    from test_probe_load_arms_e2e import FRAMES, _launch_that_says_why

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    _launch_that_says_why(monkeypatch)
    names = tuple(os.environ.get("PROBE_ARMS", ",".join(ARMS)).split(","))
    machine = os.environ.get("PROBE_MACHINE", "0")
    rounds = int(os.environ.get("PROBE_ROUNDS", "20"))
    raw = Path(tempfile.mkdtemp(prefix="invpw-profiles-"))          # never uploaded
    loads: Dict[str, List[Dict[str, Any]]] = {arm: [] for arm in names}

    with tempfile.TemporaryDirectory(prefix="invpw-arms-", ignore_cleanup_errors=True) as away:
        def measured(arm: str, one: Any, profile: Path) -> None:
            try:
                one.close(profile)
                loads[arm] += _profile(profile)
            except Exception as error:      # noqa: BLE001
                print("arm %s, profile: %s %s" % (arm, type(error).__name__, str(error)[:200]))
            finally:
                profile.unlink(missing_ok=True)

        if PART == "marks":
            idle = []
            for _ in range(400):
                idle.append(_resolution())
                time.sleep(0.005)
            print("system timer resolution with no browser of the probe: finest %.3f ms, median %.3f ms" % (min(idle), statistics.median(idle)))
            with _Site(head=vp.MARK + FRAMES) as site:
                for arm in names:
                    try:
                        before = desk.browser_windows()
                        one = _launch(arm, firefox_binary, {}, Path(away))
                        try:
                            seen: List[float] = []
                            done = threading.Event()

                            def watch() -> None:
                                while not done.is_set():
                                    seen.append(_resolution())
                                    time.sleep(0.005)

                            watcher = threading.Thread(target=watch, daemon=True)
                            watcher.start()
                            try:
                                for _ in range(3):
                                    one.ask("load", site.url("/page"))
                                _where(arm, one, before)
                            finally:
                                done.set()
                                watcher.join(5)
                            print("system timer resolution while %s loads alone: finest %.3f ms, median %.3f ms" % (arm, min(seen), statistics.median(seen)))
                        finally:
                            one.close()
                    except Exception as error:      # noqa: BLE001
                        print("resolution, arm %s: %s %s" % (arm, type(error).__name__, str(error)[:200]))
            sites = {arm: _Site(head=vp.MARK + FRAMES) for arm in names}    # every browser open, alternated
            for site in sites.values():
                site.__enter__()
            alive: Dict[str, Any] = {}
            try:
                for arm in names:
                    try:
                        alive[arm] = _launch(arm, firefox_binary, dict(MARKS, MOZ_PROFILER_SHUTDOWN=str(raw / (arm + ".json"))), Path(away))
                    except Exception as error:      # noqa: BLE001
                        print("arm %s not started: %s %s" % (arm, type(error).__name__, str(error)[:200]))
                orders = [names[turn:] + names[:turn] for turn in range(len(names))]
                orders += [tuple(reversed(order)) for order in orders]
                for turn in range(rounds):
                    for arm in orders[turn % len(orders)]:
                        if arm in alive:
                            try:
                                alive[arm].ask("load", sites[arm].url("/page"))
                            except Exception as error:      # noqa: BLE001
                                print("arm %s failed a load: %s %s" % (arm, type(error).__name__, str(error)[:200]))
                                alive.pop(arm).close()
            finally:
                for arm, one in alive.items():
                    measured(arm, one, raw / (arm + ".json"))
                for site in sites.values():
                    site.__exit__(None, None, None)
        else:
            for block in range(2):
                for arm in (names if block == 0 else tuple(reversed(names))):
                    with _Site(head=vp.MARK + FRAMES) as site:
                        profile = raw / ("%s-%d.json" % (arm, block))
                        try:
                            one = _launch(arm, firefox_binary, dict(CPU, MOZ_PROFILER_SHUTDOWN=str(profile)), Path(away))
                        except Exception as error:      # noqa: BLE001
                            print("arm %s not started: %s %s" % (arm, type(error).__name__, str(error)[:200]))
                            continue
                        try:
                            for _ in range(rounds // 2):
                                one.ask("load", site.url("/page"))
                        except Exception as error:      # noqa: BLE001
                            print("arm %s failed a load: %s %s" % (arm, type(error).__name__, str(error)[:200]))
                        finally:
                            measured(arm, one, profile)

    print("##### machine %s part %s" % (machine, PART))
    (_report_marks if PART == "marks" else _report_cpu)(names, loads)
    out = Path(os.environ.get("PROBE_OUT") or tempfile.mkdtemp())
    out.mkdir(parents=True, exist_ok=True)
    (out / ("%s-%s.json" % (PART, machine))).write_text(json.dumps(loads), encoding="utf-8")
    assert any(loads.values()), "no load was found in any profile"


if __name__ == "__main__":
    import invisible_core.environment as environment

    environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + ("MOZ_PROFILER_STARTUP_INTERVAL",)
    vp._arm(sys.argv[1])
