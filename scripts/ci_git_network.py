#!/usr/bin/env python3
"""One git command that asks the network for something, tried again when it fails.

    python scripts/ci_git_network.py git fetch --no-tags --depth=1 origin main:refs/remotes/origin/main

A step of a workflow that sends git to the network does it through this script (tests/test_a_step_asks_the_network_more_than_once.py reads the workflows).

Why: a runner loses its network for some seconds now and then. On 2026-12-22 one job of the round of main got "Could not resolve host: github.com" for
its `git fetch` of main, 15 s after a download that had worked (job 157779384623). The command had one try, so the round was red, and a red round of main is
a release that waits for another commit. `actions/checkout` and pip try again by themselves; a git command written in a step does not.

What is tried again is the transport of a commit, never a test: nothing about the product is read here. So every failure is tried again, whatever git says
about it, and a command that fails every time ends the step with the exit code of git. `WAITS_S` is how long it waits before each new try, 110 s in all.

A command that hangs is a failure too. Git gives up a transfer that stands still for 30 s (GIT_HTTP_LOW_SPEED_*, which leaves no lock file behind), and a
command with no answer after `TRY_LIMIT_S` is ended (a `git ls-remote` got none for 120 s in job 155465175470 of the core).
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

WAITS_S = (5, 15, 30, 60)
TRY_LIMIT_S = 120
STANDS_STILL = {"GIT_HTTP_LOW_SPEED_LIMIT": "1000", "GIT_HTTP_LOW_SPEED_TIME": "30"}


def run(cmd, *, once=subprocess.run, sleep=time.sleep, say=lambda text: print(text, file=sys.stderr, flush=True), **kwargs):
    """`subprocess.run(cmd, check=True)` with as many tries as `WAITS_S` has waits, and one more. The error of the last try is the one that is raised."""
    kwargs.setdefault("env", {**STANDS_STILL, **os.environ})
    for n, wait in enumerate((*WAITS_S, None), start=1):
        try:
            return once(cmd, check=True, timeout=TRY_LIMIT_S, **kwargs)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            code = getattr(exc, "returncode", None)
            what = "gave no answer in %d s" % TRY_LIMIT_S if code is None else "exited %d" % code
            say("%s %s, try %d of %d%s" % (" ".join(cmd[:2]), what, n, len(WAITS_S) + 1, "" if wait is None else ": again in %d s" % wait))
            if wait is None:
                raise
            sleep(wait)


def main(argv=None, **kwargs) -> int:
    cmd = sys.argv[1:] if argv is None else argv
    if len(cmd) < 2 or cmd[0] != "git":
        print("usage: ci_git_network.py git <command> [arguments]", file=sys.stderr)
        return 2
    try:
        run(cmd, **kwargs)
    except subprocess.CalledProcessError as exc:
        return exc.returncode
    except subprocess.TimeoutExpired:
        return 124
    return 0


if __name__ == "__main__":
    sys.exit(main())
