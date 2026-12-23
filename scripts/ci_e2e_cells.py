#!/usr/bin/env python3
"""The named e2e tests, and nothing else (.github/workflows/e2e-cells.yml).

NOT a gate and not a proof to merge: the verdict on a commit stays the `branch` round on that exact commit.

  plan   checks the names, and says which systems to run and whether a named test asks for the retail Firefox
  step   prints the `run` block of a step of e2e.yml, so the setup of a cell has one recipe, the one of e2e.yml
  run    runs each named test `repeat` times, each time as its own pytest process, and prints the table

A test that e2e.yml runs as root (its ROOT_* and TRAP_* lists) runs here as root in the private resolver too, and one
of its SANDBOX_* lists gets the same sysctl; the lists are read from e2e.yml, never copied.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E2E = ROOT / ".github" / "workflows" / "e2e.yml"
NOTICE = ("Not a gate and not a proof to merge: the verdict on a commit stays the `branch` round on that exact commit.")
MAX_REPEAT = 30
#: No new pytest process starts after this many seconds, so the table is printed before the limit of the step.
BUDGET_S = 12 * 60
_NAME = re.compile(r"tests/[A-Za-z0-9_./-]+\.py(::.+)?")


def names(text: str) -> list[str]:
    """The named tests, checked: files or node ids under tests/ that are in the tree."""
    wanted = text.split()
    if not wanted:
        sys.exit("`tests` is empty: name test files or node ids under tests/, separated by spaces")
    for name in wanted:
        if not _NAME.fullmatch(name) or ".." in name.split("::")[0]:
            sys.exit("%r is not a test file or node id under tests/" % name)
        if not (ROOT / name.split("::")[0]).is_file():
            sys.exit("%s is not in this tree (the ref of the dispatch)" % name.split("::")[0])
    return wanted


def step_block(text: str, job: str, step: str) -> str:
    """The shell of the `run: |` of the step named `step` of the job `job` of a workflow."""
    block = re.search(r"(?ms)^  %s:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)" % re.escape(job), text)
    if block is None:
        sys.exit("e2e.yml has no job %r" % job)
    found = re.search(r"(?ms)^      - name: %s\n((?:(?!      - ).)*?)^        run: \|\n((?:(?:          [^\n]*)?\n)+)"
                      % re.escape(step), block.group(1))
    if found is None:
        sys.exit("the job %s of e2e.yml has no step %r with a `run: |`" % (job, step))
    return "".join(line[10:] or "\n" for line in found.group(2).splitlines(keepends=True))


def listed(text: str, key: str) -> list[str]:
    """Every word of every `key:` of the env blocks of e2e.yml (one line, or a folded `>-` block)."""
    words: list[str] = []
    for found in re.finditer(r"(?m)^( +)%s: *(.*)\n((?:\1 +.*\n)*)" % key, text):
        value = found.group(3) if found.group(2).startswith(">") else found.group(2)
        words += value.split()
    return words


def cells(wanted: list[str], text: str) -> list[tuple[str, str]]:
    """(kind, name) of each pytest process of one repeat: kind is "user", "root" or "sandbox"."""
    root_files = set(listed(text, "ROOT_FILES"))
    root_nodes = listed(text, "ROOT_NODES") + listed(text, "TRAP_NODES")
    sandbox = set(listed(text, "SANDBOX_FILES")) | set(listed(text, "SANDBOX_NODES"))
    out: list[tuple[str, str]] = []
    for name in wanted:
        file, bare = name.split("::")[0], name.split("[")[0]
        if file in root_files or bare in root_nodes:
            out.append(("root", name))
            continue
        out.append(("sandbox" if file in sandbox or bare in sandbox else "user", name))
        if "::" not in name:
            out += [("root", node) for node in root_nodes if node.split("::")[0] == file]
    return out


def read_junit(path: Path) -> list[tuple[str, str, float, str]]:
    """(test, outcome, seconds, first line of the first failure) of each case."""
    cases = []
    for case in ET.parse(path).getroot().iter("testcase"):
        outcome, why = "passed", ""
        for child in case:
            if child.tag in ("failure", "error"):
                lines = (child.get("message") or "").strip().splitlines()
                outcome, why = "failed", lines[0][:200] if lines else child.tag
                break
            if child.tag == "skipped":
                outcome, why = "skipped", (child.get("message") or "")[:200]
        cases.append(("%s::%s" % (case.get("classname"), case.get("name")), outcome, float(case.get("time") or 0), why))
    return cases


def table(results: dict[str, dict], notes: list[str]) -> str:
    rows = ["| test | passed/failed | seconds (mean) | first failed assertion |", "|---|---|---|---|"]
    for test, r in results.items():
        skipped = " (%d skipped)" % r["skipped"] if r["skipped"] else ""
        rows.append("| %s | %d/%d%s | %.1f | %s |" % (test, r["passed"], r["failed"], skipped,
                                                     r["seconds"] / max(1, r["runs"]), r["why"].replace("|", "\\|")))
    return "\n".join([NOTICE, ""] + rows + notes) + "\n"


def command(kind: str, name: str, ff: str, out: Path, env: dict[str, str]) -> tuple[list[str], Path]:
    """The command of one pytest process and the junit it writes."""
    if kind == "root":
        junit = out / "root.xml"
        keep = ["%s=%s" % (k, v) for k, v in (("INVPW_REQUIRE_TRAP", "1"), ("PATH", env["PATH"]),
                                             ("INVPW_BINARY_PATH", ff), ("STEALTHFOX_E2E_BINARY", ff))]
        return (["sudo", "-H", "-E", "env", "-u", "PYTEST_ADDOPTS", "-u", "XDG_RUNTIME_DIR", "-u", "DISPLAY", "-u", "XAUTHORITY"] + keep
                + ["bash", "scripts/ci_run_in_private_resolver.sh", "python", "-m", "pytest", name, "-m", "e2e", "-o", "addopts=",
                   "-o", "junit_family=xunit2", "-v", "--tb=short", "--timeout", "420", "-p", "no:cacheprovider",
                   "-p", "no:rerunfailures", "-rfEs", "--junitxml=%s" % junit]), junit
    env["INVPW_E2E_JUNIT_DIR"] = str(out)
    return [sys.executable, "-u", "scripts/run_e2e.py", ff, name, "-n", "1"], out / "e2e-junit-e2e.xml"


def run(wanted: list[str], repeat: int, ff: str, work: Path) -> int:
    planned = cells(wanted, E2E.read_text(encoding="utf-8"))
    linux = sys.platform.startswith("linux")
    root_ff = ff
    if linux and any(kind == "sandbox" for kind, _ in planned):
        subprocess.run(["sudo", "sysctl", "-w", "kernel.apparmor_restrict_unprivileged_userns=0"], check=True)
    if linux and any(kind == "root" for kind, _ in planned):
        # Root runs a root-owned copy of the engine, as in e2e.yml.
        for cmd in (["rm", "-rf", "/opt/ff"], ["cp", "-a", os.path.dirname(ff), "/opt/ff"],
                    ["chown", "-R", "root:root", "/opt/ff"], ["chmod", "-R", "go+rX", "/opt/ff"]):
            subprocess.run(["sudo"] + cmd, check=True)
        root_ff = "/opt/ff/" + os.path.basename(ff)
    results: dict[str, dict] = {}
    notes: list[str] = []
    began = time.monotonic()
    done = 0
    for turn in range(1, repeat + 1):
        for index, (kind, name) in enumerate(planned):
            if time.monotonic() - began > BUDGET_S:
                break
            out = work / ("%d-%d" % (turn, index))
            shutil.rmtree(out, ignore_errors=True)
            out.mkdir(parents=True)
            env = dict(os.environ)
            if kind == "root" and not linux:
                kind = "user"  # there is no root run on Windows: the test skips or runs as it does in e2e.yml
            cmd, junit = command(kind, name, root_ff if kind == "root" else ff, out, env)
            print("\n=== repeat %d of %d: %s (%s)" % (turn, repeat, name, kind), flush=True)
            code = subprocess.run(cmd, cwd=ROOT, env=env).returncode
            done += 1
            cases = read_junit(junit) if junit.is_file() else []
            if not cases or (code != 0 and not any(c[1] == "failed" for c in cases)):
                cases = cases + [(name, "failed", 0.0, "pytest ended with exit code %d and no failed case" % code)]
            for test, outcome, seconds, why in cases:
                r = results.setdefault(test, {"passed": 0, "failed": 0, "skipped": 0, "runs": 0, "seconds": 0.0, "why": ""})
                r[outcome] += 1
                r["runs"] += 1
                r["seconds"] += seconds
                if outcome == "failed" and not r["why"]:
                    r["why"] = why
    if done < repeat * len(planned):
        notes = ["", "STOPPED AT THE TIME LIMIT: %d of %d pytest processes ran. Lower `repeat` or name fewer tests." % (done, repeat * len(planned))]
    text = table(results, notes)
    print("\n" + text, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text)
    passed = sum(r["passed"] for r in results.values())
    failed = sum(r["failed"] for r in results.values())
    return 1 if failed or notes or not passed else 0


def plan(wanted: list[str], system: str, repeat: str) -> dict[str, str]:
    if not repeat.isdigit() or not 1 <= int(repeat) <= MAX_REPEAT:
        sys.exit("`repeat` is a number from 1 to %d, not %r" % (MAX_REPEAT, repeat))
    retail = any(re.search(r"_retail_reference|INVPW_RETAIL_FIREFOX", (ROOT / n.split("::")[0]).read_text(encoding="utf-8")) for n in wanted)
    return {"linux": json.dumps(system in ("linux", "both")), "windows": json.dumps(system in ("windows", "both")),
            "retail": json.dumps(retail)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="what", required=True)
    sub.add_parser("plan")
    step = sub.add_parser("step")
    step.add_argument("--job", required=True)
    step.add_argument("--name", required=True)
    runner = sub.add_parser("run")
    runner.add_argument("--ff", required=True)
    args = parser.parse_args(argv)
    if args.what == "step":
        sys.stdout.write(step_block(E2E.read_text(encoding="utf-8"), args.job, args.name))
        return 0
    wanted = names(os.environ.get("CELLS_TESTS", ""))
    repeat = os.environ.get("CELLS_REPEAT") or "1"
    if args.what == "plan":
        out = plan(wanted, os.environ.get("CELLS_OS") or "both", repeat)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.writelines("%s=%s\n" % item for item in out.items())
        print(NOTICE, out)
        return 0
    return run(wanted, int(repeat), args.ff, Path(os.environ["RUNNER_TEMP"]) / "cells")


if __name__ == "__main__":
    sys.exit(main())
