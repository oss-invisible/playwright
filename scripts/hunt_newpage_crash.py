#!/usr/bin/env python3
"""TEMPORARY helper of the newpage-crash hunt workflow (.github/workflows/newpage-crash-75-hunt.yml). Deleted with its branch. Never merged.

The hunt runs two e2e files in a loop and keeps what is needed to read a death of the browser's parent process inside `Browser.newPage`.

    python scripts/hunt_newpage_crash.py sample --out FILE [--interval 0.1]
        Linux only. Until killed: every interval, the browser parents (comm firefox or firefox-bin, no -contentproc in the command line) seen in /proc.
        One TSV row per process, when first seen: pid, start_epoch_ms, first_seen_epoch_ms. The start is the process's own start time (field 22 of
        /proc/<pid>/stat over SC_CLK_TCK, plus btime), so that the instant of a core, minus it, says how long the parent had lived.

    python scripts/hunt_newpage_crash.py summary --dir HUNT_DIR --os linux|windows --file NAME --log on|off --evidence DIR --dumps DIR
        Reads what the loop kept and writes HUNT_DIR/summary.json and HUNT_DIR/summary.md (the markdown goes to $GITHUB_STEP_SUMMARY too):
        the rounds, the testcases of every junit, the deaths of the browser the tests report ("the browser exited with code N", one per round,
        code and last output: a shared browser that fails forty tests is one death), the gdb text of every core (Linux), the WER dumps and the
        Application Error events (Windows), the last lines of the moz log of each crashed pid. Exit 1 when any death, core or dump was found.

Standard library only. Never raises on a missing or malformed input: the error is recorded in the summary.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import hashlib
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

CRASH_RE = re.compile(r"the browser exited with code\s+(-?\d+|0[xX][0-9a-fA-F]+)")
LAST_OUTPUT = "its last output:"
PARENT_PID_RE = re.compile(r"\[Parent (\d+)|\(firefox:(\d+)\)")
CORE_NAME_RE = re.compile(r"core\.(?P<comm>.+?)\.(?P<pid>\d+)\.(?P<epoch>\d+)(?:\.gdb\.txt)?$")
FAULT_PID_RE = re.compile(r"Faulting process id:\s*0x([0-9a-fA-F]+)")
FAULT_START_RE = re.compile(r"Faulting application start time:\s*0x([0-9a-fA-F]+)")
FILETIME_EPOCH = 116444736000000000  # 100 ns ticks from 1601 to 1970
LOG_TAIL_LINES = 40


# --------------------------------------------------------------------------------------- sample (Linux)

def _read_parents():
    """{(pid, start_ms): True} of the browser parents now. Never raises."""
    found = {}
    try:
        hz = os.sysconf("SC_CLK_TCK")
        btime = None
        with open("/proc/stat", "rb") as handle:
            for line in handle:
                if line.startswith(b"btime "):
                    btime = int(line.split()[1])
                    break
        if btime is None:
            return found
        names = os.listdir("/proc")
    except (OSError, ValueError):
        return found
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name, "rb") as handle:
                stat = handle.read().decode("utf-8", "replace")
            close = stat.rfind(")")
            comm = stat[stat.find("(") + 1:close]
            with open("/proc/%s/cmdline" % name, "rb") as handle:
                args = handle.read().split(b"\0")
            # the main thread's comm may be renamed: argv[0] names the program too
            if comm not in ("firefox", "firefox-bin") and os.path.basename(args[0].decode("utf-8", "replace")) not in ("firefox", "firefox-bin"):
                continue
            if b"-contentproc" in args:
                continue
            start_ticks = int(stat[close + 2:].split()[19])
        except (OSError, ValueError, IndexError):
            continue
        found[(int(name), int((btime + start_ticks / hz) * 1000))] = True
    return found


def sample(out: str, interval: float) -> int:
    seen = set()
    with open(out, "a", encoding="utf-8", newline="\n") as handle:
        while True:
            now_ms = int(time.time() * 1000)
            for key in _read_parents():
                if key in seen:
                    continue
                seen.add(key)
                handle.write("%d\t%d\t%d\n" % (key[0], key[1], now_ms))
                handle.flush()
            time.sleep(interval)


# --------------------------------------------------------------------------------------- summary

def _round_of(path: Path, hunt: Path):
    """The round number of a file under HUNT_DIR/r<NN>/..., or None."""
    try:
        first = path.relative_to(hunt).parts[0]
    except (ValueError, IndexError):
        return None
    m = re.fullmatch(r"r(\d+)", first)
    return int(m.group(1)) if m else None


def read_rounds(hunt: Path, errors: list):
    rounds = []
    path = hunt / "rounds.tsv"
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.strip().split("\t")
            if len(parts) >= 3:
                rounds.append({"round": int(parts[0]), "exit_code": int(parts[1]), "seconds": int(float(parts[2]))})
    except OSError as exc:
        errors.append("rounds.tsv: %s" % exc)
    except ValueError as exc:
        errors.append("rounds.tsv malformed: %s" % exc)
    return rounds


def read_procs(hunt: Path, errors: list):
    procs = collections.defaultdict(list)
    path = hunt / "procs.tsv"
    if not path.is_file():
        return procs
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.strip().split("\t")
            if len(parts) >= 3:
                procs[int(parts[0])].append({"start_epoch_ms": int(parts[1]), "first_seen_epoch_ms": int(parts[2])})
    except (OSError, ValueError) as exc:
        errors.append("procs.tsv: %s" % exc)
    return procs


def read_junits(hunt: Path, errors: list):
    """(totals, per_round_totals, crash events)."""
    totals = collections.Counter()
    per_round = collections.defaultdict(collections.Counter)
    events = {}
    for path in sorted(hunt.glob("r*/junit/**/*.xml")):
        rnd = _round_of(path, hunt)
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError) as exc:
            errors.append("%s: %s" % (path.name, exc))
            continue
        for case in root.iter("testcase"):
            nodeid = "%s::%s" % (case.get("classname", ""), case.get("name", ""))
            status = "passed"
            text = ""
            for child in case:
                if child.tag in ("failure", "error"):
                    status = "failed" if child.tag == "failure" else "error"
                    text = "%s\n%s" % (child.get("message") or "", child.text or "")
                    break
                if child.tag == "skipped":
                    status = "skipped"
                    break
            totals[status] += 1
            per_round[rnd][status] += 1
            if status not in ("failed", "error"):
                continue
            m = CRASH_RE.search(text)
            if not m:
                continue
            raw = m.group(1)
            code = int(raw, 16) if raw.lower().startswith("0x") else int(raw)
            tail = text.split(LAST_OUTPUT, 1)[1] if LAST_OUTPUT in text else ""
            digest = hashlib.sha1(tail.strip().encode("utf-8", "replace")).hexdigest()
            key = (rnd, code, digest)
            if key in events:
                events[key]["tests_hit"] += 1
                continue
            pm = PARENT_PID_RE.search(text)
            pid = int(pm.group(1) or pm.group(2)) if pm else None
            events[key] = {"round": rnd, "first_nodeid": nodeid, "code": code, "pid": pid, "tail_sha1": digest, "tests_hit": 1}
    return dict(totals), {k: dict(v) for k, v in per_round.items()}, list(events.values())


def read_cores(evidence: Path, procs, errors: list):
    cores = []
    base = evidence / "cores"
    for path in sorted(base.rglob("*.gdb.txt")) if base.is_dir() else []:
        m = CORE_NAME_RE.search(path.name)
        row = {"file": path.relative_to(evidence).as_posix(), "nodeid_folder": path.parent.relative_to(base).as_posix(), "pid": None, "epoch_s": None,
               "comm": None, "signal": None, "instant_s": None}
        if m:
            row.update(comm=m.group("comm"), pid=int(m.group("pid")), epoch_s=int(m.group("epoch")))
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if "Program terminated with signal" in line:
                        row["signal"] = line.strip()
                        break
        except OSError as exc:
            errors.append("%s: %s" % (path.name, exc))
        if row["pid"] in procs and row["epoch_s"] is not None:
            starts = [p["start_epoch_ms"] / 1000.0 for p in procs[row["pid"]] if p["start_epoch_ms"] / 1000.0 <= row["epoch_s"] + 1]
            if starts:
                row["instant_s"] = round(row["epoch_s"] - max(starts), 1)
                row["instant_note"] = "core time minus process start, +-1 s"
        cores.append(row)
    return cores


def _iso(text):
    """A datetime (UTC) from an ISO 8601 text with any number of fractional digits, or None."""
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?", str(text).strip())
    if not m:
        return None
    frac = ((m.group(3) or "0") + "000000")[:6]
    zone = m.group(4) or "Z"
    zone = "+00:00" if zone == "Z" else (zone if ":" in zone else zone[:3] + ":" + zone[3:])
    try:
        return datetime.datetime.fromisoformat("%sT%s.%s%s" % (m.group(1), m.group(2), frac, zone)).astimezone(datetime.timezone.utc)
    except ValueError:
        return None


def read_wer_events(hunt: Path, errors: list):
    path = hunt / "wer-events.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig", errors="replace") or "[]")
    except (OSError, ValueError) as exc:
        errors.append("wer-events.json: %s" % exc)
        return []
    if isinstance(data, dict):
        data = [data]
    events = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        message = str(item.get("Message") or "")
        row = {"time": item.get("TimeCreated"), "id": item.get("Id"), "provider": item.get("ProviderName"), "firefox": "firefox.exe" in message,
               "pid": None, "instant_s": None}
        pm = FAULT_PID_RE.search(message)
        if pm:
            row["pid"] = int(pm.group(1), 16)
        sm = FAULT_START_RE.search(message)
        when = _iso(row["time"]) if row["time"] else None
        if sm and when is not None:
            start = (int(sm.group(1), 16) - FILETIME_EPOCH) / 1e7
            row["instant_s"] = round(when.timestamp() - start, 1)
        row["message_head"] = message.strip().splitlines()[:8]
        events.append(row)
    return events


def read_dumps(dumps: Path, events, errors: list):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import ci_wer_dumps  # noqa: E402
    except Exception as exc:  # best effort
        ci_wer_dumps = None
        errors.append("ci_wer_dumps import: %r" % (exc,))
    rows = []
    for path in sorted(dumps.glob("*.dmp")) if dumps.is_dir() else []:
        row = {"file": path.name, "size_mb": round(path.stat().st_size / 1e6, 1), "pid": None}
        m = re.search(r"\.(\d+)\.dmp$", path.name)
        if m:
            row["pid"] = int(m.group(1))
        if ci_wer_dumps is not None:
            try:
                d = ci_wer_dumps.read_dump(path)
                row.update(exception="0x%08X" % d["code"] if "code" in d else None, thread_id=d.get("thread_id"),
                           module=d.get("module"), offset=("0x%X" % d["offset"]) if "offset" in d else None)
            except Exception as exc:  # unreadable dump
                row["error"] = "%s" % (exc,)
        match = [e for e in events if row["pid"] is not None and e.get("pid") == row["pid"] and e.get("provider") == "Application Error"]
        if match:
            row["instant_s"] = match[0]["instant_s"]
            row["event_time"] = match[0]["time"]
        rows.append(row)
    return rows


def log_tails(hunt: Path, pids, errors: list):
    out = {}
    for pid in sorted(p for p in pids if p is not None):
        pat = re.compile(r"(?<!\d)%d(?!\d)" % pid)
        files = {}
        for path in sorted(hunt.glob("r*/mozlog/*")):
            if not path.is_file() or not pat.search(path.name):
                continue
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as handle:
                    files["%s/%s" % (path.parent.parent.name, path.name)] = [l.rstrip("\n") for l in collections.deque(handle, maxlen=LOG_TAIL_LINES)]
            except OSError as exc:
                errors.append("%s: %s" % (path.name, exc))
        if files:
            out[str(pid)] = files
    return out


def build_md(s):
    ok = lambda v: "-" if v is None else str(v)
    lines = ["### newpage hunt: %s / %s / log %s" % (s["os"], s["file"], s["log"]), ""]
    t = s["testcases"]
    lines.append("rounds: %d, testcases: %d passed, %d failed, %d error, %d skipped" % (len(s["rounds"]), t.get("passed", 0), t.get("failed", 0), t.get("error", 0), t.get("skipped", 0)))
    lines.append("")
    lines.append("verdict: %s" % ("FOUND: %d crash event(s), %d core(s), %d dump(s), %d application error(s)" % (
        len(s["crash_events"]), len(s["cores"]), len(s["dumps"]), len([e for e in s["wer_events"] if e.get("firefox") and e.get("provider") == "Application Error"]))
        if s["found"] else "nothing found"))
    lines += ["", "| round | exit | seconds |", "|---|---|---|"] + ["| %d | %d | %d |" % (r["round"], r["exit_code"], r["seconds"]) for r in s["rounds"]]
    if s["crash_events"]:
        lines += ["", "crash events (browser exited)", "", "| round | code | pid | tests hit | first test |", "|---|---|---|---|---|"]
        lines += ["| %s | %s | %s | %d | %s |" % (ok(e["round"]), e["code"], ok(e["pid"]), e["tests_hit"], e["first_nodeid"]) for e in s["crash_events"]]
    if s["cores"]:
        lines += ["", "cores (gdb text)", "", "| pid | epoch | lived (s, +-1) | signal | test folder |", "|---|---|---|---|---|"]
        lines += ["| %s | %s | %s | %s | %s |" % (ok(c["pid"]), ok(c["epoch_s"]), ok(c["instant_s"]), ok(c["signal"]), c["nodeid_folder"]) for c in s["cores"]]
    if s["dumps"]:
        lines += ["", "dumps (WER)", "", "| file | MB | exception | module+offset | lived (s) |", "|---|---|---|---|---|"]
        lines += ["| %s | %s | %s | %s+%s | %s |" % (d["file"], d["size_mb"], ok(d.get("exception")), ok(d.get("module")), ok(d.get("offset")), ok(d.get("instant_s"))) for d in s["dumps"]]
    app = [e for e in s["wer_events"] if e.get("firefox")]
    if app:
        lines += ["", "firefox.exe events of the Application log", "", "| time | provider | id | pid | lived (s) |", "|---|---|---|---|---|"]
        lines += ["| %s | %s | %s | %s | %s |" % (ok(e["time"]), ok(e["provider"]), ok(e["id"]), ok(e["pid"]), ok(e["instant_s"])) for e in app]
    if s["log_tail"]:
        lines += ["", "moz log tails are in summary.json (log_tail) for pids: %s" % ", ".join(s["log_tail"])]
    if s["errors"]:
        lines += ["", "errors reading the evidence:"] + ["- %s" % e for e in s["errors"]]
    return "\n".join(lines) + "\n"


def summary(args) -> int:
    hunt = Path(args.dir)
    errors: list = []
    s = {"os": args.os, "file": args.file, "log": args.log, "rounds": [], "testcases": {}, "testcases_per_round": {}, "crash_events": [], "cores": [],
         "dumps": [], "wer_events": [], "log_tail": {}, "found": False, "errors": errors}
    try:
        s["rounds"] = read_rounds(hunt, errors)
        s["testcases"], s["testcases_per_round"], s["crash_events"] = read_junits(hunt, errors)
        if args.os == "linux":
            s["cores"] = read_cores(Path(args.evidence), read_procs(hunt, errors), errors)
        else:
            s["wer_events"] = read_wer_events(hunt, errors)
            s["dumps"] = read_dumps(Path(args.dumps), s["wer_events"], errors)
        pids = {e["pid"] for e in s["crash_events"]} | {c["pid"] for c in s["cores"]} | {d["pid"] for d in s["dumps"]}
        pids |= {e["pid"] for e in s["wer_events"] if e.get("firefox") and e.get("provider") == "Application Error"}
        s["log_tail"] = log_tails(hunt, pids, errors)
    except Exception as exc:  # never fail the step for a bad input
        errors.append("summary: %r" % (exc,))
    app_errors = [e for e in s["wer_events"] if e.get("firefox") and e.get("provider") == "Application Error"]
    s["found"] = bool(s["crash_events"] or s["cores"] or s["dumps"] or app_errors)
    try:
        hunt.mkdir(parents=True, exist_ok=True)
        (hunt / "summary.json").write_text(json.dumps(s, indent=2, sort_keys=True), encoding="utf-8", newline="\n")
        md = build_md(s)
        (hunt / "summary.md").write_text(md, encoding="utf-8", newline="\n")
        target = os.environ.get("GITHUB_STEP_SUMMARY")
        if target:
            with open(target, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(md + "\n")
        sys.stdout.write(md)
    except OSError as exc:
        sys.stderr.write("cannot write the summary: %s\n" % exc)
    return 1 if s["found"] else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("sample")
    a.add_argument("--out", required=True)
    a.add_argument("--interval", type=float, default=0.1)
    b = sub.add_parser("summary")
    b.add_argument("--dir", required=True)
    b.add_argument("--os", required=True, choices=("linux", "windows"))
    b.add_argument("--file", required=True)
    b.add_argument("--log", required=True, choices=("on", "off"))
    b.add_argument("--evidence", required=True)
    b.add_argument("--dumps", required=True)
    args = p.parse_args(argv)
    if args.cmd == "sample":
        return sample(args.out, args.interval)
    return summary(args)


if __name__ == "__main__":
    sys.exit(main())
