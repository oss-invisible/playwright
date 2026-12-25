"""Probe F429, temporary and never merged: the completion that FileAPI/url/sandboxed-iframe.html loses, arm against arm (Windows).

Arms: ours79 (the engine of the run of the series, its core), ff78 (the published firefox-78 with its own core, in its own environment),
retail and retail-hidden (stock, on the desktop of the job and on a hidden one), nojuggler79 (our engine with the profile of ours, driven
by Marionette). One browser per arm for the whole job, the arms in turn, the order rotated by one at every round and by the job.

An attempt is LOST when the page posts no completion report within LIMIT seconds of the navigation (on the bank every failure ends at the
60 s of the test and every success within 2.5 s). The top document and the frame record what reached them.
"""
import argparse
import contextlib
import json
import math
import os
import shutil
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEST = "/FileAPI/url/sandboxed-iframe.html"
LIMIT = 12.0

# Appended to resources/testharness.js of the checkout: it runs only in the srcdoc frame of the test, and tells the parent what it sees.
CHILD = r"""
;(function () {
  if (typeof window === "undefined" || location.href !== "about:srcdoc" || window.parent === window) { return; }
  var done = new WeakSet();
  document.addEventListener("load", function (e) { done.add(e.target); }, true);
  document.addEventListener("error", function (e) { done.add(e.target); }, true);
  addEventListener("load", function () { parent.postMessage({ type: "f429-childload" }, "*"); });
  setTimeout(function () {
    var pending = [];
    document.querySelectorAll("iframe,script[src],img,object,embed,link[href]").forEach(function (el) {
      if (!done.has(el)) { pending.push(el.tagName + " " + String(el.getAttribute("src") || el.getAttribute("href") || "").slice(0, 60)); }
    });
    parent.postMessage({ type: "f429-child", ready: document.readyState, pending: pending }, "*");
  }, 9000);
})();
"""

# Replaces the testharnessreport.js of the bank in this probe only: the same report, plus the order of what the top document saw.
REPORT = r"""
(function () {
  if (typeof window === "undefined" || window !== window.top) { return; }
  var send = window.fetch.bind(window);
  var stringify = JSON.stringify.bind(JSON);
  var log = [], count = {}, child = null;
  function at() { return Math.round(performance.now()); }
  function post(kind, more) {
    var origin = Math.round(performance.timeOrigin);
    more.kind = kind;
    more.origin = origin;
    more.url = location.href + "?" + kind + "=" + origin;
    more.ready = document.readyState;
    more.log = log;
    more.count = count;
    more.child = child;
    send("/_invpw/collect.py", { method: "POST", body: stringify(more) });
  }
  addEventListener("message", function (e) {
    var d = e.data;
    if (!d || !d.type) { return; }
    if (d.type === "f429-child") { child = d; }
    if (!count[d.type]) { count[d.type] = 0; log.push([d.type, at()]); }
    count[d.type]++;
  });
  document.addEventListener("load", function (e) { if (e.target.tagName === "IFRAME") { log.push(["iframeload", at()]); } }, true);
  addEventListener("load", function () { log.push(["load", at()]); });
  setTimeout(function () { post("diag", {}); }, 10500);
  add_completion_callback(function (tests, harness) {
    var states = {};
    for (var i = 0; i < tests.length; i++) { states[tests[i].status] = (states[tests[i].status] || 0) + 1; }
    post("report", { harness: harness.status, states: states, ms: at() });
  });
})();
"""


def fisher(a, n, b, m):
    """Two-sided exact p of a/n against b/m."""
    total, hits = n + m, a + b
    def weight(x):
        return math.comb(n, x) * math.comb(m, hits - x) / math.comb(total, hits)
    mine = weight(a)
    return min(1.0, sum(w for w in (weight(x) for x in range(max(0, hits - m), min(n, hits) + 1)) if w <= mine * (1 + 1e-9)))


