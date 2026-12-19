"""Case C of the network-change measure: Windows changes time zone under an open session (retail Firefox 159, Windows).

    python scripts/network_change/case_c.py run --run 1 --out DIR
    python scripts/network_change/case_c.py cleanup --out DIR        # the time zone put back (read from DIR/tz-original.txt) and the lab torn down

THE STIMULUS: ``tzutil /s "<zone>"`` on the runner, with a zone whose offset differs from the runner's and that has no daylight saving time. The runner's own zone is written to ``tz-original.txt`` BEFORE the change, put back in the
``finally`` of the run, and put back again by the cleanup step (which reads the file), so a run that is killed leaves the runner as it found it.

THE READINGS, in four contexts (the open page, a dedicated worker opened before the change, a cross-site frame opened before it, and the same page opened in a new tab after the change): ``new Date().getTimezoneOffset()``, the
``timeZone`` of ``Intl.DateTimeFormat().resolvedOptions()``, ``new Date().toString()`` and ``new Date(0).toString()``, and what a formatter made BEFORE the change says (a first use against a cached formatter). Each context is read right after
the command, on every page event (``timezonechange``, ``languagechange``, ``online``, ``offline``, ``visibilitychange``, ``focus``, ``resize``) and once every 500 ms (the resolution of the observation) until its value changes or the
observation window ends; a row says ``changed at +N ms`` or ``unchanged within N s (observation window)``. The pages send every reading to the server, which writes it with its time.

WHERE WINDOWS TELLS THE PROCESS (read on FIREFOX_159_0_RELEASE): ``WM_TIMECHANGE`` in the main process's event loop (``widget/windows/nsAppShell.cpp:731-745``, which compares the zone's name with the last one it saw), then
``nsBaseAppShell::OnSystemTimezoneChange`` (``widget/nsBaseAppShell.cpp:99-110``: ``JS::ResetTimeZone`` in that process and the topic ``default-timezone-changed``), then ``ContentParent.cpp:4026`` sends ``SystemTimezoneChanged`` to each
content process (``ContentChild.cpp:2491``: ``nsJSUtils::ResetTimeZone``). No module logs the message itself (``nsAppShell.cpp`` has only the ``WinWakeLock`` module); the observer service logs every ``NotifyObservers`` at level 4
(``xpcom/ds/nsObserverService.cpp:271``), so ``ObserverService:4`` writes ``nsObserverService::NotifyObservers(default-timezone-changed)`` in the main process: that line is used, and the row ``process_message`` says whether it came.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import measure  # noqa: E402
import netlab  # noqa: E402
from events import now_ms  # noqa: E402
from measure import NAMES, PAGES, Harness, ms_text  # noqa: E402
from pagesrv import PageServer  # noqa: E402

lab = netlab.lab
wait_until = netlab.wait_until

PAGE = lab.v4(203, 0, 113, 50)
#: ``nsNotifyAddr:5`` is there for the line the set-up waits for (the link service has read the network) and to show that no interface event came with the zone change; ``ObserverService:4`` is the module that shows the zone message; ``nsHttp:5`` is there so the record says whether Happy Eyeballs was on (row ``happy_eyeballs_state``).
MOZ_LOG = "timestamp,sync,nsNotifyAddr:5,ObserverService:4,nsHttp:5"
#: Zones with no daylight saving time, in the order they are tried: the first whose offset differs from the runner's is the target.
CANDIDATES = ("Tokyo Standard Time", "India Standard Time", "Singapore Standard Time")
#: The observation window after the command, in seconds: the guard of the wait for every context to change (a hang guard, written in each row that runs out of it).
WINDOW_C_S = 60.0
ORIGINAL_FILE = "tz-original.txt"
FIELDS = ("offset", "tz", "str", "epoch0")
TOPIC_LINE = "default-timezone-changed"
SOURCE = {"windows": "widget/windows/nsAppShell.cpp:731-745 (WM_TIMECHANGE, the zone's name compared with the last one seen)",
          "main_process": "widget/nsBaseAppShell.cpp:99-110 (JS::ResetTimeZone, topic default-timezone-changed)", "content_processes": "dom/ipc/ContentParent.cpp:4026 -> dom/ipc/ContentChild.cpp:2491 (nsJSUtils::ResetTimeZone)",
          "mozlog": "no module logs the message itself (nsAppShell.cpp has only WinWakeLock); ObserverService:4 logs nsObserverService::NotifyObservers(<topic>) (xpcom/ds/nsObserverService.cpp:271): used"}


def current_zone() -> str:
    return lab.run(["tzutil", "/g"]).stdout.strip()


def set_zone(zone: str) -> int:
    return lab.run(["tzutil", "/s", zone], check=False).returncode


def zone_facts(zone: str) -> Tuple[float, bool]:
    """``(the zone's base UTC offset in minutes, whether it has daylight saving time)`` as .NET knows the zone."""
    out = lab.powershell("$z = [TimeZoneInfo]::FindSystemTimeZoneById('%s'); '{0} {1}' -f $z.BaseUtcOffset.TotalMinutes, $z.SupportsDaylightSavingTime" % zone).stdout.split()
    return float(out[0]), out[1].lower() == "true"


def local_offset_minutes() -> float:
    return float(lab.powershell("[TimeZoneInfo]::Local.GetUtcOffset([DateTime]::UtcNow).TotalMinutes").stdout.strip())


def choose_zone() -> Tuple[str, Dict[str, Any]]:
    """The first of ``CANDIDATES`` that has no daylight saving time and an offset different from the runner's now. ``RuntimeError`` when none is."""
    now = local_offset_minutes()
    seen = {}
    for zone in CANDIDATES:
        offset, dst = zone_facts(zone)
        seen[zone] = {"base_offset_min": offset, "dst": dst}
        if not dst and offset != now:
            return zone, {"runner_offset_min": now, "candidates": seen}
    raise RuntimeError("no zone of %s differs from the runner's offset (%s min) without daylight saving time: %s" % (", ".join(CANDIDATES), now, seen))


def restore(out: Path) -> Optional[str]:
    """The runner's own zone put back from ``out/tz-original.txt`` (nothing to do when the file is not there). None when the zone is as it was, else what is wrong."""
    path = out / ORIGINAL_FILE
    if not path.is_file():
        return None
    original = path.read_text(encoding="utf-8").strip()
    try:
        if current_zone() != original:
            set_zone(original)
        return None if current_zone() == original else "the zone is %r, not %r" % (current_zone(), original)
    except Exception as failure:      # noqa: BLE001 - said in the record
        return "%s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:200])


# ----------------------------------------------------------------------------------------------------------------------------------------------- the readings

def readings(h: Harness, role: str, ctx: str) -> List[Dict[str, Any]]:
    """The readings the pages of ``role`` (``open`` or ``after``) sent for the context ``ctx``, in the order the server wrote them."""
    return [e for e in h.events.of("page_log") if e.get("ev") == "tz" and e.get("page") == role and e.get("ctx") == ctx and "offset" in e]


def differs(reading: Dict[str, Any], baseline: Dict[str, Any]) -> List[str]:
    return [field for field in FIELDS if reading.get(field) != baseline.get(field)]


def context_row(h: Harness, name: str, role: str, ctx: str, baseline: Optional[Dict[str, Any]], t_cmd: float, first_use_note: str = "") -> Dict[str, Any]:
    after = [r for r in readings(h, role, ctx) if r["t"] >= t_cmd]
    if baseline is None:
        return h.row(name, "not measured: blocked: no reading of this context before the command", measured=False)
    changed = next((r for r in after if differs(r, baseline)), None)
    if changed is None:
        last = after[-1] if after else None
        return h.row(name, "unchanged within %d s (observation window); %d reading(s) after the command%s" % (WINDOW_C_S, len(after), ("; the last: " + str({f: last[f] for f in FIELDS})) if last else ""),
                     baseline={f: baseline.get(f) for f in FIELDS}, readings_after=len(after))
    cached_note = "; a formatter made before the change says %r, a new one %r" % (changed.get("cached_tz"), changed.get("tz"))
    fields = differs(changed, baseline)
    return h.row(name, "changed at %s: %s%s%s" % (ms_text(round(changed["t"] - t_cmd, 1)), "; ".join("%s %r -> %r" % (f, baseline.get(f), changed.get(f)) for f in fields), cached_note, first_use_note),
                 baseline={f: baseline.get(f) for f in FIELDS}, changed_reading={f: changed.get(f) for f in FIELDS + ("cached_tz", "cached_fmt")}, fields=fields)


def open_second_tab(h: Harness, url: str) -> Optional[str]:
    """The page, opened in a new tab (in the background: the first tab is the one under observation) after the command. None when it is open, else why not."""
    try:
        first = h.session.call("content", "WebDriver:GetWindowHandle", {})
        first_handle = first.get("value") if isinstance(first, dict) else first
        made = h.session.call("content", "WebDriver:NewWindow", {"type": "tab", "focus": False})
        handle = made.get("handle") if isinstance(made, dict) else None
        if not handle:
            return "no handle for the new tab: %r" % (made,)
        h.session.call("content", "WebDriver:SwitchToWindow", {"handle": handle})
        h.session.call("content", "WebDriver:Navigate", {"url": url})
        h.session.call("content", "WebDriver:SwitchToWindow", {"handle": first_handle})
        return None
    except Exception as failure:      # noqa: BLE001 - the row of the new page says why
        return "%s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:300])


def body(h: Harness) -> None:
    original = current_zone()
    (h.out / ORIGINAL_FILE).write_text(original + "\n", encoding="utf-8")
    zone, facts = choose_zone()
    h.document["notes"]["zones"] = {"original": original, "target": zone, **facts}
    try:
        h.build({NAMES["h1"]: PAGE, NAMES["frame"]: PAGE}, [PAGE])
        certificate, key = h.leaf(list(NAMES.values()))
        server = PageServer(h.events, PAGE, certificate, key, PAGES, NAMES)
        server.start()
        h.closers.append(server.stop)
        server.config = {"frame": "https://%s:%d/frame.html" % (NAMES["frame"], server.tcp_port)}
        base = "https://%s:%d" % (NAMES["h1"], server.tcp_port)
        if not h.launch():
            return
        problem = h.goto(base + "/page_c.html?role=open")
        if problem is not None:
            raise RuntimeError("the page did not load: %s" % problem)
        contexts = ("main", "worker", "iframe")
        h.stage("a reading of the page, the worker and the frame before the command", lambda: all(readings(h, "open", ctx) for ctx in contexts))
        marks = h.mark()
        baselines = {ctx: (readings(h, "open", ctx) or [None])[-1] for ctx in contexts}
        t_cmd = now_ms()
        exit_code = set_zone(zone)
        t_done = now_ms()
        h.t_cmd = t_cmd
        h.document["notes"]["stimulus"] = {"command": 'tzutil /s "%s"' % zone, "exit": exit_code, "returned_ms_after_command": round(t_done - t_cmd, 1)}
        if exit_code != 0:
            for name in ("open_page", "worker", "iframe", "new_page", "page_events", "process_message"):
                h.row(name, "not measured: tzutil exited %d" % exit_code, measured=False)
            return
        try:
            h.page_eval("window.__readAll('command')")
        except Exception as failure:      # noqa: BLE001 - the page's own sampling reads anyway
            h.document["notes"]["read_after_command_error"] = "%s: %s" % (type(failure).__name__, str(failure)[:200])
        tab_problem = open_second_tab(h, base + "/page_c.html?role=after")

        def settled() -> bool:
            done = all(any(differs(r, baselines[ctx]) for r in readings(h, "open", ctx) if r["t"] >= t_cmd) for ctx in contexts if baselines[ctx] is not None)
            fresh = baselines["main"] is not None and any(differs(r, baselines["main"]) for r in readings(h, "after", "main"))
            return bool(done and (fresh or tab_problem is not None))

        wait_until(settled, WINDOW_C_S, lambda: time.sleep(measure.POLL_S))
    finally:
        problem_back = restore(h.out)
        h.document["notes"]["zone_restored"] = problem_back is None
        if problem_back:
            h.document["notes"]["zone_restore_error"] = problem_back
    context_row(h, "open_page", "open", "main", baselines["main"], t_cmd)
    context_row(h, "worker", "open", "worker", baselines["worker"], t_cmd)
    context_row(h, "iframe_cross_site", "open", "iframe", baselines["iframe"], t_cmd)
    if tab_problem is not None:
        h.row("new_page", "not measured: the new tab could not be opened: %s" % tab_problem, measured=False)
    else:
        first = readings(h, "after", "main")
        if not first:
            h.row("new_page", "not measured: the new page sent no reading within %d s (observation window)" % WINDOW_C_S, measured=False)
        else:
            context_row(h, "new_page", "after", "main", baselines["main"], t_cmd, "; first reading of the new page at %s after the command" % ms_text(round(first[0]["t"] - t_cmd, 1)))
    events = [e for e in h.events.of("page_log") if e.get("ev") == "page_event" and e["t"] >= t_cmd]
    h.row("page_events", "events after the command: %s" % ("; ".join("%s (%s page) at %s" % (e["name"], e.get("page"), ms_text(round(e["t"] - t_cmd, 1))) for e in events) or "nothing within %d s (observation window)" % WINDOW_C_S), events=events)
    lines = [line for line in h.log.lines(marks["log"]) if TOPIC_LINE in line.body]
    h.row("process_message", ("the main process notified default-timezone-changed at %s (log line: %s)" % (ms_text(round(lines[0].epoch_ms - t_cmd, 1)) if lines[0].epoch_ms is not None else "-", lines[0].body[:120]))
          if lines else "no line for default-timezone-changed within %d s (observation window)" % WINDOW_C_S, lines=len(lines))
    try:
        h.row_happy_eyeballs(t_cmd)
    except Exception as failure:      # noqa: BLE001
        h.row("happy_eyeballs_state", "not measured: %s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:300]), measured=False)
    h.document["notes"]["summary"] = ("Case C changes the time zone of the runner under an open session. Where Windows tells the process, and the log module used, are in meta.json under `time_zone_source`. "
                                      "The new tab is opened in the background, so its timers run at the throttled pace of a hidden page; its first reading is made at load.")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    runner = sub.add_parser("run")
    runner.add_argument("--run", type=int, required=True)
    runner.add_argument("--out", type=Path, required=True)
    cleaner = sub.add_parser("cleanup")
    cleaner.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "cleanup":
        problem = restore(args.out)
        print("the time zone of the runner is as it was" if problem is None else "the time zone of the runner could not be put back: %s" % problem)
        return measure.cleanup()
    harness = Harness("c", args.run, args.out, MOZ_LOG, "moz-c.log")
    return harness.run(body, {"time_zone_source": SOURCE, "candidates": list(CANDIDATES)})


if __name__ == "__main__":
    raise SystemExit(main())
