"""A measure on a branch of its own, never merged: the load of the long page on retail and on ours, with what the launch gives the browser taken apart.

Arms, alternated on one machine (``PROBE_ARMS``, a comma list):
  retail      Firefox 162.0.2 driven by Marionette
  ours        the browser of the run, as it is, driven by the client
  plain       the browser of the run driven by Marionette, with no pref and no environment of ours
  plainprefs  the same with every pref and the environment the launcher gives ours
  prefsonly   every pref, the environment of the job
  envonly     the environment of the launch, no pref
  zoomprefs   the environment of the launch and the ``zoom.stealth.*`` prefs
  restprefs   the environment of the launch and every other pref
  <arm>wide    the same Marionette arm with the content area of ours: the window of each load is sized to 1920x947 between the two loads
  oursnarrow  ours under a viewport of 1280x843, the content area of the Marionette window of the runner
  g1 .. g8    plain plus one family of the prefs that are not ``zoom.stealth.*`` and the environment of the launch
  oursnomove  ours without the ``page.move`` the client makes after the first ``goto``
  retailpointer, plainpointer  retail and plain with the pointer brought to the same point after the first ``goto``, by the chrome, as the Marionette driver moves it

``PROBE_GESTURE`` is ``same`` (the second ``goto`` of the page already open) or ``new`` (the first load of a new window).
Each browser of ours driven by the client runs in a process of its own: ``python <this file> <firefox> <gesture>``.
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
import traceback
from pathlib import Path
from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.e2e

TESTS = Path(__file__).resolve().parent
ROUNDS = int(os.environ.get("PROBE_ROUNDS", "16"))
WIDE = (1920, 947)


def _family(name: str) -> str:
    if name in ("gfx.webrender.software", "gfx.webrender.software.d3d11"):
        return "g1"
    if name == "layout.frame_rate":
        return "g2"
    if name in ("gfx.canvas.accelerated", "gfx.font_loader.delay", "layout.css.devPixelsPerPx") or name.startswith(("gfx.font_rendering.", "font.")):
        return "g3"
    if name.startswith("browser.cache."):
        return "g4"
    if name.startswith("ui."):
        return "g5"
    if name.startswith(("network.", "privacy.")):
        return "g6"
    if name.startswith(("dom.", "fission.", "content.sink.", "general.", "intl.", "juggler.", "media.", "webgl.", "widget.")):
        return "g7"
    return "g8"
READ = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {v: [n.fetchStart, n.requestStart, n.responseStart, n.responseEnd, n.domInteractive, n.domContentLoadedEventEnd, n.loadEventEnd],
          frames: window.frames_ms.slice(2), gap: window.probe.gap, hover: document.documentElement.matches(':hover'), inner: [window.innerWidth, window.innerHeight]}; })()"""


FRAMES = ("<script>window.frames_ms=[];addEventListener('load',()=>setTimeout(()=>{(function f(x){window.frames_ms.push(x);"
          "if(window.frames_ms.length<26)requestAnimationFrame(f)})(0)},0))</script>")


def _point(driver: Any) -> None:
    """The pointer comes to the point ``page.move`` of ours takes it to, clamped inside the content area: two moves, so the last one is a move whatever the driver remembers."""
    width, height = driver.eval("[window.innerWidth, window.innerHeight]")
    x, y = min(960, width - 20), min(540, height - 20)
    driver.move(x - 3, y - 3)
    driver.move(x, y)


