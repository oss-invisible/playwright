"""Probe, not for any line: memory over 120 actions, each sample read after a forced collection, ours and stock; on Linux, what about:memory says
grows per action in the second half, by process type."""
from __future__ import annotations

import collections
import gzip
import json
import os
import re
import signal
import tempfile
import time

import psutil
import pytest

import _load
import test_length_of_a_session_e2e as length

pytestmark = pytest.mark.e2e
ACTIONS = 120


def _about_memory():
    """{(process type, category): bytes} of every Firefox process (Linux: the parent writes the report on SIGRTMIN)."""
    parent = None
    for process in psutil.Process().children(recursive=True):
        try:
            if "firefox" in process.name().lower() and "-profile" in process.cmdline():
                parent = process
        except psutil.Error:
            pass
    top = parent.environ().get("TMPDIR") or tempfile.gettempdir()
    found = lambda: {n for n in os.listdir(top) if n.startswith(("memory-report", "unified-memory-report", "incomplete-memory-report"))}
    before = found()
    parent.send_signal(signal.SIGRTMIN)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        new = found() - before
        if new and not any(n.startswith("incomplete") for n in new):
            break
        time.sleep(0.5)
    time.sleep(1)
    out = collections.Counter()
    for n in found() - before:
        with gzip.open(os.path.join(top, n), "rt", encoding="utf-8") as source:
            for one in json.load(source)["reports"]:
                if one.get("units") != 0:
                    continue
                kind = re.sub(r"\s*\(.*", "", one["process"]).strip()
                parts = one["path"].split("/")
                if parts[0] == "explicit":
                    category = "/".join(re.sub(r"0x[0-9a-f]+|\d+", "", p)[:160] for p in parts)
                elif one["path"] in ("resident-unique", "heap-allocated"):
                    category = one["path"]
                else:
                    continue
                out[(kind, category)] += one["amount"]
        os.remove(os.path.join(top, n))
    return out


def _slope(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    return sum((x - mx) * (y - my) for x, y in points) / sum((x - mx) ** 2 for x in xs)


@pytest.mark.parametrize("side", ["ours"])
@pytest.mark.parametrize("what", ["contexts", "pages"])
def test_probe_memory(firefox_binary, monkeypatch, what, side):
    samples, reports = [], {}
    tag = "PROBE %s %s" % (what, side)

    def floor(page):
        for _ in range(2):
            page.request_gc()
        result = _load.sample()
        action = len(samples) * length.STEP
        samples.append((action, result["all_memory"], {k: v["memory"] for k, v in result["by_process"].items()}))
        print("%s action %d all %d by process %s" % (tag, action, result["all_memory"], {k: v["memory"] for k, v in result["by_process"].items()}), flush=True)
        if os.name != "nt" and action in (ACTIONS // 2, ACTIONS):
            try:
                reports[action] = _about_memory()
            except Exception as error:
                print("%s about:memory failed %r" % (tag, error))
        return result

    monkeypatch.setattr(_load, "floor", floor)
    monkeypatch.setattr(length, "ACTIONS", ACTIONS)
    import functools
    import invisible_playwright
    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", functools.partial(
        invisible_playwright.InvisiblePlaywright, extra_prefs={"browser.urlbar.trustPanel.breachAlerts.featureGate": False,
                                                              "browser.urlbar.trustPanel.breachAlerts": False}))
    with _load.Site() as base:
        session = {"contexts": length._many_contexts, "pages": length._many_pages}[what]
        _load.on_side(side, firefox_binary, session(base))
    for start, end in ((0, 60), (60, 120), (90, 120)):
        inside = [s for s in samples if start <= s[0] <= end]
        kinds = sorted(set().union(*(s[2] for s in inside)))
        print("%s slope %d-%d: all %.0f B/action; %s" % (tag, start, end, _slope([(s[0], s[1]) for s in inside]),
              {k: round(_slope([(s[0], s[2].get(k, 0)) for s in inside])) for k in kinds}), flush=True)
    if len(reports) == 2:
        a, b = reports[ACTIONS // 2], reports[ACTIONS]
        rows = sorted(set(a) | set(b), key=lambda k: -(b[k] - a[k]))
        for key in rows[:60]:
            print("%s grows %+.0f B/action %s %s (at %d: %d)" % (tag, (b[key] - a[key]) / (ACTIONS / 2), key[0], key[1], ACTIONS, b[key]), flush=True)
