"""Probe (branch only): which part of Juggler costs a page what it costs with the network observer off, and what of the observer the 1 MiB scripts pay.

    python probe/observer/run.py <arms.json> <out dir> <machine number>

Phase ``content`` (pages of 100 scripts of 1 KiB; every sixth round 200 hits of the cache): ``retail`` (the stock Firefox of the job), ``m-ours`` (no Juggler), ``m2`` and ``m2-shown`` (the Juggler pipe, the observer off, the
pages driven through Marionette), ``m2-a`` .. ``m2-e``, ``m3`` (``m2`` with a part of the content side taken away, ``arms.py``), ``off`` and ``off-shown`` (the same browser driven by the client).
Phase ``big`` (pages of 100 scripts of 1 MiB, the page F406 was seen on): ``retail``, ``ours``, ``off``, ``nobody``, ``nofile``, ``nolistener``, ``cpplist`` (``arms.py``).
Phase ``net`` (pages of 100 scripts of 1 KiB, every fourth round 200 hits of the cache): ``off``, ``ours``, ``ab``, ``abfix``, ``cpplist`` (``arms.py``).
Every load of every arm also counts the entries of its scripts: when they are not 100 (F406) the line ``F406 <arm>`` says, for each name read twice, every field of its entries and how
many requests the server saw for it in that load, and the names the server was not asked exactly once.
Phase ``tap`` (the only one when ``PROBE_PHASE=tap``; pages of 100 scripts of 1 KiB, every fourth round 200 hits of the cache): what the network observation costs when it is written in C++
(``arms_nettap.py``), beside ``ours``, ``off`` and ``retail``; every arm in a window in a container of its own. ``parse`` and ``mute`` are ``ours`` with a part of the client taken away (``one.py``: the
message parsed and thrown away; the core alive and the server of the package deaf to the network), and their client hears of no request. Before the times, not timed, each arm says what a page reads of
``prefers-reduced-motion`` and how many channels of the scripts and of the cached resource carry the C++ tap; the run is red when the times would not hold (``tap_problems``).
Phase ``window`` (the only one when ``PROBE_PHASE=window``): no Juggler; each arm starts a new browser per unit and loads the page twice in three new windows (``WINDOW``; ``one.py``, ``boot``).
Phase ``container`` (the only one when ``PROBE_PHASE=container``): every arm loads the page of 100 scripts twice in a page of its own, and the arms differ in who drives the browser, in
whether the page is a tab or a window, and in its container (``CONTAINERS``; ``one.py``).
All the browsers of a phase are open at once and take the units of work in turn, in the order of a Williams square, so drift and the state of the machine reach every arm alike.
"""
import json
import queue
import subprocess
import sys
import tempfile
import threading
import os
import platform
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))

