"""F537: how often the first script of a new tab reads history.length 2, on two engines of ours and on retail, in one run.

The road is the one of the test that was red (tests/test_what_was_withdrawn_reads_as_a_real_firefox_e2e.py): its pages, its server, its way of
opening a tab on each side. Each engine of ours runs in a process of its own (one sync client per process, one seal per process); retail stays here.
One tab at a time, the order of the three arms turning, so that no arm always follows the same one.

Only rows that start with TRIAL leave the machine: numbers and names of arms.

usage: f537.py run <tests of the package> <rounds> <old exe> <old seal> <new exe> <new seal>
"""
from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
import time

ARMS = ("old", "new", "retail")


def _the_test(tests: str):
    sys.path.insert(0, tests)
    import test_what_was_withdrawn_reads_as_a_real_firefox_e2e as module
    return module


def child(tests: str, exe: str) -> None:
    w = _the_test(tests)
    from _window_origin import launch_case

    with launch_case(exe, w.CASE) as browser:
        print("R ready", flush=True)
        for line in sys.stdin:
            if line.strip() != "tab":
                break
            with w._serving(w.FIRST) as server, w._client_page(browser) as page:
                page.goto(server.url("/first"))
                print("R %s" % json.dumps(server.wait(1)[0]), flush=True)


class Ours:
    def __init__(self, tests: str, exe: str, seal: str):
        self.process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "child", tests, exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, env=dict(os.environ, INVISIBLE_SEAL_FILE=seal))
        self.said()                                     # ready

    def said(self):
        while True:
            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError("the process of one of our browsers ended, exit %s" % self.process.wait())
            if line.startswith("R "):
                word = line[2:].strip()
                return word if word == "ready" else json.loads(word)

    def tab(self):
        self.process.stdin.write("tab\n")
        self.process.stdin.flush()
        return self.said()

    def close(self) -> None:
        with_end = self.process
        if with_end.poll() is None:
            with_end.stdin.write("end\n")
            with_end.stdin.close()
            with_end.wait(120)


def run(tests: str, rounds: int, old: tuple, new: tuple) -> None:
    w = _the_test(tests)
    ours: dict = {}
    counts = {arm: {} for arm in ARMS}
    began = time.monotonic()
    try:
        ours["old"] = Ours(tests, *old)
        ours["new"] = Ours(tests, *new)
        with w._retail_interface() as session:
            orders = list(itertools.permutations(ARMS))
            for turn in range(rounds):
                row = {}
                for arm in orders[turn % len(orders)]:
                    if arm == "retail":
                        with w._serving(w.FIRST) as server:
                            w._typed(session, server.url("/first"))
                            value = server.wait(1)[0]
                    else:
                        value = ours[arm].tab()
                    row[arm] = value
                    counts[arm][value] = counts[arm].get(value, 0) + 1
                print("TRIAL " + json.dumps({"turn": turn, **row}), flush=True)
    finally:
        print("TRIAL " + json.dumps({"total": {arm: {str(k): v for k, v in counts[arm].items()} for arm in ARMS}, "seconds": round(time.monotonic() - began)}), flush=True)
        for browser in ours.values():
            browser.close()


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(sys.argv[2], sys.argv[3])
    else:
        run(os.path.abspath(sys.argv[2]), int(sys.argv[3]), (sys.argv[4], sys.argv[5]), (sys.argv[6], sys.argv[7]))