def _load(driver: Any, url: str, gesture: str, pointer: bool, size: Any = None) -> Dict[str, Any]:
    from _waits import wait_until
    from _window_origin import DEADLINE_S
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

    with _new_window(driver) as page:
        if size and gesture == "new":
            from _hundred_scripts import size_as_page
            size_as_page(page, size)
        page.goto(url)
        if pointer:
            if page.kind == "ours":
                page.move(960, 540)
            else:
                _point(page)
        if size and gesture != "new":
            from _hundred_scripts import size_as_page
            wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
            size_as_page(page, size)
            page.wait_for_timeout(300)
        if gesture == "same":
            wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
            page.goto(url)
        wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
        wait_until(lambda: page.eval("window.frames_ms.length >= 26"), DEADLINE_S, lambda: page.wait_for_timeout(100))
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
        launcher = InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=True, humanize=False, extra_prefs=json.loads(os.environ.get("PROBE_PREFS") or "null"))
        with launcher as browser:
            asked = os.environ.get("PROBE_VIEWPORT")
            context = browser.new_context(viewport=dict(zip(("width", "height"), map(int, asked.split("x"))))) if asked else browser.new_context()
            driver = PlaywrightDriver(context.new_page(), None)
            prefs = launcher._build_prefs()
            env = launcher._build_env(dict(prefs))
            print("ARM " + json.dumps({"ready": True, "prefs": prefs, "env_set": {k: v for k, v in env.items() if os.environ.get(k) != v},
                                       "env_removed": [k for k in os.environ if k not in env]}), flush=True)
            for line in sys.stdin:
                print("ARM " + json.dumps(_load(driver, json.loads(line)["url"], gesture, os.environ.get("PROBE_NOMOVE") != "1")), flush=True)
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
        print("%-13s n=%d " % (arm, len(read)) + " | ".join("%s %.1f/%.1f" % (key, statistics.median([p[key] for p in parts]), _trim([p[key] for p in parts])) for key in parts[0])
              + " | gap %.1f | pointer over the page %d/%d, content %dx%d | raf %.2f" % (statistics.median([one["gap"] for one in read]), sum(one["hover"] for one in read), len(read),
                                                                              read[0]["inner"][0], read[0]["inner"][1],
                                                                              statistics.median([(one["frames"][-1] - one["frames"][0]) / (len(one["frames"]) - 1) for one in read])))


def _launch_that_says_why(monkeypatch) -> None:
    """A browser of the Marionette arms that does not come up: its exit code and the crash lines of its launch log, printed before the profile goes."""
    from _retail_reference import RetailSession
    from webfont_probe import launch_log_path

    real = RetailSession._launch

    def launch(self, env, extra=()):
        try:
            real(self, env, extra)
        except BaseException as error:
            code = None
            if self._process is not None:
                try:
                    code = self._process.wait(15)
                except subprocess.TimeoutExpired:
                    code = "still running"
            try:
                lines = launch_log_path(self._profile).read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                lines = []
            signs = ("MOZ_CRASH", "Assertion failure", "###!!!", "MOZ_RELEASE_ASSERT", "ABORT", "Marionette", "Crash")
            print("launch failed: %s: %s | exit code %s | %d lines in the launch log" % (type(error).__name__, str(error)[:160], code, len(lines)))
            for line in [one.strip()[:160] for one in lines if any(sign in one for sign in signs) and "track" not in one.lower()][:10]:
                print("  log: " + line)
            raise

    monkeypatch.setattr(RetailSession, "_launch", launch)


