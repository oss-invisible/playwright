#!/usr/bin/env python3
"""TEMPORARY helper of the realness hunt workflow (.github/workflows/realness-networkerror-75-hunt.yml). Deleted with its branch. Never merged.

The hunt runs tests/test_realness_behind_a_declared_exit_e2e.py in a loop of fresh pytest rounds and keeps, for every browser launch of the file, the evidence
file the test writes (INVPW_REALNESS_EVIDENCE=always): <evidence>/realness-launch/*.json, one per launch. This script reads them.

    python scripts/hunt_realness_networkerror.py summary --dir HUNT_DIR --evidence DIR --os linux|windows --log on|off --shard N
        Reads what the loop kept (rounds.tsv, the junit of every round, the evidence of every launch, the moz logs) and writes HUNT_DIR/summary.json and
        HUNT_DIR/summary.md (the markdown goes to $GITHUB_STEP_SUMMARY too). Exit 1 when any launch failed, any junit testcase failed or errored, or any
        round ended with a pytest exit other than 0.

    python -I scripts/hunt_realness_networkerror.py aggregate --root FOLDER
        Reads only files: every summary.json and every evidence file below FOLDER (the downloaded artifacts), and prints ONE JSON: per OS and per log arm
        the jobs, the rounds, the launches, the junit totals, and the failed launches (compact). No import of the repository, no exec, no pickle.

Evidence file (schema 1), all times in seconds since the t0 of the fixture:
    label, exit_ip, outcome (passed|failed), failed_step, error, pid, worker, platform, wall_t0,
    instants {launch_start, launch_ready, context_ready, goto_start, goto_end, evaluate_start, evaluate_end, probe_end, failure, browser_closed},
    requests [{t, event, url, method, resource_type, status, failure}],
    gateway {port, t0, accepted [t], requests [[t, index, kind, detail]], connects [[host, port]], guard_refused [{t,...}],
             loopback [{index, host, port, t_start, t_upstream, upstream_port, outcome, error, t_end}]},
    doh {sent [[name, qtype, outcome, t]], answers [[name, qtype, via, outcome, delay]]},
    site {port, arrivals [{t, path, source, via_gateway}]}

Standard library only. Never raises on a missing or malformed input: the error is recorded in the summary.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NETWORK_ERROR = "NetworkError"
EVIDENCE_DIR = "realness-launch"
MOZLOG_LINES = 5          # lines kept of a moz log that names the site port
TESTS_LISTED = 40         # NetworkError testcases listed in the summary
ARTIFACT_RE = re.compile(r"hunt-(linux|windows)-log-(on|off)-(\d+)-(\d+)")


# ------------------------------------------------------------------------------------------------ reading

def _load_json(path: Path, errors: list):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    except (OSError, ValueError) as exc:
        errors.append("%s: %s" % (path.name, exc))
        return None


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _first_line(text):
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    return lines[0][:300] if lines else ""


def read_rounds(hunt: Path, errors: list):
    """rounds.tsv: n, exit code, seconds, and (when the loop wrote it) the epoch the round started at."""
    rounds = []
    path = hunt / "rounds.tsv"
    if not path.is_file():
        return rounds
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.strip().split("\t")
            if len(parts) >= 3:
                row = {"round": int(parts[0]), "exit_code": int(parts[1]), "seconds": int(float(parts[2]))}
                if len(parts) >= 4 and parts[3].strip():
                    row["start_epoch"] = float(parts[3])
                rounds.append(row)
    except OSError as exc:
        errors.append("rounds.tsv: %s" % exc)
    except ValueError as exc:
        errors.append("rounds.tsv malformed: %s" % exc)
    return rounds


def _round_of_path(path: Path, base: Path):
    try:
        parts = path.relative_to(base).parts
    except ValueError:
        parts = path.parts
    for part in parts:
        m = re.fullmatch(r"r(\d+)", part)
        if m:
            return int(m.group(1))
    return None


def read_junits(hunt: Path, errors: list):
    """(totals, listing of the NetworkError testcases). totals: tests, passed, failed, errors, skipped, networkerror."""
    totals = collections.Counter()
    hits = []
    seen = set()
    for path in sorted(hunt.glob("r*/junit/**/*.xml")):
        rnd = _round_of_path(path, hunt)
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError) as exc:
            errors.append("%s: %s" % (path.name, exc))
            continue
        for case in root.iter("testcase"):
            totals["tests"] += 1
            status, text = "passed", ""
            for child in case:
                if child.tag in ("failure", "error"):
                    status = "failed" if child.tag == "failure" else "errors"
                    text = "%s\n%s" % (child.get("message") or "", child.text or "")
                    break
                if child.tag == "skipped":
                    status = "skipped"
                    break
            totals[status] += 1
            if status in ("failed", "errors") and NETWORK_ERROR in text:
                totals["networkerror"] += 1
                key = (rnd, case.get("classname", ""), case.get("name", ""))
                if key not in seen and len(hits) < TESTS_LISTED:
                    seen.add(key)
                    at = text.find(NETWORK_ERROR)
                    hits.append({"round": rnd, "nodeid": "%s::%s" % key[1:], "kind": status,
                                 "line": _first_line(text[max(0, at - 120):at + 200])})
    out = {k: int(totals.get(k, 0)) for k in ("tests", "passed", "failed", "errors", "skipped", "networkerror")}
    return out, hits


def read_evidence(evidence: Path, errors: list):
    """[(path, data)] of every file of <evidence>/realness-launch/, sorted."""
    rows = []
    base = evidence / EVIDENCE_DIR
    for path in sorted(base.glob("*.json")) if base.is_dir() else []:
        data = _load_json(path, errors)
        if isinstance(data, dict):
            rows.append((path, data))
    return rows


# ------------------------------------------------------------------------------------------------ one failed launch

def _window(ev: dict):
    """[goto_start - 1, failure + 1] in the fixture's seconds (the failure falls back to the latest instant, the start to 0)."""
    inst = ev.get("instants") if isinstance(ev.get("instants"), dict) else {}
    start = _num(inst.get("goto_start"))
    failure = _num(inst.get("failure"))
    if failure is None:
        known = [v for v in (_num(x) for x in inst.values()) if v is not None]
        failure = max(known) if known else 0.0
    return (start if start is not None else 0.0) - 1.0, failure + 1.0


