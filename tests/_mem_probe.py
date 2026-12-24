"""Probe (not for merge): memory of a browser over 50 contexts, a point every 5, stock and ours in turns, with the Theil-Sen slope; on Linux
the about:memory reports at the first and at the last point (SIGRTMIN, and SIGRTMIN+1 = minimize first), diffed by process and path."""
import gzip
import json
import math
import os
import re
import shutil
import signal
import tempfile
import time
from collections import Counter

import psutil

import _load

VARIANT = os.environ.get("MEM_VARIANT", "full")

STEP, POINTS = 5, 11
KEYS = ("all_memory", "browser_memory", "parent_memory")
OUT = os.path.join(os.environ["RUNNER_TEMP"], "invpw-evidence", "mem")


def slope(points):
    """Theil-Sen over (contexts, bytes), with Sen's 95% interval: (low, median, high) in bytes per context."""
    slopes = sorted((y2 - y1) / (x2 - x1) for i, (x1, y1) in enumerate(points) for x2, y2 in points[i + 1:])
    n, pairs = len(points), len(slopes)
    spread = 1.96 * math.sqrt(n * (n - 1) * (2 * n + 5) / 18)
    low = slopes[max(0, int(math.floor((pairs - spread) / 2)))]
    high = slopes[min(pairs - 1, int(math.ceil((pairs + spread) / 2)))]
    median = (slopes[(pairs - 1) // 2] + slopes[pairs // 2]) / 2
    return low, median, high


def processes():
    """USS of every process below this one, and of this one, by kind."""
    out = Counter()
    me = psutil.Process()
    for process in [me] + me.children(recursive=True):
        try:
            name, argv = process.name().lower(), process.cmdline()
            kind = "client" if process.pid == me.pid else name
            if "firefox" in name:
                kind = "firefox " + ("parent" if "-profile" in argv else argv[-1] if argv else "?")
            out[kind] += process.memory_full_info().uss
        except psutil.Error:
            pass
    return out


def cycle(browser, base, proxy):
    """One context of the variant: what it does between new_context and close is the only difference."""
    if VARIANT in ("full", "full77"):
        _load.context_cycle(browser, base)
        return
    context = browser.new_context(proxy=proxy) if proxy else browser.new_context()
    try:
        if VARIANT != "nopage":
            page = context.new_page()
            if VARIANT == "route":
                page.route("**/again*", lambda route: route.continue_())
                page.goto(base + "/again")
            elif VARIANT != "blank":
                page.goto(base + "/")
                page.wait_for_selector("body[data-data]")
    finally:
        context.close()


def report(tag, minimize):
    """about:memory of every process of the running browser, written by Firefox itself into the temporary folder."""
    parent = None
    for process in psutil.Process().children(recursive=True):
        try:
            if "firefox" in process.name().lower() and "-profile" in process.cmdline():
                parent = process
        except psutil.Error:
            pass
    top = parent.environ().get("TMPDIR") or tempfile.gettempdir()
    print("%s: reports looked for in the browser's own temporary folder: %s" % (tag, top != tempfile.gettempdir()), flush=True)
    found = lambda: {n for n in os.listdir(top) if n.startswith(("memory-report", "unified-memory-report", "incomplete-memory-report"))}
    before = found()
    parent.send_signal(signal.SIGRTMIN + (1 if minimize else 0))
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        new = found() - before
        if new and not any(n.startswith("incomplete") for n in new):
            break
        time.sleep(0.5)
    time.sleep(2)
    reports = []
    for n in sorted(found() - before):
        shutil.copy(os.path.join(top, n), os.path.join(OUT, "%s-%s" % (tag, n)))
        with gzip.open(os.path.join(top, n), "rt", encoding="utf-8") as source:
            reports.extend(json.load(source)["reports"])
        os.remove(os.path.join(top, n))
    return reports


def totals(reports):
    """Bytes (and counts) by kind of process and path, digits folded."""
    out = Counter()
    for one in reports:
        process = re.sub(r"\s*\(pid[ =]?\d+\)|\d+", "", one["process"]).strip()
        parts = re.sub(r"0x[0-9a-fA-F]+|\d+", "N", one["path"]).split("/")
        if parts[0] == "explicit" and one["units"] == 0:
            out[(process, "explicit")] += one["amount"]
            out[(process, "/".join(parts[:4])[:150])] += one["amount"]
        elif re.search(r"ghost|detached|^resident-unique$|^heap-allocated$|^js-main-runtime-gc-heap-committed$|resident-peak", one["path"]):
            out[(process, "%s (units %d)" % ("/".join(parts)[:150], one["units"]))] += one["amount"]
    return out


def diff(title, first, last):
    a, b = totals(first), totals(last)
    print("--- %s: %d reports -> %d" % (title, len(first), len(last)), flush=True)
    for key in sorted(set(a) | set(b), key=lambda k: -abs(b[k] - a[k]))[:35]:
        print("  %+14d  (%d -> %d)  %s | %s" % (b[key] - a[key], a[key], b[key], key[0], key[1]))
    print("  -- Main Process, what grew most:")
    for key in sorted((k for k in set(a) | set(b) if k[0].startswith("Main Process")), key=lambda k: a[k] - b[k])[:25]:
        if b[key] > a[key]:
            print("  main %+14d  (%d -> %d)  %s" % (b[key] - a[key], a[key], b[key], key[1]))
    for word in ("ghost", "detached"):
        for key in sorted(b):
            if word in key[1] and b[key]:
                print("  %s: %s | %s = %d (first %d)" % (word, key[0], key[1], b[key], a[key]))


def main(proxy=None, stun=None):
    os.makedirs(OUT, exist_ok=True)
    binary = os.environ.get("INVPW_BINARY_PATH")
    print("=== variant %s" % VARIANT, flush=True)
    slopes = {}
    with _load.Site() as base:

        def session(tag):
            def use(launch):
                extra = {"udp_stun_servers": stun} if stun and tag.startswith("ours") else {}
                with launch(**extra) as browser:
                    for _ in range(5):
                        cycle(browser, base, proxy)
                    points, held = [], []
                    linux = os.name != "nt"

                    def floor(name):
                        """What the parent holds once Firefox itself has let go of all it can (about:memory, minimize)."""
                        reports = report("%s-%s" % (tag, name), True)
                        _load.sample()
                        return reports, processes()["firefox parent"]

                    first = floor("floor0") if linux else None
                    for number in range(POINTS):
                        if number:
                            for _ in range(STEP):
                                cycle(browser, base, proxy)
                        sample = _load.sample()
                        points.append(sample)
                        held.append(processes())
                        sample["parent_memory"] = held[-1]["firefox parent"]
                        print("%s point %2d contexts %2d all %d browser %d" % (tag, number, number * STEP, sample["all_memory"], sample["browser_memory"]), flush=True)
                    if linux:
                        last = floor("floor1")
                        print("FLOOR %s %s parent %d -> %d, %d bytes per context" % (VARIANT, tag, first[1], last[1], (last[1] - first[1]) // (STEP * (POINTS - 1))), flush=True)
                    for kind in sorted(set().union(*held)):
                        print("  %s by process %-40s %s" % (tag, kind, " ".join(str(h[kind] // 1000000) for h in held)))
                    if linux:
                        diff("%s floor -> floor" % tag, first[0], last[0])
                    for key in KEYS:
                        slopes.setdefault((tag, key), slope([(number * STEP, point[key]) for number, point in enumerate(points)]))
                return None

            return use

        for index, side in enumerate(_load.SIDES):
            _load.on_side(side, None if VARIANT == "full77" else binary, session("%s%d" % (side, index // 2 + 1)))
    for (tag, key), (low, median, high) in sorted(slopes.items()):
        print("SLOPE %-7s %-15s low %12d median %12d high %12d bytes per context" % (tag, key, low, median, high))


if __name__ == "__main__":
    main()
