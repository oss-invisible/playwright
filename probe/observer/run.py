"""Probe (branch only): what Juggler's network observer costs a page, arm by arm, on one machine.

    python probe/observer/run.py <arms.json> <out dir> <machine number>

Arms: retail Firefox 159, ``untouched`` (the published engine as it is) and the repacked copies of ``arms.py``. All the browsers of a phase are open at once and take the units of work
in turn, in the order of a Williams square, so drift and the state of the machine reach every arm alike.
Phase ``cache``: 18 rounds; every third round 200 hits of the cache, every round one page of 100 scripts of 1 KiB. Phase ``long``: 14 rounds; the long page, first load and second ``goto``.
Phase ``profile`` (machine 1): the Gecko profile of the parent process of ``ours`` while it does the same work.
"""
import json
import queue
import subprocess
import sys
import tempfile
import threading
import os
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))

ANSWER_S = 400
CACHE_ROUNDS, LONG_ROUNDS = 18, 14


class Arm:
    def __init__(self, name, mode, arms, sites, cwd):
        self.name = name
        env = dict(os.environ, PYTHONPATH=str(ROOT / "tests"))
        env.pop("INVISIBLE_SEAL_FILE", None)
        firefox = "-"
        if name in arms:
            firefox = arms[name]["binary"]
            env["INVISIBLE_SEAL_FILE"] = arms[name]["seal"]
        who = "retail" if name == "retail" else "ours"
        self.process = subprocess.Popen([sys.executable, "-u", str(HERE / "one.py"), mode, who, firefox, sites[0], sites[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                        encoding="utf-8", errors="replace", env=env, cwd=str(cwd))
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


def drop(dead, mode, started, name, exc):
    """An arm that stops is left out of the rest of the run and named at its end: the others go on."""
    dead["%s %s" % (mode, name)] = "%s: %s" % (type(exc).__name__, exc)
    print("DEAD %s %s: %s" % (mode, name, dead["%s %s" % (mode, name)]), flush=True)
    arm = started.pop(name, None)
    if arm is not None:
        arm.process.kill()


def phase(mode, names, arms, sites, cwd, work, dead):
    started = {}
    try:
        for name in names:
            try:
                started[name] = Arm(name, mode, arms, sites, cwd)
                print("%s: %s up" % (mode, name), flush=True)
            except Exception as exc:        # noqa: BLE001
                drop(dead, mode, started, name, exc)
        work(started)
    finally:
        for arm in started.values():
            arm.close()


def low_mean(values):
    ordered = sorted(values)
    return statistics.fmean(ordered[:max(1, len(ordered) * 90 // 100)])


def main(arms_file, out, machine):
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as long_test
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as bodies
    from test_the_times_of_a_long_page_e2e import _orders

    arms = json.loads(Path(arms_file).read_text(encoding="utf-8"))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    names = ["retail", "untouched"] + list(arms)
    orders = _orders(names)
    record = {"system": "windows" if sys.platform == "win32" else "linux", "machine": int(machine), "hits": {n: [] for n in names}, "scripts": {n: [] for n in names},
              "new-page": {n: [] for n in names}, "same-page": {n: [] for n in names}, "dead": {}}
    dead = record["dead"]
    with bodies._Site() as bodies_server, long_test._Site() as long_server, tempfile.TemporaryDirectory(prefix="invpw-probe-", ignore_cleanup_errors=True) as cwd:
        sites = (bodies_server.url(""), long_server.url(""))

        def cache(started):
            for round_ in range(CACHE_ROUNDS):
                for name in orders[round_ % len(orders)]:
                    if name not in started:
                        continue
                    try:
                        if round_ % 3 == 0:
                            record["hits"][name].append(started[name].ask(cmd="hits"))
                        record["scripts"][name].append(started[name].ask(cmd="scripts"))
                    except Exception as exc:        # noqa: BLE001
                        drop(dead, "cache", started, name, exc)
                print("cache round %d" % (round_ + 1), flush=True)

        def long(started):
            for round_ in range(LONG_ROUNDS):
                for name in orders[round_ % len(orders)]:
                    if name not in started:
                        continue
                    try:
                        for case in ("new-page", "same-page"):
                            record[case][name].append(started[name].ask(cmd="long", same_page=case == "same-page"))
                    except Exception as exc:        # noqa: BLE001
                        drop(dead, "long", started, name, exc)
                print("long round %d" % (round_ + 1), flush=True)

        try:
            phase("chrome", names, arms, sites, cwd, cache, dead)
            phase("plain", names, arms, sites, cwd, long, dead)
        finally:
            (out / ("observer-%s-%s.json" % (record["system"], machine))).write_text(json.dumps(record), encoding="utf-8")

        if int(machine) == 1:
            def profile(started):
                if "ours" not in started:
                    return
                arm = started["ours"]
                arm.ask(cmd="hits")                 # the first one waits for the start-up work of the profile, outside the profile
                arm.ask(cmd="profile_start")
                for _ in range(3):
                    arm.ask(cmd="hits")
                    arm.ask(cmd="scripts")
                for _ in range(2):
                    arm.ask(cmd="long", same_page=False)
                arm.ask(cmd="profile_stop", path=str(out.resolve() / ("profile-%s.json" % record["system"])))

            phase("chrome", ["ours"], arms, sites, cwd, profile, dead)

    print("| arm | cache hit ms (low mean) | 100 scripts load ms | long new dcl / load | long same dcl / load |")
    for name in names:
        hits = [value for batch in record["hits"][name] for value in batch]
        median = lambda rows, key: "%.1f" % statistics.median(load[key] for load in rows) if rows else "-"
        times = lambda case: "%s / %s" % (median(record[case][name], "dom_content_loaded"), median(record[case][name], "load"))
        print("| %s | %s | %s | %s | %s |" % (
            name, "%.3f" % low_mean(hits) if hits else "-", median(record["scripts"][name], "load"), times("new-page"), times("same-page")), flush=True)
    if dead:
        raise SystemExit("FAIL arms that stopped: %s" % sorted(dead))


if __name__ == "__main__":
    main(*sys.argv[1:])