def _in(t, window):
    t = _num(t)
    return t is not None and window[0] <= t <= window[1]


def _row_t(row, index=0):
    if isinstance(row, dict):
        return row.get("t")
    if isinstance(row, (list, tuple)) and len(row) > index:
        return row[index]
    return None


def round_for(wall_t0, rounds, path: Path, base: Path):
    """The round of a launch: the r<NN> of its path when it has one, else the last round that had started at its wall_t0."""
    named = _round_of_path(path, base)
    if named is not None:
        return named
    t0 = _num(wall_t0)
    started = [r for r in rounds if "start_epoch" in r]
    if t0 is None or not started:
        return None
    before = [r for r in started if r["start_epoch"] <= t0 + 1.0]
    return before[-1]["round"] if before else None


def mozlog_files(hunt: Path, rnd, port, errors: list):
    """The moz log files of round `rnd` that contain `:<port>`, with their first lines naming it."""
    found = {}
    if rnd is None or port is None:
        return found
    needle = ":%s" % port
    folder = hunt / ("r%02d" % rnd) / "mozlog"
    for path in sorted(folder.glob("*")) if folder.is_dir() else []:
        if not path.is_file():
            continue
        lines, count = [], 0
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if needle in line:
                        count += 1
                        if len(lines) < MOZLOG_LINES:
                            lines.append(line.rstrip("\n")[:300])
        except OSError as exc:
            errors.append("%s: %s" % (path.name, exc))
            continue
        if count:
            found["r%02d/%s" % (rnd, path.name)] = {"lines_with_port": count, "first": lines}
    return found


def failed_launch(path: Path, ev: dict, rnd, hunt, errors: list, detail: bool = True) -> dict:
    """The record of one failed launch. detail=False is the compact form of the aggregate."""
    inst = ev.get("instants") if isinstance(ev.get("instants"), dict) else {}
    gateway = ev.get("gateway") if isinstance(ev.get("gateway"), dict) else {}
    site = ev.get("site") if isinstance(ev.get("site"), dict) else {}
    doh = ev.get("doh") if isinstance(ev.get("doh"), dict) else {}
    requests = [r for r in (ev.get("requests") or []) if isinstance(r, dict)]
    port = site.get("port")
    window = _window(ev)
    goto_end = _num(inst.get("goto_end"))
    failed = [{"t": r.get("t"), "url": r.get("url"), "failure": r.get("failure")} for r in requests if r.get("event") == "requestfailed"]
    urls = {r["url"] for r in failed if r.get("url")}
    if urls:
        of_url = [r for r in requests if r.get("url") in urls]
    else:
        lo = _num(inst.get("evaluate_start"))
        of_url = [r for r in requests if lo is not None and _in(r.get("t"), (lo - 0.5, window[1]))]
    loopback = [r for r in (gateway.get("loopback") or []) if isinstance(r, dict) and port is not None and r.get("port") == port]
    row = {
        "file": path.name, "round": rnd, "label": ev.get("label"), "exit_ip": ev.get("exit_ip"), "platform": ev.get("platform"), "pid": ev.get("pid"),
        "worker": ev.get("worker"), "failed_step": ev.get("failed_step"), "error": _first_line(ev.get("error")),
        "failure": inst.get("failure"), "goto_end": inst.get("goto_end"), "site_port": port,
        "requestfailed": failed, "loopback_to_site": loopback,
    }
    if not detail:
        return row
    after = goto_end if goto_end is not None else (_num(inst.get("goto_start")) or 0.0)
    row.update({
        "instants": inst,
        "window": [round(window[0], 3), round(window[1], 3)],
        "requests_of_the_failing_url": of_url,
        "gateway_accepted_in_window": [t for t in (gateway.get("accepted") or []) if _in(t, window)],
        "gateway_requests_in_window": [r for r in (gateway.get("requests") or []) if _in(_row_t(r, 0), window)],
        "gateway_guard_refused": gateway.get("guard_refused") or [],
        "site_arrivals_after_goto_end": [a for a in (site.get("arrivals") or []) if isinstance(a, dict) and (_num(a.get("t")) or 0.0) > after],
        "doh_sent_in_window": [d for d in (doh.get("sent") or []) if _in(_row_t(d, 3), window)],
        "mozlog": mozlog_files(hunt, rnd, port, errors) if hunt is not None else {},
    })
    return row


