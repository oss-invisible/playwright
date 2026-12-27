"""A measure on a branch of its own, never merged: the load of the long page on retail and on ours with one piece taken out at a time.

Arms, alternated on one machine:
  retail      Firefox 162.0.2 driven by Marionette
  ours        the browser of the run, as it is
  nocopy      a copy of it that keeps no copy of any response body
  nolistener  a copy of it that puts no listener of the automation on the channel of a document
  plain       the browser of the run driven by Marionette, with no automation of ours in it
  plainprefs  the same with the prefs the launcher gives ours

``PROBE_GESTURE`` is ``same`` (the second ``goto`` of the page already open) or ``new`` (the first load of a new window).
Each browser of ours driven by the client runs in a process of its own: ``python <this file> <firefox> <gesture>``.
"""
from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.e2e

TESTS = Path(__file__).resolve().parent
ROUNDS = 16
READ = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {v: [n.fetchStart, n.requestStart, n.responseStart, n.responseEnd, n.domInteractive, n.domContentLoadedEventEnd, n.loadEventEnd],
          gap: window.probe.gap}; })()"""
FILE = "modules/juggler/NetworkObserver.js"
MARK = ("{ try { const f = Cc['@mozilla.org/file/local;1'].createInstance(Ci.nsIFile); f.initWithPath(%s); if (!f.exists()) f.create(0, 420); }"
        " catch (e) { Cu.reportError(e); } }")
EDITS = {
    "nocopy": ("  _keepBody() {\n",
               "  _keepBody() {\n    if (!this.probeMarked) { this.probeMarked = 1; @MARK@ }\n    return null;\n"),
    "nolistener": ("this._originalListener = httpChannel.setNewListener(this);",
                   "if (httpChannel.isMainDocumentChannel) @MARK@\n    else this._originalListener = httpChannel.setNewListener(this);"),
}


def _load(driver: Any, url: str, gesture: str) -> Dict[str, Any]:
    from _waits import wait_until
    from _window_origin import DEADLINE_S
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

    with _new_window(driver) as page:
        page.goto(url)
        if page.kind == "ours":
            page.move(960, 540)
        if gesture == "same":
            wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
            page.goto(url)
        wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
        return page.eval(READ)


def _arm(binary: str, gesture: str) -> None:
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
        launcher = InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=True, humanize=False)
        with launcher as browser:
            driver = PlaywrightDriver(browser.new_context().new_page(), None)
            print("ARM " + json.dumps({"ready": True, "prefs": launcher._build_prefs()}), flush=True)
            for line in sys.stdin:
                print("ARM " + json.dumps(_load(driver, json.loads(line)["url"], gesture)), flush=True)
    finally:
        patch.undo()


class _Ours:
    def __init__(self, binary: str, gesture: str, env: Dict[str, str], cwd: Path) -> None:
        self.process = subprocess.Popen([sys.executable, "-u", str(Path(__file__).resolve()), binary, gesture], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONPATH=str(TESTS), **env), cwd=str(cwd))
        self.ready = self.answer()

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

    def load(self, url: str) -> Dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps({"url": url}) + "\n")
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


def _variant(binary: Path, arm: str, away: Path) -> Dict[str, Any]:
    """A copy of the browser with one edit of the automation, sealed as the original is, and the folder where its edit says it ran."""
    root = away / arm
    shutil.copytree(binary.parent, root, symlinks=True)
    old, new = EDITS[arm]
    omni = root / "omni.ja"
    if omni.exists():
        from invisible_core.jar import open_jar

        jar = open_jar(omni)
        names = sorted(jar.names())
        source = jar.read(FILE).decode("utf-8")
    else:
        source = (root / FILE).read_text(encoding="utf-8")
    count = source.count(old)
    if count != 1:
        raise RuntimeError("the text the arm %s replaces appears %d times" % (arm, count))
    mark = away / ("mark-%s" % arm)
    mark.mkdir()
    edited = source.replace(old, new.replace("@MARK@", MARK % json.dumps(str(mark / arm))))
    print("variant %s: omni.ja %s, in it %s, precompiled %d, loose file %s" % (
        arm, omni.exists(), [n for n in names if "NetworkObserver" in n] if omni.exists() else None,
        sum(n.startswith(("jsloader", "jssubloader")) for n in names) if omni.exists() else 0, (root / FILE).exists()))
    if omni.exists():
        with zipfile.ZipFile(root / "omni.new", "w", zipfile.ZIP_STORED) as out:
            for name in names:
                if name == FILE:
                    out.writestr(name, edited.encode("utf-8"))
                elif "NetworkObserver" not in name:
                    out.writestr(name, jar.read(name))
        os.replace(root / "omni.new", omni)
    else:
        (root / FILE).write_text(edited, encoding="utf-8", newline="\n")
    program = root / binary.name
    seal = away / ("seal-%s.json" % arm)
    plan = json.loads((TESTS.parent / "probe" / "run.json").read_text(encoding="utf-8"))
    subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", str(program), "--tag", plan["tag"], "-o", str(seal)], check=True, stdout=subprocess.DEVNULL)
    return {"binary": str(program), "env": {"INVISIBLE_SEAL_FILE": str(seal), "INVPW_BINARY_PATH": str(program)}, "mark": mark / arm}


def _trim(values: List[float]) -> float:
    ordered = sorted(values)
    cut = len(ordered) // 10
    return statistics.mean(ordered[cut:len(ordered) - cut])


def _intervals(v: List[float]) -> Dict[str, float]:
    fetch, request, start, end, interactive, dcl, load = v
    return {"fetch>req": request - fetch, "req>resp": start - request, "resp>end": end - start, "end>inter": interactive - end,
            "inter>dcl": dcl - interactive, "dcl>load": load - dcl, "end>load": load - end, "dcl": dcl, "load": load}


def _report(label: str, loads: Dict[str, List[Dict[str, Any]]]) -> None:
    print("=== %s" % label)
    for arm, read in loads.items():
        if not read:
            continue
        parts = [_intervals(one["v"]) for one in read]
        print("%-10s n=%d " % (arm, len(read)) + " | ".join("%s %.1f/%.1f" % (key, statistics.median([p[key] for p in parts]), _trim([p[key] for p in parts])) for key in parts[0])
              + " | gap %.1f" % statistics.median([one["gap"] for one in read]))


def test_probe_the_load_with_one_piece_taken_out(firefox_binary, monkeypatch):
    from _retail_reference import RetailDriver, RetailSession, retail_executable
    from _stock_twin import RETAIL_FOCUS_PREFS
    from _window_origin import CASES
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _Site

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    gesture = os.environ.get("PROBE_GESTURE", "same")
    machine = os.environ.get("PROBE_MACHINE", "0")
    names = ("retail", "ours", "plainprefs", "nocopy", "nolistener", "plain")
    loads: Dict[str, List[Dict[str, Any]]] = {name: [] for name in names}
    orders = [names[turn:] + names[:turn] for turn in range(len(names))]
    orders += [tuple(reversed(order)) for order in orders]
    sites = {name: _Site() for name in names}
    for site in sites.values():
        site.__enter__()
    arms: Dict[str, Any] = {}
    sessions: Dict[str, Any] = {}
    marks: Dict[str, Path] = {}
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="invpw-arms-", ignore_cleanup_errors=True) as away:
            try:
                def twin(arm: str, executable: str, extra: Dict[str, Any]) -> None:
                    try:
                        session = RetailSession(executable, CASES[CASE][0], prefs=dict(extra, **RETAIL_FOCUS_PREFS))
                        session.__enter__()
                        sessions[arm] = session
                        arms[arm] = RetailDriver(session)
                    except Exception as error:      # noqa: BLE001
                        print("arm %s not started: %s" % (arm, type(error).__name__))

                twin("retail", retail_executable(), {})
                twin("plain", firefox_binary, {})
                for arm in ("ours", "nocopy", "nolistener"):
                    try:
                        if arm == "ours":
                            arms[arm] = _Ours(firefox_binary, gesture, {}, Path(away))
                        else:
                            variant = _variant(Path(firefox_binary), arm, Path(away))
                            arms[arm] = _Ours(variant["binary"], gesture, variant["env"], Path(away))
                            marks[arm] = variant["mark"]
                    except Exception as error:      # noqa: BLE001
                        print("arm %s not started: %s %s" % (arm, type(error).__name__, str(error)[:200]))
                if "ours" in arms:
                    twin("plainprefs", firefox_binary, arms["ours"].ready["prefs"])
                for turn in range(ROUNDS):
                    for name in orders[turn % len(orders)]:
                        if name not in arms:
                            continue
                        url = sites[name].url("/page")
                        try:
                            read = arms[name].load(url) if name in ("ours", "nocopy", "nolistener") else _load(arms[name], url, gesture)
                            loads[name].append(read)
                        except Exception as error:      # noqa: BLE001
                            print("arm %s failed a load: %s" % (name, type(error).__name__))
                            arms.pop(name)
                    if turn % 4 == 3:
                        _report("gesture %s machine %s after %d rounds, %.0f s, edits ran: %s" % (
                            gesture, machine, turn + 1, time.monotonic() - started, {arm: mark.exists() for arm, mark in marks.items()}), loads)
            finally:
                for arm in arms.values():
                    if isinstance(arm, _Ours):
                        arm.close()
                for session in sessions.values():
                    session.__exit__(None, None, None)
    finally:
        for site in sites.values():
            site.__exit__(None, None, None)
    out = Path(os.environ.get("PROBE_OUT", tempfile.mkdtemp()))
    out.mkdir(parents=True, exist_ok=True)
    (out / ("arms-%s-%s.json" % (gesture, machine))).write_text(json.dumps(loads), encoding="utf-8")
    assert loads["retail"] and loads["ours"], "no load was read on retail or on ours"


if __name__ == "__main__":
    _arm(sys.argv[1], sys.argv[2])
