"""Probe F429, temporary and never merged: the completion that FileAPI/url/sandboxed-iframe.html loses, arm against arm (Windows).

Arms: ours79 and ours79bis (the engine of the run of the series, its core; the same twice, the A/A pair), ff78 (the published firefox-78 with its own core, in its own environment),
retail and retail-hidden (stock, on the desktop of the job and on a hidden one), nojuggler79 (our engine with the profile of ours, driven
by Marionette). One browser per arm for the whole job, the launch order rotated by the job, the order within a round shuffled.

The sample is the machine (the job), not the attempt. Written before the numbers: "79" is ours79 and ours79bis together; a difference is
real only if the exact sign-flip test on the per machine differences gives p < 0.05, the mean difference is at least 5 points and at least
twice the one between ours79 and ours79bis; if those two differ with p < 0.05 the bench is noisy and nothing is called. Anything else is
"not distinguishable with N machines".

An attempt is LOST when the page posts no completion report within LIMIT seconds of the navigation (on the bank every failure ends at the
60 s of the test and every success within 2.5 s). The top document and the frame record what reached them.
"""
import argparse
import contextlib
import json
import math
import os
import queue
import random
import shutil
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEST = "/FileAPI/url/sandboxed-iframe.html"
LIMIT = 8.0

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
  }, 6000);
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
  setTimeout(function () { post("diag", {}); }, 7000);
  add_completion_callback(function (tests, harness) {
    var states = {};
    for (var i = 0; i < tests.length; i++) { states[tests[i].status] = (states[tests[i].status] || 0) + 1; }
    post("report", { harness: harness.status, states: states, ms: at() });
  });
})();
"""


def flip(differences):
    """Two-sided exact p of the sign-flip test on per machine differences."""
    seen = abs(sum(differences))
    hits = sum(1 for bits in range(2 ** len(differences))
               if abs(sum(-d if bits >> i & 1 else d for i, d in enumerate(differences))) >= seen - 1e-9)
    return hits / 2 ** len(differences)


def summarize(folder: Path) -> None:
    lines = [json.loads(text) for path in sorted(folder.rglob("results-*.jsonl")) for text in path.read_text(encoding="utf-8").splitlines()]
    measured = [line for line in lines if line["round"] >= 1 and not line["outcome"]]
    arms = sorted({line["arm"] for line in lines})
    shards = sorted({line["shard"] for line in lines})
    lost = {arm: [line for line in measured if line["arm"] == arm and line["lost"]] for arm in arms}

    def count(names, shard=None):
        chosen = [line for line in measured if line["arm"] in names and (shard is None or line["shard"] == shard)]
        return sum(1 for line in chosen if line["lost"]), len(chosen)

    for shard in shards:
        print(f"MACHINE {shard}: " + ", ".join(f"{arm} {'%d/%d' % count({arm}, shard)}" for arm in arms))
    for arm in arms:
        good = [line["seen"]["ms"] for line in measured if line["arm"] == arm and not line["lost"]]
        errors = sum(1 for line in lines if line["arm"] == arm and line["outcome"])
        a, n = count({arm})
        print(f"ARM {arm}: lost {a}/{n} ({100 * a / max(n, 1):.1f}%), ok ms median {statistics.median(good) if good else '-'} max {max(good) if good else '-'}, driver errors {errors}")
    both = {"ours79", "ours79bis"}
    pairs = ((("ours79",), ("ours79bis",), "A/A"), (both, ("ff78",), "79 vs 78"), (both, ("retail",), "79 vs retail"),
             (both, ("nojuggler79",), "79 vs 79 without Juggler"), (("nojuggler79",), ("retail",), "79 without Juggler vs retail"),
             (("retail-hidden",), ("retail",), "retail hidden vs retail"), (("ff78",), ("retail",), "78 vs retail"))
    for first, second, name in pairs:
        rates = []
        for shard in shards:
            (a, n), (b, m) = count(set(first), shard), count(set(second), shard)
            if n and m:
                rates.append(a / n - b / m)
        if rates:
            worse, better = sum(1 for d in rates if d > 1e-9), sum(1 for d in rates if d < -1e-9)
            (a, n), (b, m) = count(set(first)), count(set(second))
            print(f"P {name}: {a}/{n} vs {b}/{m}; mean per machine {100 * sum(rates) / len(rates):+.1f} points; first worse on {worse},"
                  f" better on {better}, equal on {len(rates) - worse - better} of {len(rates)} machines; sign-flip p {flip(rates):.4g}")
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

    class Own:
        """An arm of ours on a thread of its own: the sync API keeps one driver per thread, and the A/A pair needs two."""

        def __init__(self, stack):
            self.ask, self.answer = queue.Queue(), queue.Queue()
            self.thread = threading.Thread(target=self.serve, daemon=True)
            self.thread.start()
            self.take()
            stack.callback(self.stop)

        def serve(self):
            try:
                with run.ours(None, 1.0) as go:
                    self.answer.put(None)
                    while (url := self.ask.get()) is not None:
                        try:
                            go(url)
                            self.answer.put(None)
                        except Exception as failure:  # noqa: BLE001  handed to the caller
                            self.answer.put(failure)
            except BaseException as failure:  # noqa: BLE001
                self.answer.put(failure)

        def take(self):
            failure = self.answer.get(timeout=180)
            if failure is not None:
                raise failure

        def go(self, url):
            self.ask.put(url)
            self.take()

        def stop(self):
            self.ask.put(None)
            self.thread.join(60)

    args.out.mkdir(parents=True, exist_ok=True)
    harness = args.wpt / "resources" / "testharness.js"
    harness.write_bytes(harness.read_bytes() + CHILD.encode("utf-8"))
    reports = Path(tempfile.mkdtemp(prefix="invpw-f429-reports-"))
    seen_files: set = set()
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / f"server-{args.shard}.log"), contextlib.ExitStack() as stack:
        (args.wpt / "resources" / "testharnessreport.js").write_text(REPORT, encoding="utf-8")  # after the server wrote the bank's one
        prefs = dict(retail.PROFILE_PREFS)
        prefs.update({"remote.prefs.recommended": False, "layout.css.devPixelsPerPx": "1.0", "media.navigator.streams.fake": True, "media.cubeb.force_sample_rate": 48000})
        retail_env = dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1", MOZ_CRASHREPORTER_DISABLE="1")
        arms: dict = {}
        captured: list = []

        def retail_hidden():
            profile = Path(tempfile.mkdtemp(prefix="invpw-f429-retail-hidden-"))
            (profile / "user.js").write_text(retail._user_js(prefs), encoding="utf-8")
            return Driven(retail.retail_executable(), profile, retail_env, True)

        def driven(make):
            arm = make()
            stack.callback(arm.stop)
            arm.start()
            return arm.go

        def ours79():
            before = len(launches)
            go = Own(stack).go
            captured.append(launches[before])
            print(f"flags of ours: {[a for a in launches[before]['argv'] if a.startswith('-')]}", flush=True)
            return go

        makers = [("ours79", ours79), ("ff78", lambda: stack.enter_context(run.published(None, 1.0))),
                  ("ours79bis", lambda: Own(stack).go), ("retail", lambda: stack.enter_context(run.real(None, 1.0))),
                  ("nojuggler79", lambda: driven(lambda: Driven(*without_juggler(captured[0]), hidden=True))),
                  ("retail-hidden", lambda: driven(retail_hidden))]
        makers = makers[args.shard % len(makers):] + makers[:args.shard % len(makers)]
        order = [name for name, _ in makers]
        first, second = order.index("ours79"), order.index("nojuggler79")
        if second < first:  # the arm without Juggler takes the profile of ours: ours first
            makers[first], makers[second] = makers[second], makers[first]
        for name, make in makers:
            arms[name] = make()
            print(f"launched {name}", flush=True)

        names = list(arms)
        errors: dict = {}
        started = time.monotonic()
        number = 0
        with open(args.out / f"results-{args.shard}.jsonl", "w", encoding="utf-8") as results:
            while time.monotonic() - started < args.minutes * 60 and number < 200:
                order = list(names)
                random.Random(args.shard * 1000 + number).shuffle(order)
                for name in order:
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