# ------------------------------------------------------------------------------------------------ summary

def _t(value):
    return "-" if value is None else ("%.3f" % value if isinstance(value, float) else str(value))


def build_md(s: dict) -> str:
    lines = ["### realness hunt: %s / log %s / shard %s" % (s["os"], s["log"], s["shard"]), ""]
    j = s["junit"]
    lines.append("rounds: %d (exit codes: %s), seconds: %s" % (len(s["rounds"]), ",".join(str(r["exit_code"]) for r in s["rounds"]) or "-",
                                                              ",".join(str(r["seconds"]) for r in s["rounds"]) or "-"))
    lines.append("junit over all rounds: %d tests, %d passed, %d failed, %d errors, %d skipped; %d of the failures or errors say %s"
                 % (j["tests"], j["passed"], j["failed"], j["errors"], j["skipped"], j["networkerror"], NETWORK_ERROR))
    lines.append("launches (evidence files): %d, %d passed, %d failed" % (s["launches"]["total"], s["launches"]["passed"], s["launches"]["failed"]))
    lines += ["", "verdict: %s" % ("FOUND: %d failed launch(es), %d junit failure(s)/error(s), %d round(s) with a non-zero exit"
                                   % (s["launches"]["failed"], j["failed"] + j["errors"], len(s["rounds_nonzero"])) if s["found"] else "nothing found")]
    if s["networkerror_tests"]:
        lines += ["", "testcases that say %s" % NETWORK_ERROR, ""]
        lines += ["- r%s %s (%s): %s" % (h["round"], h["nodeid"], h["kind"], h["line"]) for h in s["networkerror_tests"]]
    for f in s["failed_launches"]:
        lines += ["", "#### failed launch %s (round %s, %s)" % (f["file"], f["round"], f["label"]), "",
                  "- failed_step: %s; error: %s" % (f["failed_step"], f["error"]),
                  "- failure at %s s, goto_end %s s, pid %s, worker %s, site port %s" % (_t(f["failure"]), _t(f["goto_end"]), f["pid"], f["worker"], f["site_port"]),
                  "- requestfailed (%d): %s" % (len(f["requestfailed"]), "; ".join("%s %s %s" % (_t(r["t"]), r["url"], r["failure"]) for r in f["requestfailed"]) or "-"),
                  "- requests of the failing url: %d; gateway loopback records to the site: %d" % (len(f["requests_of_the_failing_url"]), len(f["loopback_to_site"]))]
        for r in f["loopback_to_site"]:
            lines.append("  - loopback %s: %s -> %s upstream, %s %s (t_end %s)" % (r.get("index"), _t(r.get("t_start")), _t(r.get("t_upstream")),
                                                                              r.get("outcome"), r.get("error") or "", _t(r.get("t_end"))))
        lines.append("- in [%s, %s]: gateway accepted %d, gateway requests %d, DoH sent %d; site arrivals after goto_end: %d"
                     % (_t(f["window"][0]), _t(f["window"][1]), len(f["gateway_accepted_in_window"]), len(f["gateway_requests_in_window"]),
                        len(f["doh_sent_in_window"]), len(f["site_arrivals_after_goto_end"])))
        if f["mozlog"]:
            lines.append("- moz logs naming the site port: %s" % ", ".join("%s (%d lines)" % (k, v["lines_with_port"]) for k, v in f["mozlog"].items()))
    if s["errors"]:
        lines += ["", "errors reading the evidence:"] + ["- %s" % e for e in s["errors"]]
    return "\n".join(lines) + "\n"


