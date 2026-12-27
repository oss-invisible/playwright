"""A measure on a branch of its own, never merged: where the second load of the long page spends its time in the parent and in the content process, on retail
Firefox, on ours driven by the client, and on ours driven by Marionette with nothing of ours in it.

Each browser is started with the Gecko profiler recording the IPC markers only (no JavaScript, no stacks, a sample every 1 ms), loads the page in windows of
its own and ends, which writes its profile. Only the table of the phases is printed, and each profile is deleted as soon as it is read.
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.e2e

TESTS = Path(__file__).resolve().parent
ROUNDS = 2
LOADS = 10
SETTLE = 60.0       # seconds a browser sits after its first page: retail does its own start-up work there
PROFILER = {
    "MOZ_PROFILER_STARTUP": "1",
    "MOZ_PROFILER_STARTUP_INTERVAL": "1",
    "MOZ_PROFILER_STARTUP_ENTRIES": str(1 << 23),
    "MOZ_PROFILER_STARTUP_FEATURES": "ipcmessages",
    "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain,HTML5 Parser,StyleThread,Socket Thread",
}
# the precision places the marks of the page on the clock of the profile; the ping sender is a second process of the browser that would overwrite the profile
PREFS = {"privacy.reduceTimerPrecision": False, "toolkit.telemetry.testing.suppressPingsender": True}
# v: fetchStart, requestStart, responseStart, responseEnd, domInteractive, domContentLoadedEventEnd, loadEventEnd
HEAD = ("<script>addEventListener('load', () => setTimeout(() => { const n = performance.getEntriesByType('navigation')[0], t = performance.now();"
        " const kind = sessionStorage.seen ? 'nav' : 'warm'; sessionStorage.seen = '1';"
        " const v = [n.fetchStart, n.requestStart, n.responseStart, n.responseEnd, n.domInteractive, n.domContentLoadedEventEnd, n.loadEventEnd];"
        " performance.mark(kind + '|' + t + '|' + v.join('|')); window.marked = true; }, 50));</script>")
ARMS = ("retail", "retailpointer", "ours", "oursnomove", "plain")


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


def _point(driver: Any) -> None:
    """The pointer comes to the point ``page.move`` of ours takes it to, clamped inside the content area: two moves, so the last one is a move whatever the driver remembers."""
    width, height = driver.eval("[window.innerWidth, window.innerHeight]")
    x, y = min(960, width - 20), min(540, height - 20)
    driver.move(x - 3, y - 3)
    driver.move(x, y)


def _loads(driver: Any, url: str, pointer: bool) -> None:
    from _waits import wait_until
    from _window_origin import DEADLINE_S
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

    def settled(page):
        assert wait_until(lambda: page.eval("window.probe.snapshots.length >= 2 && !!window.marked"), DEADLINE_S, lambda: page.wait_for_timeout(100)), "no mark"

    with _new_window(driver) as page:
        page.goto(url)
        settled(page)
    time.sleep(SETTLE)
    for _ in range(LOADS):
        with _new_window(driver) as page:
            page.goto(url)
            if pointer:
                if page.kind == "ours":
                    page.move(960, 540)
                else:
                    _point(page)
            settled(page)
            page.goto(url)
            settled(page)


def _ours(binary: str, url: str) -> None:
    import invisible_core.environment as environment

    import _lab_egress
    from _retail_reference import PlaywrightDriver
    from _window_origin import CASES
    from invisible_playwright import InvisiblePlaywright
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

    environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(PROFILER) + ("MOZ_PROFILER_SHUTDOWN",)    # the core drops every MOZ_ of the caller
    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))
    dpr, panel = CASES[CASE]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    try:
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=True, humanize=False, extra_prefs=dict(PREFS)) as browser:
            _loads(PlaywrightDriver(browser.new_context().new_page(), None), url, os.environ.get("PROBE_NOMOVE") != "1")
    finally:
        patch.undo()


def _walk(profile: Dict[str, Any]):
    start = profile["meta"]["startTime"]
    for thread in profile["threads"]:
        yield thread, start
    for child in profile.get("processes", []):
        yield from _walk(child)


def _rows(thread: Dict[str, Any], base: float) -> list:
    schema, strings = thread["markers"]["schema"], thread["stringTable"]
    name_at, start_at, end_at, phase_at, data_at = [schema[k] for k in ("name", "startTime", "endTime", "phase", "data")]
    out: list = []
    opened: Dict[str, list] = {}
    for r in thread["markers"]["data"]:
        name, phase, start, end = strings[r[name_at]], r[phase_at], r[start_at], r[end_at]
        data = r[data_at] if len(r) > data_at else None
        if phase == 2:
            opened.setdefault(name, []).append((start, data))
            continue
        if phase == 3:
            if not opened.get(name):
                continue
            start, first = opened[name].pop()
            data = data or first
        if start is None:
            continue
        out.append((start + base, (end + base) if end else None, name, data if isinstance(data, dict) else {}))
    out.sort(key=lambda row: row[0])
    return out


def _marks(rows: list, strings: list):
    for row in rows:
        for value in row[3].values():
            text = strings[value] if isinstance(value, int) and 0 <= value < len(strings) else value
            if isinstance(text, str) and text.startswith("nav|"):
                yield row[0], [float(x) for x in text.split("|")[1:]]
                break


def _analyse(path: Path) -> List[Dict[str, float]]:
    """One record per measured load: the times of its phases, in ms from its navigation start."""
    every = list(_walk(json.loads(path.read_bytes())))
    parent = [(t, b) for t, b in every if t.get("name") == "GeckoMain" and t.get("processName") == "Parent Process"][0]
    in_parent = _rows(*parent)
    ipc_rows = [r for r in in_parent if r[2] == "IPC"]
    found: List[Dict[str, float]] = []
    for thread, base in every:
        if thread.get("name") != "GeckoMain" or thread is parent[0]:
            continue
        content = _rows(thread, base)
        pid = thread.get("pid")
        navs = [r[0] for r in content if r[2] == "Navigation::Start"]
        for at, parts in _marks(content, thread["stringTable"]):
            origin, v = at - parts[0], parts[1:]
            if not navs:
                continue
            n0 = min(navs, key=lambda n: abs(n - origin))
            if abs(n0 - origin) > 100:
                continue
            after = [r[0] for r in content if r[2] == "Navigation::DOMInteractive" and r[0] > n0]
            if not after:
                continue
            di = after[0]

            def ipc(message, side, phase):
                for r in ipc_rows:
                    d = r[3]
                    if (n0 <= r[0] <= di and str(d.get("messageType", "")).endswith(message) and str(d.get("otherPid")) == str(pid)
                            and d.get("side") == side and d.get("phase") == phase):
                        return r[0]
                return None

            osr = [r for r in in_parent if r[2] == "nsHttpChannel::OnStartRequest" and n0 <= r[0] <= di]
            start = osr[0][0] if osr else None
            sent = ipc("PHttpBackgroundChannel::Msg_OnStartRequest", "parent", "endpoint")
            uid = [r[3].get("innerWindowID") for r in content if r[2] == "Navigation::DOMInteractive" and r[0] == di][0]
            channel = [r for r in content if r[2] == "ChannelEvent" and (sent or n0) <= r[0] <= di]
            tree = [r for r in content if r[2] == "HTMLParserTreeOps" and r[0] > n0 and r[3].get("innerWindowID") == uid]
            created = [r for r in content if r[2] == "DOMEvent" and r[3].get("eventType") == "DOMWindowCreated" and r[0] > n0 and r[3].get("innerWindowID") == uid]
            times = {"nav": n0, "osr": start, "redir": ipc("Msg_RedirectToRealChannel", "parent", "endpoint"),
                     "reply": ipc("Reply_RedirectToRealChannel", "parent", "endpoint"), "sent": sent,
                     "ch": channel[0][0] if channel else None, "cre": created[0][0] if created else None, "tree": tree[0][0] if tree else None, "di": di}
            record = {key: value - n0 for key, value in times.items() if value is not None}
            record["end"] = origin + v[3] - n0                    # responseEnd of the page
            record["pdi"] = origin + v[4] - n0                    # domInteractive of the page
            record["skew"] = n0 - origin
            if osr and osr[0][1]:
                record["osr_dur"] = osr[0][1] - osr[0][0]
            found.append(record)
    return found


STEPS = (("richiesta->OnStart padre", "nav", "osr"), ("responseEnd pagina->OnStart padre", "end", "osr"), ("OnStart->redirect inviato", "osr", "redir"),
         ("redirect->risposta contenuto", "redir", "reply"), ("risposta->documento inviato", "reply", "sent"), ("inviato->letto dal contenuto", "sent", "ch"),
         ("letto->finestra creata", "ch", "cre"), ("finestra->primo pezzo DOM", "cre", "tree"), ("primo pezzo->interactive", "tree", "di"),
         ("TOTALE OnStart->interactive", "osr", "di"), ("pagina: responseEnd->domInteractive", "end", "pdi"))


def _table(label: str, records: Dict[str, List[Dict[str, float]]]) -> None:
    print("=== %s; carichi %s" % (label, " ".join("%s=%d" % (arm, len(records[arm])) for arm in ARMS)))
    other = ARMS[1:]
    print(("%-36s " + "%13s " * len(ARMS) + "%22s " * len(other)) % (("fase (ms, mediana)",) + ARMS + tuple(arm + "-retail" for arm in other)))

    def median(arm, a, b):
        values = [r[b] - r[a] for r in records[arm] if a in r and b in r]
        return (statistics.median(values) if values else float("nan")), len(values)

    for name, a, b in STEPS:
        read = {arm: median(arm, a, b) for arm in ARMS}
        print(("%-36s " + "%13.2f " * len(ARMS) + "%+22.2f " * len(other) + "  n=%s") % (
            (name,) + tuple(read[arm][0] for arm in ARMS) + tuple(read[arm][0] - read["retail"][0] for arm in other) + ("/".join(str(read[arm][1]) for arm in ARMS),)))
    for key in ("osr_dur", "skew"):
        values = {arm: [r[key] for r in records[arm] if key in r] for arm in ARMS}
        print("%s %s" % (key, {arm: round(statistics.median(x), 2) for arm, x in values.items() if x}))


def test_probe_the_phases_of_the_load_in_the_two_processes(firefox_binary, monkeypatch):
    from _retail_reference import RetailDriver, RetailSession, retail_executable
    from _stock_twin import RETAIL_FOCUS_PREFS
    from _window_origin import CASES
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _Site

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    machine = os.environ.get("PROBE_MACHINE", "0")
    for name, value in PROFILER.items():
        monkeypatch.setenv(name, value)
    records: Dict[str, List[Dict[str, float]]] = {arm: [] for arm in ARMS}
    with tempfile.TemporaryDirectory(prefix="invpw-phases-", ignore_cleanup_errors=True) as away:
        with _Site(head=HEAD) as site:
            url = site.url("/page")
            for round_ in range(ROUNDS):
                for arm in (ARMS if round_ % 2 == 0 else tuple(reversed(ARMS))):
                    profile = (Path(away) / ("%s-%d.json" % (arm, round_))).resolve()
                    monkeypatch.setenv("MOZ_PROFILER_SHUTDOWN", str(profile))
                    started = time.time()
                    try:
                        if arm.startswith("ours"):
                            subprocess.run([sys.executable, "-u", str(Path(__file__).resolve()), firefox_binary, url], check=True, timeout=900,
                                           env=dict(os.environ, PYTHONPATH=str(TESTS), PROBE_NOMOVE="1" if arm == "oursnomove" else "0"), cwd=away)
                            _written(profile)
                        else:
                            session = RetailSession(retail_executable() if arm.startswith("retail") else firefox_binary, CASES[CASE][0], prefs=dict(RETAIL_FOCUS_PREFS, **PREFS))
                            session.__enter__()
                            try:
                                _loads(RetailDriver(session), url, arm.endswith("pointer"))
                                session.quit()
                                _written(profile)
                            finally:
                                session.__exit__(None, None, None)
                        read = _analyse(profile)
                        records[arm] += read
                        print("%s round %d: %.0f s, %d loads read" % (arm, round_, time.time() - started, len(read)), flush=True)
                    except Exception as error:      # noqa: BLE001
                        print("%s round %d failed: %s %s" % (arm, round_, type(error).__name__, str(error)[:120]), flush=True)
                    finally:
                        profile.unlink(missing_ok=True)
                _table("machine %s after %d rounds" % (machine, round_ + 1), records)
    assert all(records[arm] for arm in ARMS), "an arm has no load"


if __name__ == "__main__":
    _ours(sys.argv[1], sys.argv[2])