ANSWER_S = 400
CONTENT_ROUNDS, BIG_ROUNDS = 24, 18
CONTENT = ["retail", "m-ours", "m2", "m2-shown", "m2-a", "m2-b", "m2-c", "m2-d", "m2-e", "m3", "off", "off-shown"]
BIG = ["retail", "ours", "off", "nobody", "nofile", "nolistener", "cpplist"]
# Step 0 of the native tap: 100 scripts and hits of the cache.
NET = ["off", "ours", "ab", "abfix", "cpplist"]
NET_ROUNDS = 24
# The C++ tap (arms_nettap.py): each arm 40 loads and 10 batches of 200 hits.
# F460 again with one size for both: ``retail-max`` is retail in a window of the content area of ours, ``retail`` keeps the window Firefox opens (1280 wide).
# PROBE_TAP=retail,blind,notap,tap: the retail Firefox of the job; the engine with juggler/nettap/ with the whole network observation taken away (arms.py, BLIND); the same
# engine without and with juggler/nettap/, both as published, the client of the product on every arm of ours: the times of the tap against the retail and the JavaScript observers.
TIMES = {"notap", "tap"} <= set(os.environ.get("PROBE_TAP", "").split(","))
# PROBE_TAP=retail,blind,nosession,nobodies,tap,tapdrop: what each piece of the tap costs (arms.py). Pages of 100 scripts of 1 KiB, hits of the cache and pages of 100 scripts of 1 MiB.
# ``tapdrop`` is ``tap`` with the client throwing the network messages away unparsed (one.py). ``tapall`` is ``tap`` with the server telling every request whether or not somebody
# listens, as before it asked (one.py): ``tap`` against ``tapall`` is what that change saves.
STEPS = {"nosession", "nobodies", "tap"} <= set(os.environ.get("PROBE_TAP", "").split(","))
TAP = os.environ["PROBE_TAP"].split(",") if TIMES or STEPS else ["retail", "retail-max", "ours", "off", "parse", "mute"]
SIZED = "retail" if TIMES or STEPS else "retail-max"      # the arm that is given the content area ours reads
SIZE_FROM = "tap" if STEPS else ("notap" if TIMES else "ours")
CLIENT = {"tapdrop": "drop", "offpin": "pin", "tap3drop": "drop", "tap3pin": "pin", "parse": "parse", "mute": "mute", "tapall": "shout"}        # what one.py does to its own side on these arms (env PROBE_CLIENT)
UNHEARD = ("off", "offpin", "tap3drop", "parse", "mute", "blind", "nosession", "tapdrop")               # the arms whose client hears of no request
TAKEN = ("drop", "parse", "mute")                                      # the client sides that take the network events away: how many is checked
TAP_ROUNDS = int(os.environ.get("PROBE_ROUNDS", "40"))
# arm: (who drives, engine copy, tab or window, in a container of its own, no agents born in that container)
CONTAINERS = {
    "r-tab": ("retail162", "ours", "tab", False, False), "r-tab-c": ("retail162", "ours", "tab", True, False),
    "r-win": ("retail162", "ours", "win", False, False), "r-win-c": ("retail162", "ours", "win", True, False),
    "m-tab": ("m-ours", "ours", "tab", False, False), "m-tab-c": ("m-ours", "ours", "tab", True, False),
    "m-win": ("m-ours", "ours", "win", False, False), "m-win-c": ("m-ours", "ours", "win", True, False),
    "j-tab": ("m2", "off", "tab", False, False), "j-tab-c": ("m2", "off", "tab", True, False),
    "j-win": ("m2", "off", "win", False, False), "j-win-c": ("m2", "off", "win", True, False),
    "j-win-c-noagents": ("m2", "off-n", "win", True, True),
    "cl-win": ("ours", "off", None, None, False), "cl-persist": ("persist", "off", None, None, False),
}
CONTAINER_ROUNDS = 30
# Phase window, no Juggler: retail 159 and 162, our browser with the engine off and on, with the profile of the retail driver and with the Firefox prefs of the core, everything (d), and d without one group.
# The engine is the published one; d-repack is d on the copy whose omni.ja arms.py rewrote, as every arm of the other phases.
WINDOW = ["r159", "r159m", "r159ui", "b", "p+motion", "p+uirest", "e", "e-motion", "d", "d-motion"]
WINDOW_ROUNDS = 10
# name of the arm: the engine copy it runs (arms.py) and who drives it (one.py)
ENGINE = {"retail": "ours", "m-ours": "ours", "m2": "off", "m2-shown": "off", "m2-a": "off-a", "m2-b": "off-b", "m2-c": "off-c", "m2-d": "off-d", "m2-e": "off-e", "m3": "off-m3", "off-shown": "off",
          "offpin": "off", "tap3drop": "tap3p", "tap3pin": "tap3p", "retail-max": "ours", "parse": "ours", "mute": "ours", "tapdrop": "tap", "tapall": "tap"}
WHO = {"retail": "retail", "retail-max": "retail", "m-ours": "m-ours", "m2": "m2", "m2-shown": "m2-shown", "m2-a": "m2", "m2-b": "m2", "m2-c": "m2", "m2-d": "m2", "m2-e": "m2", "m3": "m2", "off-shown": "off-shown"}