def test_probe_the_load_with_what_the_launch_gives_taken_apart(firefox_binary, monkeypatch):
    from _retail_reference import RetailDriver, RetailSession, retail_executable
    from _stock_twin import RETAIL_FOCUS_PREFS
    from _window_origin import CASES
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _Site

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    gesture = os.environ.get("PROBE_GESTURE", "same")
    machine = os.environ.get("PROBE_MACHINE", "0")
    names = tuple(os.environ.get("PROBE_ARMS", "retail,ours,plain,plainprefs").split(","))
    _launch_that_says_why(monkeypatch)
    loads: Dict[str, List[Dict[str, Any]]] = {name: [] for name in names}
    orders = [names[turn:] + names[:turn] for turn in range(len(names))]
    orders += [tuple(reversed(order)) for order in orders]
    sites = {name: _Site(head=FRAMES) for name in names}
    for site in sites.values():
        site.__enter__()
    arms: Dict[str, Any] = {}
    sessions: Dict[str, Any] = {}
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="invpw-arms-", ignore_cleanup_errors=True) as away:
            try:
                def twin(arm: str, executable: str, extra: Dict[str, Any], env_set: Dict[str, str], env_removed: List[str]) -> None:
                    patch = pytest.MonkeyPatch()
                    try:
                        for name, value in env_set.items():
                            patch.setenv(name, value)
                        for name in env_removed:
                            if name != "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS":
                                patch.delenv(name, raising=False)
                        session = RetailSession(executable, CASES[CASE][0], prefs=dict(extra, **RETAIL_FOCUS_PREFS))
                        session.__enter__()
                        sessions[arm] = session
                        arms[arm] = RetailDriver(session)
                    except Exception as error:      # noqa: BLE001
                        print("arm %s not started: %s %s" % (arm, type(error).__name__, str(error)[:160]))
                        for line in [one for one in traceback.format_exc().splitlines() if one.strip().startswith("File ")][-6:]:
                            print("  " + line.strip()[:160])
                    finally:
                        patch.undo()

                for arm in ("retail", "retailwide"):
                    if arm in names:
                        twin(arm, retail_executable(), {}, {}, [])
                for arm in ("plain", "plainwide"):
                    if arm in names:
                        twin(arm, firefox_binary, {}, {}, [])
                if "retailpointer" in names:
                    twin("retailpointer", retail_executable(), {}, {}, [])
                if "plainpointer" in names:
                    twin("plainpointer", firefox_binary, {}, {}, [])
                ours = _Ours(firefox_binary, gesture, {}, Path(away))
                arms["ours"] = ours
                prefs, env_set, env_removed = ours.ready["prefs"], ours.ready["env_set"], ours.ready["env_removed"]
                zoom = {k: v for k, v in prefs.items() if k.startswith("zoom.stealth.")}
                rest = {k: v for k, v in prefs.items() if k not in zoom}
                print("the launch gives %d prefs (%d zoom.stealth.*, %d others), sets %s and removes %s in the environment" % (
                    len(prefs), len(zoom), len(rest), sorted(env_set), sorted(env_removed)))
                print("the other prefs: %s" % " ".join(sorted(rest)))
                for arm, extra, given in (("plainprefs", prefs, True), ("prefsonly", prefs, False), ("envonly", {}, True),
                                          ("zoomprefs", zoom, True), ("restprefs", rest, True)):
                    for one in (arm, arm + "wide"):
                        if one in names:
                            twin(one, firefox_binary, extra, env_set if given else {}, env_removed if given else [])
                for one in names:
                    family = one[:-4] if one.endswith("wide") else one
                    if family[:1] == "g" and family[1:].isdigit():
                        chosen = {k: v for k, v in rest.items() if _family(k) == family}
                        if family == "g9":
                            chosen = {"gfx.webrender.software.d3d11": rest["gfx.webrender.software.d3d11"]}
                        print("family %s, %d prefs: %s" % (family, len(chosen), " ".join(
                            "%s=%s" % (k, v) if isinstance(v, (bool, int)) else k for k, v in sorted(chosen.items()) if "track" not in k.lower())))
                        twin(one, firefox_binary, chosen, env_set, env_removed)
                if "oursnarrow" in names:
                    arms["oursnarrow"] = _Ours(firefox_binary, gesture, {"PROBE_VIEWPORT": "1280x843"}, Path(away))
                if "oursnoframe" in names:
                    arms["oursnoframe"] = _Ours(firefox_binary, gesture, {"PROBE_PREFS": json.dumps({"layout.frame_rate": -1})}, Path(away))
                    print("layout.frame_rate: ours %s, oursnoframe %s" % (prefs.get("layout.frame_rate"), arms["oursnoframe"].ready["prefs"].get("layout.frame_rate")))
                if "oursnomove" in names:
                    arms["oursnomove"] = _Ours(firefox_binary, gesture, {"PROBE_NOMOVE": "1"}, Path(away))
                for turn in range(ROUNDS):
                    for name in orders[turn % len(orders)]:
                        if name not in arms:
                            continue
                        url = sites[name].url("/page")
                        try:
                            read = arms[name].load(url) if isinstance(arms[name], _Ours) else _load(arms[name], url, gesture, name.endswith("pointer"), WIDE if name.endswith("wide") else None)
                            loads[name].append(read)
                        except Exception as error:      # noqa: BLE001
                            session = sessions.get(name)
                            code = session._process.poll() if session is not None and session._process is not None else None
                            print("arm %s failed a load: %s %s | exit code %s" % (name, type(error).__name__, str(error)[:160], code))
                            arms.pop(name)
                    if turn % 4 == 3:
                        _report("gesture %s machine %s after %d rounds, %.0f s" % (gesture, machine, turn + 1, time.monotonic() - started), loads)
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
    assert any(loads.values()), "no load was read"


if __name__ == "__main__":
    _arm(sys.argv[1], sys.argv[2])