def summarize(folder: Path) -> None:
    lines = [json.loads(text) for path in sorted(folder.rglob("results-*.jsonl")) for text in path.read_text(encoding="utf-8").splitlines()]
    measured = [line for line in lines if line["round"] >= 1 and not line["outcome"]]
    arms = sorted({line["arm"] for line in lines})
    lost = {arm: [line for line in measured if line["arm"] == arm and line["lost"]] for arm in arms}
    total = {arm: sum(1 for line in measured if line["arm"] == arm) for arm in arms}
    for arm in arms:
        good = [line["seen"]["ms"] for line in measured if line["arm"] == arm and not line["lost"]]
        errors = sum(1 for line in lines if line["arm"] == arm and line["outcome"])
        print(f"ARM {arm}: lost {len(lost[arm])}/{total[arm]}, ok ms median {statistics.median(good) if good else '-'} max {max(good) if good else '-'}, driver errors {errors}")
    for first, second in (("ours79", "ff78"), ("ours79", "retail"), ("ours79", "nojuggler79"), ("nojuggler79", "retail"), ("retail-hidden", "retail"), ("ff78", "retail")):
        if total.get(first) and total.get(second):
            p = fisher(len(lost[first]), total[first], len(lost[second]), total[second])
            print(f"P {first} {len(lost[first])}/{total[first]} vs {second} {len(lost[second])}/{total[second]}: {p:.4g}")
    for arm in arms:
        classes: dict = {}
        for line in lost[arm]:
            seen = line["seen"]
            if not seen:
                key = "no diag"
            else:
                child = seen.get("child") or {}
                key = (f"top ready={seen['ready']} load={'y' if any(name == 'load' for name, _ in seen['log']) else 'n'}"
                       f" iframeloads={sum(1 for name, _ in seen['log'] if name == 'iframeload')} complete={'y' if seen['count'].get('complete') else 'n'}"
                       f" results={seen['count'].get('result', 0)} childload={'y' if seen['count'].get('f429-childload') else 'n'}"
                       f" child ready={child.get('ready')} pending={json.dumps(child.get('pending'))[:200]}")
            classes[key] = classes.get(key, 0) + 1
        for key, number in sorted(classes.items(), key=lambda item: -item[1])[:8]:
            print(f"LOST {arm} x{number}: {key}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summarize", type=Path)
    parser.add_argument("--wpt", type=Path)
    parser.add_argument("--venv", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--published", help="the python of the environment that holds the published firefox-78")
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--minutes", type=float, default=6)
    args = parser.parse_args()
    if args.summarize:
        summarize(args.summarize)
        return 0

    sys.path.insert(0, str(HERE.parent / "tests"))
    sys.path.insert(0, str(HERE))
    import _retail_reference as retail
    import run
    import webfont_probe
    from invisible_core._headless import _WindowsVirtualDesktop
    from invisible_core.juggler import connection

    run.PUBLISHED = args.published
    # the page is plain http: no arm needs the certificate databases of the https pages
    run.cells.copy_trust_model = lambda model, profile: Path(profile).mkdir(parents=True, exist_ok=True)
    spawn = connection._spawn_windows
    launches: list = []

    def spy(executable, argv, env):
        """What the core hands to the browser at a launch, with a copy of the profile as it is before the browser writes in it."""
        profile = argv[argv.index("-profile") + 1]
        snapshot = Path(tempfile.mkdtemp(prefix="invpw-f429-snapshot-"))
        shutil.copytree(profile, snapshot, dirs_exist_ok=True)
        launches.append({"executable": executable, "argv": list(argv), "env": dict(env), "profile": profile, "snapshot": snapshot})
        return spawn(executable, argv, env)

    connection._spawn_windows = spy

    class Driven:
        """A Firefox driven by Marionette, spawned by the spawner of the core, on this desktop or on a hidden one of its own."""

        def __init__(self, executable, profile, env, hidden):
            self.executable, self.profile, self.env, self.hidden = executable, profile, env, hidden
            self.desktop = self.process = self.marionette = self.context = None

        def start(self):
            env = dict(self.env)
            env.pop("INVPW_DESKTOP", None)
            if self.hidden:
                self.desktop = _WindowsVirtualDesktop()
                self.desktop.start()
                env.update(self.desktop.launch_env())
            argv = ["-no-remote", "-wait-for-browser", "-foreground", "-profile", str(self.profile), "-marionette", "-remote-allow-system-access", "about:blank"]
            self.process = spawn(self.executable, argv, env)[2]
            threading.Thread(target=self.process.stdout.read, daemon=True).start()
            self.marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port(Path(self.profile), timeout=120))
            self.marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"pageLoadStrategy": "none"}}})

        def call(self, context, command, params):
            if self.context != context:
                self.marionette.call("Marionette:SetContext", {"value": context})
                self.context = context
            return self.marionette.call(command, params)

        go = run.Retail.go

        def stop(self):
            if self.marionette is not None:
                self.marionette.close()
            if self.process is not None:
                self.process.tree.end(grace=0, timeout=10)
            if self.desktop is not None:
                self.desktop.stop()

    def without_juggler(captured):
        """(executable, profile, env) of our binary as ours launches it, for Marionette: the profile of ours."""
        profile = Path(tempfile.mkdtemp(prefix="invpw-f429-bare-"))
        shutil.copytree(captured["snapshot"], profile, dirs_exist_ok=True)
        user = profile / "user.js"
        kept = user.read_text(encoding="utf-8").splitlines()
        names = {line.split('"')[1] for line in kept if line.startswith('user_pref("')}
        extra = {key: value for key, value in retail.PROFILE_PREFS.items() if key not in names}
        extra.update({"marionette.port": 0, "remote.prefs.recommended": False})
        user.write_text("\n".join(kept) + "\n" + retail._user_js(extra), encoding="utf-8")
        old = captured["profile"]
        env = {key: value.replace(old, str(profile)) for key, value in captured["env"].items()}
        env.update({"MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1", "MOZ_CRASHREPORTER_DISABLE": "1"})
        return captured["executable"], profile, env

    args.out.mkdir(parents=True, exist_ok=True)
    harness = args.wpt / "resources" / "testharness.js"
    harness.write_bytes(harness.read_bytes() + CHILD.encode("utf-8"))
    reports = Path(tempfile.mkdtemp(prefix="invpw-f429-reports-"))
    seen_files: set = set()
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / f"server-{args.shard}.log"), contextlib.ExitStack() as stack:
        (args.wpt / "resources" / "testharnessreport.js").write_text(REPORT, encoding="utf-8")  # after the server wrote the bank's one
        arms: dict = {}
        arms["ours79"] = stack.enter_context(run.ours(None, 1.0))
        captured = launches[0]
        print(f"flags of ours: {[a for a in captured['argv'] if a.startswith('-')]}", flush=True)
        prefs = dict(retail.PROFILE_PREFS)
        prefs.update({"remote.prefs.recommended": False, "layout.css.devPixelsPerPx": "1.0", "media.navigator.streams.fake": True, "media.cubeb.force_sample_rate": 48000})
        retail_env = dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1", MOZ_CRASHREPORTER_DISABLE="1")

        def retail_hidden():
            profile = Path(tempfile.mkdtemp(prefix="invpw-f429-retail-hidden-"))
            (profile / "user.js").write_text(retail._user_js(prefs), encoding="utf-8")
            return Driven(retail.retail_executable(), profile, retail_env, True)

        arms["ff78"] = stack.enter_context(run.published(None, 1.0))
        arms["retail"] = stack.enter_context(run.real(None, 1.0))
        for name, make in (("nojuggler79", lambda: Driven(*without_juggler(captured), hidden=True)), ("retail-hidden", retail_hidden)):
            arm = make()
            stack.callback(arm.stop)
            arm.start()
            arms[name] = arm.go

        names = list(arms)
        errors: dict = {}
        started = time.monotonic()
        number = 0
        with open(args.out / f"results-{args.shard}.jsonl", "w", encoding="utf-8") as results:
            while time.monotonic() - started < args.minutes * 60 and number < 200:
                turn = (number + args.shard) % len(names)
                for name in names[turn:] + names[:turn]:
                    if errors.get(name, 0) >= 3:  # an arm that answers no more must not eat the time of the others
                        continue
                    wall = time.time() * 1000
                    begun = time.monotonic()
                    found, diag, outcome = None, None, None
                    try:
                        arms[name](run.address(TEST))
                        while found is None and time.monotonic() < begun + LIMIT:
                            for path in reports.glob("*.json"):
                                if path.name in seen_files:
                                    continue
                                data = json.loads(run.written(path))
                                seen_files.add(path.name)
                                if data["origin"] < wall - 1500:  # a page an earlier attempt left open
                                    continue
                                if data["kind"] == "report":
                                    found = data
                                else:
                                    diag = data
                            time.sleep(0.02)
                    except Exception as failure:  # noqa: BLE001  the failure of one page is its outcome
                        outcome = f"{type(failure).__name__}: {str(failure)[:300]}"
                        print(f"round {number} {name}: {outcome}", flush=True)
                    errors[name] = errors.get(name, 0) + 1 if outcome else 0
                    lost = found is None or found["harness"] != 0
                    row = {"arm": name, "round": number, "shard": args.shard, "seconds": round(time.monotonic() - begun, 2), "outcome": outcome, "lost": lost, "seen": found or diag}
                    if row["seen"]:
                        row["seen"].pop("url", None)
                    results.write(json.dumps(row) + "\n")
                    results.flush()
                print(f"round {number} done at {time.monotonic() - started:.0f} s", flush=True)
                number += 1
    summarize(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