def summary(args) -> int:
    hunt, evidence = Path(args.dir), Path(args.evidence)
    errors: list = []
    s = {"os": args.os, "log": args.log, "shard": args.shard, "rounds": [], "rounds_nonzero": [],
         "junit": {k: 0 for k in ("tests", "passed", "failed", "errors", "skipped", "networkerror")}, "networkerror_tests": [],
         "launches": {"total": 0, "passed": 0, "failed": 0}, "failed_launches": [], "found": False, "errors": errors}
    try:
        s["rounds"] = read_rounds(hunt, errors)
        s["rounds_nonzero"] = [r for r in s["rounds"] if r["exit_code"] != 0]
        s["junit"], s["networkerror_tests"] = read_junits(hunt, errors)
        rows = read_evidence(evidence, errors)
        s["launches"]["total"] = len(rows)
        for path, ev in rows:
            if ev.get("outcome") == "passed":
                s["launches"]["passed"] += 1
                continue
            s["launches"]["failed"] += 1
            rnd = round_for(ev.get("wall_t0"), s["rounds"], path, evidence)
            s["failed_launches"].append(failed_launch(path, ev, rnd, hunt, errors))
    except Exception as exc:  # never fail the step for a bad input
        errors.append("summary: %r" % (exc,))
    s["found"] = bool(s["launches"]["failed"] or s["junit"]["failed"] or s["junit"]["errors"] or s["rounds_nonzero"])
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


# ------------------------------------------------------------------------------------------------ aggregate

def _arm_of(path: Path, root: Path):
    """(os, log arm, job folder name) from the artifact folder in the path, or (None, None, '.')."""
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        parts = path.parts
    for part in parts:
        m = ARTIFACT_RE.fullmatch(part)
        if m:
            return m.group(1), m.group(2), part
    return None, None, "."


def aggregate(args) -> int:
    root = Path(args.root)
    errors: list = []
    jobs = {}                      # job folder -> summary dict (or {})
    for path in sorted(root.rglob("summary.json")):
        data = _load_json(path, errors)
        if isinstance(data, dict) and "launches" in data and "junit" in data:
            os_name, log, job = _arm_of(path, root)
            jobs[(job if job != "." else str(path.parent.parent))] = {"summary": data, "os": data.get("os") or os_name, "log": data.get("log") or log}
    arms = collections.defaultdict(lambda: {"jobs": 0, "rounds": 0, "rounds_nonzero_exit": 0, "launches": {"total": 0, "passed": 0, "failed": 0},
                                             "junit": {k: 0 for k in ("tests", "passed", "failed", "errors", "skipped", "networkerror")}})
    failed = []
    for job, rec in sorted(jobs.items()):
        a = arms["%s/%s" % (rec["os"], rec["log"])]
        s = rec["summary"]
        a["jobs"] += 1
        a["rounds"] += len(s.get("rounds") or [])
        a["rounds_nonzero_exit"] += len(s.get("rounds_nonzero") or [])
        for k in a["junit"]:
            a["junit"][k] += int((s.get("junit") or {}).get(k, 0) or 0)
    # the launches are counted from the evidence files themselves, whether or not their job wrote a summary
    by_job_rounds = {job: (rec["summary"].get("rounds") or []) for job, rec in jobs.items()}
    for path in sorted(root.rglob("*.json")):
        if path.parent.name != EVIDENCE_DIR:
            continue
        ev = _load_json(path, errors)
        if not isinstance(ev, dict):
            continue
        os_name, log, job = _arm_of(path, root)
        if job == ".":
            # an evidence folder next to a hunt folder of the same artifact root: <job>/invpw-evidence/realness-launch/x.json
            job = str(path.parent.parent.parent)
        sibling = jobs.get(job)
        os_name = os_name or (sibling or {}).get("os")
        log = log or (sibling or {}).get("log")
        a = arms["%s/%s" % (os_name, log)]
        a["launches"]["total"] += 1
        if ev.get("outcome") == "passed":
            a["launches"]["passed"] += 1
            continue
        a["launches"]["failed"] += 1
        rnd = round_for(ev.get("wall_t0"), by_job_rounds.get(job, []), path, path.parent.parent)
        row = failed_launch(path, ev, rnd, None, errors, detail=False)
        row.update({"os": os_name, "log": log, "job": job if job != "." else None, "path": path.relative_to(root).as_posix()})
        failed.append(row)
    out = {"root": str(root), "arms": {k: arms[k] for k in sorted(arms)}, "failed_launches": failed, "errors": errors}
    json.dump(out, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("summary")
    a.add_argument("--dir", required=True)
    a.add_argument("--evidence", required=True)
    a.add_argument("--os", required=True, choices=("linux", "windows"))
    a.add_argument("--log", required=True, choices=("on", "off"))
    a.add_argument("--shard", required=True)
    b = sub.add_parser("aggregate")
    b.add_argument("--root", required=True)
    args = p.parse_args(argv)
    return summary(args) if args.cmd == "summary" else aggregate(args)


if __name__ == "__main__":
    sys.exit(main())
