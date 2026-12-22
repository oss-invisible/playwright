"""The rare reds, looked for in the pull request that raises the version, before the merge.

The tree that will be published runs the unit suite five times on each of its six legs and the whole e2e
workflow three times (its own run and two copies called by tests.yml), all side by side, and `gate` wants
every one green. Any other pull request runs what it ran before.

  raised     is the version of this tree another one than the version of main, now?
  gate       the verdict on the copies, from the results of the jobs
  first-e2e  wait for the e2e run of this pull request itself (the first of the three) and refuse unless green
  reds       the test, the copy and the leg of every red job of this run, without opening a log
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import tomllib

#: how many times each leg of the unit suite runs: once, or five times when the version is raised.
UNIT_COPIES_RAISED = 5


def version_of(text: str) -> str:
    version = tomllib.loads(text)["project"]["version"]
    if not isinstance(version, str) or not version:
        raise ValueError("project.version is empty")
    return version


def raised(head_text: str, main_text: str) -> bool:
    """Any other version than main's, read from both files; a file that does not say it raises."""
    return version_of(head_text) != version_of(main_text)


def copies(is_raised: bool) -> list[int]:
    return list(range(1, UNIT_COPIES_RAISED + 1)) if is_raised else [1]


def gate_problems(*, raised_result: str, is_raised: str, unit: str, copy2: str, copy3: str) -> list[str]:
    """Why the copies do not pass. Results are those of `needs.<job>.result`; `is_raised` is the output of the job."""
    if raised_result != "success":
        return ["the version of this tree could not be compared with main's (job version-raised: %s)" % (raised_result or "none")]
    if is_raised == "false":
        return []
    if is_raised != "true":
        return ["the job version-raised said neither true nor false: %r" % is_raised]
    wanted = (("the unit suite, five copies of each leg", unit), ("the second e2e", copy2), ("the third e2e", copy3))
    return ["this change raises the version, and %s ended in %r (success is the only green)" % (what, result)
            for what, result in wanted if result != "success"]


_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_RED_LINES = (
    re.compile(r"\b(?:FAILED|ERROR) (tests/\S+)"),
    re.compile(r"(tests/\S+::\S+) (?:FAILED|ERROR)\b"),
    re.compile(r"(VERDICT RED .*)$"),
)


def red_names(log: str, limit: int = 20) -> list[str]:
    """The test names and judge lines of one job's log, each once, in the order they appear."""
    found: list[str] = []
    for line in log.splitlines():
        line = _ANSI.sub("", line)
        for pattern in _RED_LINES:
            match = pattern.search(line)
            if match:
                name = match.group(1).rstrip()
                if name not in found:
                    found.append(name)
                break
    return found if len(found) <= limit else found[:limit] + ["... and %d more" % (len(found) - limit)]


def describe_red(job: dict, log: str) -> list[str]:
    """The lines `gate` prints for one red job: its name carries the copy and the leg."""
    names = red_names(log)
    if not names:
        steps = [s["name"] for s in job.get("steps") or [] if s.get("conclusion") in ("failure", "cancelled", "timed_out")]
        names = ["no test named in its log; step: %s" % (", ".join(steps) or "none ran to a verdict")]
    return ["::error::%s (%s): %s" % (job["name"], job["conclusion"], name) for name in names]


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def _print_reds(repo: str, run_id: str, copy: str = "") -> None:
    """`copy` goes before the job name of a run whose names do not say their copy (the first e2e, a run of e2e.yml)."""
    pages = _gh("api", "--paginate", "repos/%s/actions/runs/%s/jobs?per_page=100" % (repo, run_id), "--jq", ".jobs[] | @json")
    for job in (json.loads(line) for line in pages.splitlines() if line.strip()):
        if job.get("conclusion") not in ("failure", "cancelled", "timed_out"):
            continue
        try:
            # the log of a job carries terminal colours, and `gh` gives it only with this flag
            log = _gh("api", "--allow-escape-sequences", "repos/%s/actions/jobs/%s/logs" % (repo, job["id"]))
        except subprocess.CalledProcessError as exc:
            log = ""
            print("::warning::the log of %s was not read: %s" % (job["name"], exc.stderr.strip()))
        print("\n".join(describe_red({**job, "name": copy + job["name"]}, log)))


def first_e2e_problem(runs: list[dict]) -> str | None:
    """None when the e2e run of this head is green; "" while it is not over; else why not."""
    if not runs:
        return "no e2e run of this commit exists"
    last = max(runs, key=lambda r: r["run_number"])
    if last["status"] != "completed":
        return ""
    if last["conclusion"] != "success":
        return "the e2e run of this pull request ended in %r: %s" % (last["conclusion"], last["html_url"])
    return None


def _wait_first_e2e(repo: str, sha: str, minutes: float) -> tuple[str | None, str]:
    """(why the first e2e is not green or None, the id of its run when it ended red)."""
    deadline = time.time() + minutes * 60
    while True:
        answer = _gh("api", "repos/%s/actions/workflows/e2e.yml/runs?head_sha=%s&event=pull_request" % (repo, sha))
        found = json.loads(answer)["workflow_runs"]
        problem = first_e2e_problem(found)
        if problem != "":
            return problem, str(max(found, key=lambda r: r["run_number"])["id"]) if problem and found else ""
        if time.time() >= deadline:
            return "the e2e run of this pull request did not end in %g minutes" % minutes, ""
        print("the e2e run of this pull request is still going - waiting")
        time.sleep(30)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ci_hunt.py")
    sub = ap.add_subparsers(dest="command", required=True)
    a = sub.add_parser("raised")
    a.add_argument("--head", required=True, help="pyproject.toml of this tree")
    a.add_argument("--main", required=True, help="pyproject.toml of main, as it is now")
    a.add_argument("--force", action="store_true", help="a hand run that asks for the copies")
    sub.add_parser("gate")
    a = sub.add_parser("first-e2e")
    a.add_argument("--repo", required=True)
    a.add_argument("--sha", required=True)
    a.add_argument("--wait-minutes", type=float, default=60.0)
    a = sub.add_parser("reds")
    a.add_argument("--repo", required=True)
    a.add_argument("--run", required=True)
    ns = ap.parse_args(argv)

    if ns.command == "raised":
        with open(ns.head, encoding="utf-8") as head, open(ns.main, encoding="utf-8") as main_file:
            answer = raised(head.read(), main_file.read()) or ns.force
        lines = "raised=%s\ncopies=%s\n" % ("true" if answer else "false", json.dumps(copies(answer)))
        print(lines, end="")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
                out.write(lines)
        return 0
    if ns.command == "gate":
        problems = gate_problems(raised_result=os.environ.get("RAISED_RESULT", ""), is_raised=os.environ.get("RAISED", ""),
                                 unit=os.environ.get("UNIT", ""), copy2=os.environ.get("COPY_2", ""), copy3=os.environ.get("COPY_3", ""))
        for problem in problems:
            print("::error::%s" % problem)
        return 1 if problems else 0
    if ns.command == "first-e2e":
        problem, red_run = _wait_first_e2e(ns.repo, ns.sha, ns.wait_minutes)
        if problem:
            print("::error::%s" % problem)
        if red_run:
            _print_reds(ns.repo, red_run, copy="copy 1 / ")
        return 1 if problem else 0
    _print_reds(ns.repo, ns.run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