class Arm:
    def __init__(self, name, arms, site, cwd):
        self.name = name
        env = dict(os.environ, PYTHONPATH=str(ROOT / "tests"))
        env.pop("INVISIBLE_SEAL_FILE", None)
        env.pop("PROBE_CLIENT", None)
        env["PROBE_ARM"] = name
        if name in CLIENT:
            env["PROBE_CLIENT"] = CLIENT[name]
        engine = arms[("ours" if name == "d-repack" else "published") if name in WINDOW else CONTAINERS[name][1] if name in CONTAINERS else ENGINE.get(name, name)]
        env["INVISIBLE_SEAL_FILE"] = engine["seal"]
        who = CONTAINERS[name][0] if name in CONTAINERS else WHO.get(name, "ours")
        mode, who = ("boot", name) if name in WINDOW else ("chrome", who)
        self.process = subprocess.Popen([sys.executable, "-u", str(HERE / "one.py"), mode, who, engine["binary"], site], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env, cwd=str(cwd))
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self._answer()

    def _read(self):
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _answer(self):
        while True:
            try:
                line = self.lines.get(timeout=ANSWER_S)
            except queue.Empty:
                self.process.kill()
                raise RuntimeError("arm %s did not answer in %d s" % (self.name, ANSWER_S)) from None
            if line is None:
                raise RuntimeError("arm %s ended with %r (its error is above)" % (self.name, self.process.wait(ANSWER_S)))
            if line.startswith("ARM "):
                return json.loads(line[4:])
            sys.stderr.write("%s: %s" % (self.name, line))

    def ask(self, **command):
        self.process.stdin.write(json.dumps(command) + "\n")
        self.process.stdin.flush()
        return self._answer()["value"]

    def close(self):
        if self.process.poll() is not None:
            return
        try:
            self.process.stdin.close()
            self.process.wait(ANSWER_S)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait(ANSWER_S)


def drop(dead, started, name, exc):
    """An arm that stops is left out of the rest of the run and named at its end: the others go on."""
    dead[name] = "%s: %s" % (type(exc).__name__, exc)
    print("DEAD %s: %s" % (name, dead[name]), flush=True)
    arm = started.pop(name, None)
    if arm is not None:
        arm.process.kill()


def phase(label, names, rounds, work, arms, site, cwd, dead):
    from test_the_times_of_a_long_page_e2e import _orders

    orders = _orders(names)
    started = {}
    try:
        for name in names:
            try:
                started[name] = Arm(name, arms, site, cwd)
                print("%s: %s up" % (label, name), flush=True)
            except Exception as exc:        # noqa: BLE001
                drop(dead, started, name, exc)
        for round_ in range(rounds):
            for name in orders[round_ % len(orders)]:
                if name not in started:
                    continue
                try:
                    work(started[name], name, round_)
                except Exception as exc:        # noqa: BLE001
                    drop(dead, started, name, exc)
            print("%s round %d" % (label, round_ + 1), flush=True)
    finally:
        for arm in started.values():
            arm.close()


