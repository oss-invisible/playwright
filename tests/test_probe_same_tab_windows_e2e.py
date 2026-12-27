"""A measure on a branch of its own, never merged: the second ``goto`` of the long page on Windows, on retail and on ours with a window on the hidden
desktop and with a window on the desktop of the job, with the priority and the throttling of every process of each browser while it loads.

The gesture is the one of ``_load`` of the long page, same tab. Each browser of ours runs in a process of its own: ``python <this file> <firefox> <headless>``.
"""
from __future__ import annotations

import ctypes
import itertools
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import psutil
import pytest

pytestmark = pytest.mark.e2e

TESTS = Path(__file__).resolve().parent
ROUNDS = 24
ROLES = ("tab", "gpu", "rdd", "socket", "utility", "forkserver")
READ = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {v: [n.fetchStart, n.requestStart, n.responseStart, n.responseEnd, n.domInteractive, n.domContentLoadedEventEnd, n.loadEventEnd],
          vis: document.visibilityState, focus: document.hasFocus(), gap: window.probe.gap}; })()"""


class _Throttle(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]


class _Memory(ctypes.Structure):
    _fields_ = [("MemoryPriority", ctypes.c_ulong)]


def _kernel():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel.GetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel


def _information(pid: int) -> Dict[str, str]:
    """The power throttling state and the memory priority of a process, or the error the system answers."""
    if sys.platform != "win32":
        return {"throttle": "-", "memory": "-"}
    kernel = _kernel()
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return {"throttle": "open-%d" % ctypes.get_last_error(), "memory": "-"}
    try:
        out = {}
        state = _Throttle(1, 0, 0)
        if kernel.GetProcessInformation(handle, 4, ctypes.byref(state), ctypes.sizeof(state)):
            out["throttle"] = "control=%d,state=%d" % (state.ControlMask, state.StateMask)
        else:
            out["throttle"] = "err%d" % ctypes.get_last_error()
        memory = _Memory(0)
        if kernel.GetProcessInformation(handle, 0, ctypes.byref(memory), ctypes.sizeof(memory)):
            out["memory"] = str(memory.MemoryPriority)
        else:
            out["memory"] = "err%d" % ctypes.get_last_error()
        return out
    finally:
        kernel.CloseHandle(handle)


def _foreground() -> int:
    if sys.platform != "win32":
        return 0
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = ctypes.c_void_p
    user.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    pid = ctypes.c_ulong(0)
    user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


def _role(process: "psutil.Process") -> str:
    line = process.cmdline()
    if "-contentproc" not in line:
        return "parent"
    return line[-1] if line[-1] in ROLES else "other"


class _Sampler(threading.Thread):
    """What each process of one browser is set to, every 25 ms: ``mains`` are the processes of the browser that no content process of it started."""

    def __init__(self, mains: List[int]) -> None:
        super().__init__(daemon=True)
        self.mains = mains
        self.done = threading.Event()
        self.seen: Dict[int, Dict[str, Any]] = {}
        self.cpu: Dict[int, float] = {}
        self.foreground: set = set()

    def _family(self) -> Dict[int, "psutil.Process"]:
        out: Dict[int, "psutil.Process"] = {}
        for pid in self.mains:
            try:
                main = psutil.Process(pid)
                out[pid] = main
                for child in main.children(recursive=True):
                    out[child.pid] = child
            except psutil.Error:
                pass
        return out

    def _look(self, family: Dict[int, "psutil.Process"]) -> None:
        for pid, process in family.items():
            try:
                row = self.seen.get(pid)
                if row is None:
                    row = self.seen[pid] = {"role": _role(process), "nice": set(), "io": set(), "throttle": set(), "memory": set(), "cpu": 0.0}
                    times = process.cpu_times()
                    self.cpu[pid] = times.user + times.system
                row["nice"].add(int(process.nice()))
                if sys.platform == "win32":
                    row["io"].add(int(process.ionice()))
                information = _information(pid)
                row["throttle"].add(information["throttle"])
                row["memory"].add(information["memory"])
                times = process.cpu_times()
                row["cpu"] = times.user + times.system - self.cpu[pid]
            except psutil.Error:
                pass
        front = _foreground()
        self.foreground.add(front in family)

    def run(self) -> None:
        family, turn = self._family(), 0
        while not self.done.is_set():
            if turn % 8 == 7:
                family = self._family()
            self._look(family)
            turn += 1
            self.done.wait(0.025)
        self._look(self._family())

    def stop(self) -> Dict[str, Any]:
        self.done.set()
        self.join(30)
        rows = [{"role": row["role"], "nice": sorted(row["nice"]), "io": sorted(row["io"]), "throttle": sorted(row["throttle"]), "memory": sorted(row["memory"]),
                 "cpu": round(row["cpu"] * 1000)} for row in self.seen.values()]
        return {"processes": rows, "foreground": sorted(self.foreground)}


def _one_load(driver: Any, url: str, mains: List[int]) -> Dict[str, Any]:
    from _waits import wait_until
    from _window_origin import DEADLINE_S
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

    with _new_window(driver) as page:
        page.goto(url)
        if page.kind == "ours":
            page.move(960, 540)
        wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
        sampler = _Sampler(mains)
        sampler.start()
        page.goto(url)
        wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
        read = page.eval(READ)
        read.update(sampler.stop())
    return read


def _mains(executable: str) -> List[int]:
    """The running processes of ``executable`` that are not content processes."""
    want = os.path.normcase(os.path.realpath(executable))
    out = []
    for process in psutil.process_iter(["exe", "cmdline"]):
        exe = process.info.get("exe")
        if exe and os.path.normcase(os.path.realpath(exe)) == want and "-contentproc" not in (process.info.get("cmdline") or []):
            out.append(process.pid)
    return out


def _arm(binary: str, headless: str) -> None:
    from invisible_playwright import InvisiblePlaywright

    import _lab_egress
    from _retail_reference import PlaywrightDriver
    from _window_origin import CASES
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))
    dpr, panel = CASES[CASE]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    try:
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=headless == "1", humanize=False) as browser:
            driver = PlaywrightDriver(browser.new_context().new_page(), None)
            print("ARM " + json.dumps({"ready": True}), flush=True)
            for line in sys.stdin:
                ask = json.loads(line)
                print("ARM " + json.dumps(_one_load(driver, ask["url"], ask["mains"])), flush=True)
    finally:
        patch.undo()


class _Ours:
    def __init__(self, binary: str, headless: bool, cwd: Path) -> None:
        env = dict(os.environ, PYTHONPATH=str(TESTS))
        self.process = subprocess.Popen([sys.executable, "-u", str(Path(__file__).resolve()), binary, "1" if headless else "0"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env, cwd=str(cwd))
        self.timer = None
        self.answer()

    def answer(self) -> Dict[str, Any]:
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

    def load(self, url: str, mains: List[int]) -> Dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps({"url": url, "mains": mains}) + "\n")
        self.process.stdin.flush()
        return self.answer()

    def close(self) -> None:
        if self.process.poll() is None:
            assert self.process.stdin is not None
            try:
                self.process.stdin.close()
                self.process.wait(120)
            except (OSError, subprocess.TimeoutExpired):
                self.process.kill()


def _trim(values: List[float]) -> float:
    ordered = sorted(values)
    cut = len(ordered) // 10
    return statistics.mean(ordered[cut:len(ordered) - cut])


def _intervals(v: List[float]) -> Dict[str, float]:
    fetch, request, start, end, interactive, dcl, load = v
    return {"fetch>request": request - fetch, "request>response": start - request, "response>end": end - start, "end>interactive": interactive - end,
            "interactive>dcl": dcl - interactive, "dcl>load": load - dcl, "end>dcl": dcl - end, "end>load": load - end}


def _report(label: str, loads: Dict[str, List[Dict[str, Any]]]) -> None:
    print("=== %s" % label)
    for arm, read in loads.items():
        parts = [_intervals(one["v"]) for one in read]
        print("%-8s n=%d " % (arm, len(read)) + " | ".join("%s med %.1f mean %.1f" % (key, statistics.median([p[key] for p in parts]), _trim([p[key] for p in parts])) for key in parts[0]))
        print("%-8s visibility=%s focus=%s browser-owns-foreground=%s gap med %.1f" % (
            arm, sorted({one["vis"] for one in read}), sorted({one["focus"] for one in read}), sorted({flag for one in read for flag in one["foreground"]}),
            statistics.median([one["gap"] for one in read])))
        for role in ("parent",) + ROLES + ("other",):
            rows = [row for one in read for row in one["processes"] if row["role"] == role]
            if not rows:
                continue
            values = {key: sorted({value for row in rows for value in row[key]}) for key in ("nice", "io", "throttle", "memory")}
            busy = [max([row for row in one["processes"] if row["role"] == role], key=lambda row: row["cpu"], default=None) for one in read]
            busy = [row for row in busy if row is not None]
            print("%-8s %-10s processes/load %.1f all: nice=%s io=%s throttle=%s memory=%s | busiest: nice=%s throttle=%s cpu_ms med %.0f" % (
                arm, role, len(rows) / len(read), values["nice"], values["io"], values["throttle"], values["memory"],
                sorted({value for row in busy for value in row["nice"]}), sorted({value for row in busy for value in row["throttle"]}),
                statistics.median([row["cpu"] for row in busy])))


def test_probe_the_same_tab_load_with_a_hidden_and_a_visible_window(firefox_binary, monkeypatch):
    from _retail_reference import RetailDriver, RetailSession, retail_executable
    from _stock_twin import RETAIL_FOCUS_PREFS
    from _window_origin import CASES
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _Site

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    machine = os.environ.get("PROBE_MACHINE", "0")
    loads: Dict[str, List[Dict[str, Any]]] = {"retail": [], "hidden": [], "visible": []}
    sites = {name: _Site() for name in loads}
    arms: Dict[str, _Ours] = {}
    mains: Dict[str, List[int]] = {}
    started = time.monotonic()
    for site in sites.values():
        site.__enter__()
    session = RetailSession(retail_executable(), CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS)
    try:
        session.__enter__()
        try:
            retail = RetailDriver(session)
            mains["retail"] = _mains(retail_executable())
            with tempfile.TemporaryDirectory(prefix="invpw-prio-", ignore_cleanup_errors=True) as away:
                known: List[int] = []
                for name in (("hidden", "visible") if int(machine) % 2 else ("visible", "hidden")):
                    arms[name] = _Ours(str(firefox_binary), name == "hidden", Path(away))
                    mains[name] = [pid for pid in _mains(str(firefox_binary)) if pid not in known]
                    known += mains[name]
                print("processes of each browser at the start: %s" % {name: len(value) for name, value in mains.items()}, flush=True)
                assert all(mains.values()), mains
                orders = list(itertools.permutations(loads))
                for round_ in range(ROUNDS):
                    for name in orders[round_ % len(orders)]:
                        url = sites[name].url("/page")
                        loads[name].append(_one_load(retail, url, mains[name]) if name == "retail" else arms[name].load(url, mains[name]))
                    if round_ % 6 == 5:
                        _report("machine %s after %d rounds, %.0f s" % (machine, round_ + 1, time.monotonic() - started), loads)
                        sys.stdout.flush()
                for arm in arms.values():
                    arm.close()
        finally:
            session.__exit__(None, None, None)
    finally:
        for arm in arms.values():
            arm.close()
        for site in sites.values():
            site.__exit__(None, None, None)
    out = Path(os.environ.get("PROBE_OUT") or tempfile.gettempdir())
    out.mkdir(parents=True, exist_ok=True)
    (out / ("prio-%s.json" % machine)).write_text(json.dumps(loads), encoding="utf-8")


if __name__ == "__main__":
    _arm(*sys.argv[1:])
