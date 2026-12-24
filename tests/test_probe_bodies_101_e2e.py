"""PROBE, never merged: the LARGE page of 100 scripts of 1 MiB, loaded many times on retail Firefox 159 and on ours, idle and with the processor full.
Every load whose script entries are not 100, or whose server requests are not one per script, is written down."""
import contextlib, gzip, json, os, subprocess, sys, time
from collections import Counter
from pathlib import Path

import pytest
import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as T
from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _stock_twin import MARIONETTE_ARGS, Chrome
from _window_origin import CASES, launch_case

pytestmark = pytest.mark.e2e

BUDGET_S = 780
BLOCK = 40
READ_JS = """(() => {
  const nav = performance.getEntriesByType('navigation')[0];
  const res = performance.getEntriesByType('resource').filter(e => e.name.includes('/script-big/'));
  const by = {};
  for (const e of res) (by[e.name] = by[e.name] || []).push(e);
  const keys = ['startTime','initiatorType','deliveryType','transferSize','encodedBodySize','decodedBodySize','fetchStart','requestStart','responseStart','responseEnd','duration','renderBlockingStatus','nextHopProtocol'];
  const dups = Object.keys(by).filter(n => by[n].length > 1).map(n => ({name: n, order: res.map((e, i) => e.name === n ? i : -1).filter(i => i >= 0),
    entries: by[n].map(e => Object.fromEntries(keys.map(k => [k, e[k]])))}));
  return {load: nav.loadEventStart, dcl: nav.domContentLoadedEventStart, count: res.length, names: Object.keys(by).length, dups,
          zero: res.filter(e => e.duration === 0).length, longest: Math.max(...res.map(e => e.duration))};
})()"""


class Site(T._Site):
    def __init__(self):
        self.paths = Counter()
        super().__init__()

    def _answer(self, path):
        if path.startswith("/script-big/"):
            with self._lock:
                self.paths[path] += 1
        return super()._answer(path)


@contextlib.contextmanager
def busy(on):
    procs = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(os.cpu_count() if on else 0)]
    try:
        yield
    finally:
        for p in procs:
            p.kill()
            p.wait()


def sizes(folder):
    return {p: p.stat().st_size for p in folder.iterdir()}


def one(site, driver):
    with T._fresh_page(driver) as page:
        page.goto(site.url("/page-big"))
        T._until(page, lambda: page.eval(T.READY_JS % {"marker": '"/script-big/"', "count": T.BODIES}), "load and 100 entries")
        return page.eval(READ_JS)


def block(site, driver, logs, out, tag, row, deadline):
    for n in range(BLOCK):
        if time.monotonic() > deadline:
            break
        before, offsets = Counter(site.paths), sizes(logs) if logs else {}
        got = one(site, driver)
        asked = Counter(site.paths) - before
        row["loads"] += 1
        row["load_ms"].append(got["load"])
        odd = {p: c for p, c in asked.items() if c != 1}
        if got["count"] != T.BODIES or odd or sum(asked.values()) != T.BODIES:
            got.update(load_number=n, server_requests=sum(asked.values()), server_odd=odd,
                       server_of_dups={d["name"]: asked["/script-big/" + d["name"].rsplit("/", 1)[1]] for d in got["dups"]})
            row["odd"].append(got)
            print("ODD", tag, json.dumps(got), flush=True)
            if logs and len(row["odd"]) <= 4:
                chunk = b""
                for p in sorted(logs.iterdir()):
                    with p.open("rb") as f:
                        f.seek(offsets.get(p, 0))
                        chunk += b"==== " + p.name.encode() + b"\n" + f.read()
                (out / ("log-%s-%d.txt.gz" % (tag, n))).write_bytes(gzip.compress(chunk))


def test_probe_bodies_101(firefox_binary, monkeypatch, tmp_path):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    out = Path(os.environ["RUNNER_TEMP"]) / "invpw-evidence"
    out.mkdir(parents=True, exist_ok=True)
    executable = retail_executable()
    shard = int(os.environ.get("PROBE_SHARD", "1"))
    deadline = time.monotonic() + BUDGET_S
    rows = []
    with Site() as site:
        k = 0
        while time.monotonic() < deadline:
            loaded = bool((k + shard) % 2)
            logged = bool(((k + shard) // 2) % 2)
            for kind in (("retail", "ours") if k % 2 == 0 else ("ours", "retail")):
                if time.monotonic() >= deadline:
                    break
                tag = "s%d-b%d-%s" % (shard, k, kind)
                logs = None
                if logged:
                    logs = tmp_path / tag
                    logs.mkdir()
                    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,ScriptLoader:4")
                    monkeypatch.setenv("MOZ_LOG_FILE", str(logs / "moz"))
                else:
                    monkeypatch.delenv("MOZ_LOG", raising=False)
                    monkeypatch.delenv("MOZ_LOG_FILE", raising=False)
                row = {"tag": tag, "browser": kind, "cpu": loaded, "log": logged, "loads": 0, "load_ms": [], "odd": []}
                rows.append(row)
                try:
                    if kind == "retail":
                        with RetailSession(executable, CASES[T.CASE][0]) as session:
                            with busy(loaded):
                                block(site, RetailDriver(session), logs, out, tag, row, deadline)
                    else:
                        with launch_case(firefox_binary, T.CASE, extra_args=MARIONETTE_ARGS, extra_prefs={"marionette.port": 0}) as browser:
                            page = browser.new_context().new_page()
                            chrome = Chrome(page)
                            try:
                                with busy(loaded):
                                    block(site, PlaywrightDriver(page, chrome), logs, out, tag, row, deadline)
                            finally:
                                chrome.close()
                except Exception as exc:  # the probe goes on: what broke a block is written in its row
                    row["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:500])
                print(tag, "cpu", loaded, "log", logged, "loads", row["loads"], "odd", len(row["odd"]), row.get("error", ""), flush=True)
                (out / ("bodies101-s%d.json" % shard)).write_text(json.dumps(rows), encoding="utf-8")
            k += 1
