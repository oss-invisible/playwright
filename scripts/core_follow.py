"""A release line follows invisible-core by itself: it proposes the pin, the number, a changelog entry and the gate lock in a pull request, nothing else.

`propose` runs in core-follow.yml on a timer, on the checked out line. It reads the index and nothing else: when the
newest invisible-core of the line's engine is the one already pinned it does nothing. When it is newer it commits the
changes (the lock compiled by ci_py_lock.py against the core at its tag) on a branch of its own, `follow/core-<version>-<head of the line>`.
It writes two lines to $GITHUB_OUTPUT: `proposed=<branch>`, the branch that stands for the newer core (the workflow opens its
pull request into the line when there is none), and `branch=<branch>`, the branch that still needs its round started.
The line moves only when that pull request is merged: the follow neither pushes to the line, nor tags, nor publishes.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_py_lock as lock  # noqa: E402

PYPROJECT = "pyproject.toml"
CHANGELOG = "CHANGELOG.md"
LOCK_IN = "ci/py-lock/gate.in"
LOCK_TXT = "ci/py-lock/gate.txt"
PLAYWRIGHT_PIN = "scripts/playwright_pin.txt"
CORE_PYPROJECT = "https://raw.githubusercontent.com/oss-invisible/core/v{}/pyproject.toml"
TOUCHED = [CHANGELOG, LOCK_IN, LOCK_TXT, PYPROJECT]
PIN = re.compile(r'("invisible[-_]core==)([0-9]+\.[0-9]+\.[0-9]+)(")')
VERSION = re.compile(r'(?m)^(version = ")([0-9]+\.[0-9]+\.[0-9]+)(")')
UNRELEASED = "## [Unreleased]\n"


class Refused(Exception):
    """The state needs a person: the step is red."""


def key(version: str) -> tuple:
    return tuple(int(p) for p in version.split("."))


def newest(releases: dict, major: str) -> str | None:
    """The highest X.Y.Z of this engine that has a wheel that is not yanked."""
    found = [v for v, files in releases.items()
             if re.fullmatch(rf"{major}\.[0-9]+\.[0-9]+", v)
             and any(f["filename"].endswith(".whl") and not f.get("yanked") for f in files)]
    return max(found, key=key) if found else None


def pinned(pyproject: str) -> str:
    pins = PIN.findall(pyproject)
    if len(pins) != 1:
        raise Refused(f"{PYPROJECT} has {len(pins)} exact invisible-core pins, one is followed")
    return pins[0][1]


def follow(pyproject: str, changelog: str, core: str, date: str) -> tuple[str, str, str]:
    """(pyproject, changelog, number) after following `core`. Pure."""
    major, part, _ = key(VERSION.search(pyproject).group(2))
    number = f"{major}.{part + 1}.0"
    if UNRELEASED not in changelog:
        raise Refused(f"{CHANGELOG} has no Unreleased section")
    section = f"{UNRELEASED}\n## [{number}] - {date}\n\nRequires invisible-core {core}.\n"
    return (PIN.sub(rf"\g<1>{core}\g<3>", VERSION.sub(rf"\g<1>{number}\g<3>", pyproject, count=1)),
            changelog.replace(UNRELEASED, section, 1), number)


def compiled_lock(pyproject: str, core: str, playwright_pin: str, line_in: str) -> tuple[str, str]:
    """(gate.in, gate.txt) of this pyproject on the core at its tag, resolved with the date of the line's lock."""
    try:
        with urllib.request.urlopen(CORE_PYPROJECT.format(core), timeout=60) as reply:
            core_pyproject = reply.read().decode("utf-8")
    except (OSError, ValueError) as exc:
        raise Refused(f"the pyproject.toml of the core at v{core} was not read ({exc})") from exc
    date = lock.read_in(line_in)["meta"]["exclude-newer"]
    in_text = lock.make_in(pyproject, core_pyproject, playwright_pin, date)
    try:
        return in_text, lock.compile_lock(in_text)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise Refused(f"the lock was not compiled ({getattr(exc, 'stderr', None) or exc})") from exc


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode:
        raise Refused(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def answer(branch: str, proposed: str = "") -> None:
    text = f"branch={branch}\nproposed={proposed}\n"
    print(text, end="")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(text)


def last_round(branch: str) -> dict | None:
    """The newest tests.yml run of the branch, or None when none was started."""
    done = subprocess.run(["gh", "run", "list", "--workflow", "tests.yml", "--branch", branch, "--limit", "1",
                           "--json", "status,conclusion,url"], capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode:
        raise Refused(f"the round of {branch} was not read: {done.stderr.strip()}")
    runs = json.loads(done.stdout)
    return runs[0] if runs else None


def proposed_again(branch: str, run: dict | None) -> str:
    """The branch to start a round on when it is already proposed: "" while its round answers for it. A round that
    ended red is refused, so the timer is red until someone looks at it."""
    if run is None:
        print(f"{branch} is proposed and no round was started")
        return branch
    if run["status"] == "completed" and run["conclusion"] != "success":
        raise Refused(f"the round of {branch} ended {run['conclusion']}: {run['url']}")
    print(f"{branch} is already proposed: its round answers for it")
    return ""


def index_releases() -> dict:
    try:
        with urllib.request.urlopen("https://pypi.org/pypi/invisible-core/json", timeout=60) as reply:
            return json.load(reply)["releases"]
    except (OSError, ValueError) as exc:
        raise Refused(f"the index was not read ({exc})") from exc


def cmd_propose(args) -> None:
    pyproject, changelog = read(PYPROJECT), read(CHANGELOG)
    pin = pinned(pyproject)
    core = newest(index_releases(), pin.split(".")[0])
    if core is None or key(core) <= key(pin):
        print(f"invisible-core {pin} is pinned and the index has nothing newer of its engine")
        return answer("")
    branch = f"follow/core-{core}-{git('rev-parse', '--short=8', 'HEAD').strip()}"
    if git("ls-remote", "--heads", "origin", branch).strip():
        return answer(proposed_again(branch, last_round(branch)), branch)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    new_pyproject, new_changelog, number = follow(pyproject, changelog, core, today)
    Path(PYPROJECT).write_text(new_pyproject, encoding="utf-8", newline="\n")
    Path(CHANGELOG).write_text(new_changelog, encoding="utf-8", newline="\n")
    in_text, txt = compiled_lock(new_pyproject, core, read(PLAYWRIGHT_PIN), read(LOCK_IN))
    Path(LOCK_IN).write_text(in_text, encoding="utf-8", newline="\n")
    Path(LOCK_TXT).write_text(txt, encoding="utf-8", newline="\n")
    git("checkout", "--quiet", "-b", branch)
    git("commit", "--quiet", "-m", f"release {number}: requires invisible-core {core}", "--", *TOUCHED)
    git("push", "--quiet", "origin", branch)
    answer(branch, branch)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("propose")
    args = ap.parse_args(argv)
    try:
        cmd_propose(args)
    except Refused as why:
        print(f"::error::{why}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
