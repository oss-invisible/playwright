"""Probe (branch only, never merged): the long page of the times test on the browsers of probe/arms/one.py, one load at a time, in the order of a Williams square.

    python probe/arms/run.py <out.jsonl>        with MODE=new|same, FF=<engine executable>, ROUNDS (36), ARMS, INNER (or the size of the arm ``e``), INVPW_RETAIL_FIREFOX

The first round is not counted. Every window has the content size INNER says; without it ``e`` has to be the first arm, and the content size of its window is the one given.
"""
import json
import os
import queue
import statistics
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
sys.path.insert(0, str(HERE))

ARMS = os.environ.get("ARMS", "a a2 b0 b m_ui m_zoom m_layout m_privacy m_rest q_layout q_privacy").split()
ANSWER_S = 400


RAF = ("<script>addEventListener('load', () => setTimeout(() => { const t = []; const f = n => { t.push(n); if (t.length < 241) requestAnimationFrame(f);"
       " else window.raf = t.slice(1).map((x, i) => x - t[i]); }; requestAnimationFrame(f); }, 1000))</script>")


def spread(deltas):
    s = sorted(deltas)
    return "n %d  mean %.3f  sd %.3f  min %.2f  p5 %.2f  p50 %.2f  p95 %.2f  max %.2f" % (
        len(s), statistics.mean(s), statistics.pstdev(s), s[0], s[len(s) // 20], s[len(s) // 2], s[len(s) * 19 // 20], s[-1])


def orders(n):
    """Each arm once in each place, and each arm after each other the same number of times."""
    first, low, high = [0], 1, n - 1
    while len(first) < n:
        first.append(low)
        low += 1
        if len(first) < n:
            first.append(high)
            high -= 1
    rows = [[(x + i) % n for x in first] for i in range(n)]
    if n % 2:
        rows += [row[::-1] for row in rows]
    return rows


class Arm:
    def __init__(self, name, firefox, inner):
        self.name = name
        self.process = subprocess.Popen([sys.executable, "-u", str(HERE / "one.py"), name, firefox, json.dumps(inner) if inner else "-"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.ready = self._answer()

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
                raise RuntimeError("no answer in %d s" % ANSWER_S) from None
            if line is None:
                raise RuntimeError("ended with %r" % self.process.wait(ANSWER_S))
            if line.startswith("ARM "):
                return json.loads(line[4:])
            sys.stderr.write("%s: %s" % (self.name, line))

    def load(self, url, same_page):
        self.process.stdin.write(json.dumps({"url": url, "same_page": same_page}) + "\n")
        self.process.stdin.flush()
        return self._answer()

    def raf(self, url):
        self.process.stdin.write(json.dumps({"raf": url}) + "\n")
        self.process.stdin.flush()
        return self._answer()

    def close(self):
        if self.process.poll() is None:
            try:
                self.process.stdin.close()
                self.process.wait(ANSWER_S)
            except (OSError, subprocess.TimeoutExpired):
                self.process.kill()


def main(out_path):
    import omni
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _Site

    mode, rounds, ff = os.environ["MODE"], int(os.environ.get("ROUNDS", "36")), os.environ["FF"]
    root = tempfile.mkdtemp(prefix="invpw-arms-", dir=os.environ.get("RUNNER_TEMP"))
    noactor = omni.copy_without(ff, os.path.join(root, "noactor"), "noactor")
    binaries = {name: noactor for name in ARMS if name[0] in "bmpq"}
    sites, arms, inner, missing = {}, {}, json.loads(os.environ["INNER"]) if os.environ.get("INNER") else None, []
    with open(out_path, "w", encoding="utf-8") as out:
        def keep(record):
            out.write(json.dumps(record) + "\n")
            out.flush()

        try:
            for name in ARMS:
                sites[name] = _Site().__enter__()
                try:
                    arm = Arm(name, binaries.get(name, ff), inner)
                    print("%s ready: %s" % (name, {k: v for k, v in arm.ready.items() if k not in ("declared", "names", "values")}), flush=True)
                    keep({"arm": name, "ready": arm.ready})
                    if name == "e":
                        first = arm.load(sites[name].url("/page"), False)
                        inner = first["inner"]
                        print("the content size of the product: %s" % inner, flush=True)
                except Exception as exc:        # noqa: BLE001
                    print("ARM NOT STARTED %s: %s: %s" % (name, type(exc).__name__, exc), flush=True)
                    missing.append(name)
                    if name == "e":
                        raise SystemExit("FAIL no size to give the other arms")
                    continue
                arms[name] = arm
            names = [name for name in ARMS if name in arms]
            rows = orders(len(names))
            raf_site = _Site(RAF).__enter__()

            def frames(when):
                for name in names:
                    try:
                        got = arms[name].raf(raf_site.url("/page"))
                    except Exception as exc:        # noqa: BLE001
                        got = {"error": "%s: %s" % (type(exc).__name__, exc)}
                    keep({"arm": name, "when": when, "frames": got.get("raf"), "error_raf": got.get("error")})
                    print("raf %s %s: %s" % (when, name, spread(got["raf"]) if got.get("raf") else got.get("error", "")[:300]), flush=True)

            frames("before")
            failed = {name: 0 for name in names}
            for round_ in range(rounds + 1):
                for place, index in enumerate(rows[round_ % len(rows)]):
                    name = names[index]
                    if failed[name] >= 3:
                        continue
                    try:
                        got = arms[name].load(sites[name].url("/page"), mode == "same")
                    except Exception as exc:        # noqa: BLE001
                        got = {"error": "%s: %s" % (type(exc).__name__, exc)}
                    keep(dict(got, arm=name, round=round_, place=place, mode=mode))
                    if "error" in got:
                        print("round %d %s: %s" % (round_, name, got["error"][:300]), flush=True)
                        failed[name] += 1
                    else:
                        failed[name] = 0
                print("round %d done" % round_, flush=True)
            frames("after")
            missing += [name for name in names if failed[name] >= 3]
        finally:
            for arm in arms.values():
                arm.close()
    records = [json.loads(line) for line in Path(out_path).read_text(encoding="utf-8").splitlines()]
    for name in ARMS:
        loads = [r for r in records if r["arm"] == name and r.get("round", 0) > 0 and "times" in r]
        if not loads:
            print("%-3s no load" % name)
            continue
        med = {key: statistics.median(r["times"][key] for r in loads) for key in ("dom_content_loaded", "load", "longest_gap")}
        print("%-3s n %d  dcl %.1f  load %.1f  gap %.1f  inner %s  uc %s" % (
            name, len(loads), med["dom_content_loaded"], med["load"], med["longest_gap"],
            sorted({tuple(r["inner"]) for r in loads}), sorted({r["uc"] for r in loads if "uc" in r})))
    sizes = {(r["arm"], tuple(r["inner"])) for r in records if "times" in r}
    if {size for _, size in sizes} != {tuple(inner)}:
        raise SystemExit("FAIL the content sizes differ: %s, the product's is %s" % (sorted(sizes), inner))
    if missing:
        raise SystemExit("FAIL arms missing or dropped: %s" % missing)


if __name__ == "__main__":
    main(sys.argv[1])