def low_mean(values):
    ordered = sorted(values)
    return statistics.fmean(ordered[:max(1, len(ordered) * 90 // 100)])


def table(label, names, record, hit_key="hits"):
    print("| %s arm | cache hit ms (low mean) | 100 scripts load ms | 1 MiB script body ms |" % label)
    for name in names:
        hits = [value for batch in record[hit_key].get(name, []) for value in batch]
        rows = record[label].get(name, [])
        print("| %s | %s | %s | %s |" % (name, "%.3f" % low_mean(hits) if hits else "-", "%.1f" % statistics.median(r["load"] for r in rows) if rows else "-",
                                         "%.1f" % statistics.median(r["y"] for r in rows) if rows and "y" in rows[0] else "-"), flush=True)


def container_table(record):
    """Per arm: the median of the first and of the second load, the containers of the pages, and in how many units the first load had a process not seen before by the arm."""
    print("| container arm | first load ms | second load ms | containers | new process on the first load | units |", flush=True)
    for name in CONTAINERS:
        units = record["container"].get(name, [])
        if not units:
            continue
        seen, new = set(), 0
        for first, second in units:
            new += first.get("pid") not in seen
            seen.update((first.get("pid"), second.get("pid")))
        print("| %s | %.1f | %.1f | %s | %d | %d |" % (name, statistics.median(u[0]["load"] for u in units), statistics.median(u[1]["load"] for u in units),
                                                  sorted({row.get("uc") for u in units for row in u}, key=str), new, len(units)), flush=True)
        print("  %s process type: %s; same document twice: %d" % (name, units[0][0].get("type"), sum(u[0]["origin"] == u[1]["origin"] for u in units)), flush=True)
        if "client_sees" in units[0][1]:
            print("  %s client sees the tab with its address: %d of %d" % (name, sum(any("page-small" in url for url in u[1]["client_sees"]) for u in units), len(units)), flush=True)


def window_table(record):
    """Per arm, medians of the load event: the first load of the first window of a browser just started, the first load of its later windows, the second load in every window."""
    print("| window arm | first window, first load ms | later windows, first load ms | second load ms | loads in a new process | launches |", flush=True)
    for name in WINDOW:
        units = record["window"].get(name, [])
        if not units:
            continue
        cold = [u["windows"][0]["loads"][0]["load"] for u in units]
        warm = [w["loads"][0]["load"] for u in units for w in u["windows"][1:]]
        second = [w["loads"][1]["load"] for u in units for w in u["windows"]]
        new = sum(len({w["loads"][0]["pid"] for w in u["windows"]}) for u in units)
        print("| %s | %.1f | %.1f | %.1f | %d of %d | %d |" % (name, statistics.median(cold), statistics.median(warm), statistics.median(second), new, 3 * len(units), len(units)), flush=True)
        print("  %s processes before the first window: %s" % (name, units[0]["windows"][0]["procs"]), flush=True)


def tap_problems(record):
    """Why the times of phase ``tap`` would not hold: two values of prefers-reduced-motion, a page in the default container, an arm that did not observe every request."""
    out, checks = [], record["checks"]
    motion = {name: value["look"]["motion"] for name, value in checks.items()}
    if (not (TIMES or STEPS) and "retail" not in motion) or set(motion) != set(TAP) or len(set(motion.values())) != 1:
        out.append("prefers-reduced-motion: reduce is not one value on every arm: %s" % motion)
    sizes = TAP if TIMES or STEPS else ("ours", "off", SIZED)
    inner = {name: checks[name]["look"]["inner"] for name in sizes if name in checks}
    if len(inner) != len(sizes) or len({tuple(size) for size in inner.values()}) != 1:
        out.append("the content area is not one size on ours, off and %s: %s" % (SIZED, inner))
    for name, value in checks.items():
        uc = {value["look"]["uc"]} | {row["uc"] for row in record["tap"].get(name, [])}
        if 0 in uc or None in uc:
            out.append("%s: a page in the default container %s" % (name, uc))
        if TIMES and value["count"]["tap_service"] != (name in ("tap", "blind")):
            out.append("%s: the engine has the service of the tap: %s" % (name, value["count"]["tap_service"]))
        if STEPS:       # the body files on disk say what the arm keeps: the 100 scripts on the whole tap, the documents alone on the others
            files = value["count"]["files"]
            if value["count"]["tap_service"] != (name != "retail") or (files >= 100) != (name in ("tap", "tapdrop", "tapall")) or (name not in ("tap", "tapdrop", "tapall") and files >= 20):
                out.append("%s: the service of the tap %s, %d body files" % (name, value["count"]["tap_service"], files))
        for kind, least in (("script", 100), ("cached", 201)):
            total, tapped = value["count"]["channels"][kind]["total"], value["count"]["channels"][kind]["tapped"]
            wanted = total if name.startswith("tap") else 0
            if total < least or (not (TIMES or STEPS) and tapped != wanted):
                out.append("%s: %s channels %d (at least %d), with the tap %d (expected %d)" % (name, kind, total, least, tapped, wanted))
    for name, value in checks.items():
        if name.startswith("retail"):
            continue
        heard = value["count"]["client"]
        if heard is None or (heard["script"] or heard["cached"] if name in UNHEARD else heard["script"] < 100):
            out.append("%s: the client was told of %s" % (name, heard))
        rows = record["tap"].get(name, [])
        if CLIENT.get(name) in TAKEN:
            least = min((row["dropped"] for row in rows), default=0)
            if value["count"]["dropped"] < 900 or least < 200:
                out.append("%s: network messages taken away: %d in the check, at least %d in a load" % (name, value["count"]["dropped"], least))
        if CLIENT.get(name) == "pin":
            seen = [value["count"]["pin"]] + [row["pin"] for row in rows]
            wrong = [item for item in seen if item != []]
            if wrong:
                out.append("%s: the processors were not as set in %d of %d readings, first %s" % (name, len(wrong), len(seen), wrong[0]))
    return out


def times_table(record):
    def read(name):
        hits = [value for batch in record["taphits"].get(name, []) for value in batch]
        loads = [row["load"] for row in record["tap"].get(name, [])]
        firsts = [row["load"] for row in record["first"].get(name, [])]
        return {"scripts": (statistics.median(loads) if loads else None, len(loads)),
                "hit": (low_mean(hits) if hits else None, len(hits)),
                "first": (statistics.median(firsts) if firsts else None, len(firsts))}

    values = {name: read(name) for name in TAP}
    for key, label in (("scripts", "100 scripts load ms (median)"), ("hit", "cache hit ms (low mean)"), ("first", "first load of a new window ms (median)")):
        row = {name: values[name][key] for name in TAP}
        if any(value is None for value, _ in row.values()):
            print("FAIL no times of %s: %s" % (key, row), flush=True)
            continue

        def gap(name, base):
            return "%s %+.1f%%" % (name, 100.0 * (row[name][0] - row[base][0]) / row[base][0])

        against = "retail" if "retail" in row else "notap"
        print("TIMES %s machine %s | %s | %s | against %s: %s | tap against notap: %s | samples %s" % (
            record["system"], record["machine"], label, " ".join("%s=%.3f" % (name, row[name][0]) for name in TAP), against,
            " ".join(gap(name, against) for name in TAP if name != against), gap("tap", "notap"), "/".join(str(row[name][1]) for name in TAP)), flush=True)


def steps_table(record):
    """Per page, the value of each arm and the milliseconds of each step: the callbacks (nosession - blind), the listener and the messages (nobodies - nosession), the bodies
    (tap - nobodies)."""
    def read(name):
        hits = [value for batch in record["taphits"].get(name, []) for value in batch]
        small = [row["load"] for row in record["tap"].get(name, [])]
        big = record["big"].get(name, [])
        return {"scripts": (statistics.median(small) if small else None, len(small)),
                "hit": (low_mean(hits) if hits else None, len(hits)),
                "big": (statistics.median(row["load"] for row in big) if big else None, len(big)),
                "bigbody": (statistics.median(row["y"] for row in big) if big else None, len(big))}

    values = {name: read(name) for name in TAP}
    for key, label in (("scripts", "100 scripts of 1 KiB load ms"), ("hit", "cache hit ms"), ("big", "100 scripts of 1 MiB load ms"), ("bigbody", "1 MiB script ms")):
        row = {name: values[name][key][0] for name in TAP}
        if any(value is None for value in row.values()):
            print("FAIL no times of %s: %s" % (key, row), flush=True)
            continue
        step = lambda high, low: "%+.3f" % (row[high] - row[low])
        print("STEPS %s machine %s | %s | %s | callbacks %s | listener and messages %s | bodies %s | tap-blind %s | tap-retail %s | client side of the messages %s | samples %s" % (
            record["system"], record["machine"], label, " ".join("%s=%.3f" % (name, row[name]) for name in TAP), step("nosession", "blind"), step("nobodies", "nosession"),
            step("tap", "nobodies"), step("tap", "blind"), step("tap", "retail"), step("tap", "tapdrop") if "tapdrop" in row else "-",
            "/".join(str(values[name][key][1]) for name in TAP)), flush=True)


def tap_table(record):
    def read(name):
        hits = [value for batch in record["taphits"].get(name, []) for value in batch]
        loads = [row["load"] for row in record["tap"].get(name, [])]
        return (statistics.median(loads) if loads else None, low_mean(hits) if hits else None, len(loads), len(hits))

    def gap(value, base):
        return "%+.1f" % (100.0 * (value - base) / base) if value is not None and base else "-"

    values = {name: read(name) for name in TAP}
    print("| tap arm | 100 scripts load ms (median) | vs retail % | vs off % | cache hit ms (low mean) | vs retail % | vs off % | loads | hits |", flush=True)
    for name, (load, hit, loads, hits) in values.items():
        print("| %s | %s | %s | %s | %s | %s | %s | %d | %d |" % (name, "-" if load is None else "%.1f" % load, gap(load, values["retail"][0]), gap(load, values["off"][0]),
                                                                  "-" if hit is None else "%.3f" % hit, gap(hit, values["retail"][1]), gap(hit, values["off"][1]), loads, hits), flush=True)


def main(arms_file, out, machine):
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as bodies

    arms = json.loads(Path(arms_file).read_text(encoding="utf-8"))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    record = {"system": "windows" if sys.platform == "win32" else "linux", "machine": int(machine), "hits": {}, "content": {}, "big": {}, "net": {}, "nethits": {}, "tap": {}, "taphits": {}, "first": {}, "checks": {}, "container": {}, "window": {}, "dead": {},
              "cpu": [platform.processor(), os.cpu_count()]}
    if sys.platform == "linux":
        record["cpu"][0] = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    dead = record["dead"]

    loads = record["loads"] = {}       # arm -> [loads of a page of 100 scripts, loads that read another number]

    def counted(arm, name, cmd, **extra):
        before = server.asked()
        row = arm.ask(cmd=cmd, **extra)
        seen = loads.setdefault(name, [0, 0])
        seen[0] += 1
        if row["count"] != bodies.BODIES:
            seen[1] += 1
            asked = server.asked() - before         # the arms load one at a time: these are the requests of this load
            for entry in row["doubled"]:
                entry["server_requests"] = asked[entry["name"]]
            paths = ["/script-%s/%d.js" % ("small" if cmd == "scripts" else "big", index) for index in range(bodies.BODIES)]
            row["server_not_once"] = {path: asked[path] for path in paths if asked[path] != 1}
            print("F406 %s: %d entries %s" % (name, row["count"], json.dumps({"doubled": row["doubled"], "server_not_once": row["server_not_once"]})), flush=True)
        return row

    def content(arm, name, round_):
        if round_ % 6 == 0:
            record["hits"].setdefault(name, []).append(arm.ask(cmd="hits"))
        record["content"].setdefault(name, []).append(counted(arm, name, "scripts"))

    def big(arm, name, round_):
        record["big"].setdefault(name, []).append(counted(arm, name, "big"))

    def net(arm, name, round_):
        if round_ % 4 == 0:
            record["nethits"].setdefault(name, []).append(arm.ask(cmd="hits"))
        record["net"].setdefault(name, []).append(counted(arm, name, "scripts"))

    def sized(name):
        return {"size": record["checks"][SIZE_FROM]["look"]["inner"]} if name == SIZED else {}

    def check(arm, name, round_):
        record["checks"][name] = {"look": arm.ask(cmd="look", own_window=True, **sized(name)), "count": arm.ask(cmd="count", own_window=True, **sized(name))}
        print("CHECK %s %s" % (name, json.dumps(record["checks"][name])), flush=True)

    def tap(arm, name, round_):
        if round_ % 4 == 0:
            record["taphits"].setdefault(name, []).append(arm.ask(cmd="hits", own_window=True, **sized(name)))
        record["tap"].setdefault(name, []).append(counted(arm, name, "scripts", own_window=True, **sized(name)))
        if STEPS and round_ % 2 == 0:
            record["big"].setdefault(name, []).append(counted(arm, name, "big", own_window=True, **sized(name)))
        if TIMES:      # the first load of the page in a window just opened, then closed
            row = arm.ask(cmd="first", **sized(name))
            record["first"].setdefault(name, []).append(row)
            seen = loads.setdefault(name, [0, 0])
            seen[0] += 1
            seen[1] += row["count"] != bodies.BODIES

    def container(arm, name, round_):
        _, _, shape, ctx, noagents = CONTAINERS[name]
        rows = arm.ask(cmd="two", shape=shape, ctx=ctx, noagents=noagents)
        seen = loads.setdefault(name, [0, 0])
        for row in rows:
            seen[0] += 1
            if row["count"] != bodies.BODIES:
                seen[1] += 1
                print("F406 %s: %d entries %s" % (name, row["count"], json.dumps(row["doubled"])), flush=True)
        record["container"].setdefault(name, []).append(rows)

    def window(arm, name, round_):
        value = arm.ask(cmd="boot", dump=round_ == 0)
        seen = loads.setdefault(name, [0, 0])
        for row in value["windows"]:
            for load in row["loads"]:
                seen[0] += 1
                seen[1] += load["count"] != bodies.BODIES
        record["window"].setdefault(name, []).append(value)

    only_window = os.environ.get("PROBE_PHASE") == "window"
    only_container = os.environ.get("PROBE_PHASE") == "container"
    only_tap = os.environ.get("PROBE_PHASE") == "tap"
    with bodies._Site() as server, tempfile.TemporaryDirectory(prefix="invpw-probe-", ignore_cleanup_errors=True) as cwd:
        try:
            if only_tap:
                first = "tap" if STEPS else ("notap" if TIMES else "ours")
                phase("check", [first], 1, check, arms, server.url(""), cwd, dead)     # first: its content area is the one of retail-max
                phase("check", [name for name in TAP if name != first], 1, check, arms, server.url(""), cwd, dead)
                phase("tap", TAP, TAP_ROUNDS, tap, arms, server.url(""), cwd, dead)
            elif only_window:
                phase("window", WINDOW, WINDOW_ROUNDS, window, arms, server.url(""), cwd, dead)
            elif only_container:
                phase("container", list(CONTAINERS), CONTAINER_ROUNDS, container, arms, server.url(""), cwd, dead)
            else:
                phase("net", NET, NET_ROUNDS, net, arms, server.url(""), cwd, dead)
                phase("content", CONTENT, CONTENT_ROUNDS, content, arms, server.url(""), cwd, dead)
                phase("big", BIG, BIG_ROUNDS, big, arms, server.url(""), cwd, dead)
        finally:
            (out / ("f463-%s-%s.json" % (record["system"], machine))).write_text(json.dumps(record), encoding="utf-8")

    if only_tap:
        print("machine %s: %s, %d logical processors" % (machine, record["cpu"][0], record["cpu"][1]), flush=True)
        for name, (made, cases) in record["loads"].items():
            print("F406 loads of %s: %d, cases %d" % (name, made, cases), flush=True)
        (steps_table if STEPS else times_table if TIMES else tap_table)(record)
        problems = tap_problems(record)
        for problem in problems:
            print("FAIL %s" % problem, flush=True)
        if dead or problems:
            raise SystemExit("FAIL phase tap: arms that stopped %s, %d problems" % (sorted(dead), len(problems)))
        return

    if only_window:
        for name, (made, cases) in record["loads"].items():
            print("F406 loads of %s: %d, cases %d" % (name, made, cases), flush=True)
        window_table(record)
        if dead:
            raise SystemExit("FAIL arms that stopped: %s" % sorted(dead))
        return

    if only_container:
        for name, (made, cases) in record["loads"].items():
            print("F406 loads of %s: %d, cases %d" % (name, made, cases), flush=True)
        container_table(record)
        if dead:
            raise SystemExit("FAIL arms that stopped: %s" % sorted(dead))
        return

    for name in CONTENT:        # the content arms are the tabs of the default container: anywhere else they would measure the unpatched code
        seen = sorted({row["uc"] for row in record["content"].get(name, [])})
        print("container of the pages of %s: %s" % (name, seen), flush=True)
        if name.startswith("m2") or name == "m3":
            if seen != [0]:
                dead.setdefault(name, "pages in containers %s, not 0" % seen)
    (out / ("f463-%s-%s.json" % (record["system"], machine))).write_text(json.dumps(record), encoding="utf-8")
    for name, (made, cases) in record["loads"].items():
        print("F406 loads of %s: %d, cases %d" % (name, made, cases), flush=True)
    table("net", NET, record, "nethits")
    table("content", CONTENT, record)
    table("big", BIG, record)
    if dead:
        raise SystemExit("FAIL arms that stopped: %s" % sorted(dead))


if __name__ == "__main__":
    main(*sys.argv[1:])
