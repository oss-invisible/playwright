"""Probe F415, temporary and never merged: where the milliseconds between loadstart and loadedmetadata are on a warm browser (Windows).

The arms differ in one thing each: the retail build on the visible desktop and on a hidden one; ours hidden (what headless=True is
on Windows) and visible; our binary with the profile of ours but no Juggler, driven by Marionette (c); the same without a group of
the prefs of ours (d1 media, d2 network, d3 composition). Each navigation loads a video (or fetches the same file) while the page
is parsed, after its load, and from the HTTP cache.
"""
import argparse
import contextlib
import json
import os
import queue
import shutil
import statistics
import struct
import sys
import tempfile
import threading
import time
import uuid
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent

PAGE = r"""<!DOCTYPE html>
<meta charset="utf-8">
<title>f415</title>
<script src="/common/media.js"></script>
<script src="/resources/testharness.js"></script>
<body>
<video id="v">
<track default>
<script>
"use strict";
var q = new URLSearchParams(location.search), mode = q.get("mode"), n = q.get("n");
var out = {url: location.pathname + location.search, mode: mode, visibility: document.visibilityState, focus: document.hasFocus(), phases: {}};
var src = getVideoURI("/media/counting");
var EVENTS = ["loadstart", "progress", "suspend", "loadedmetadata", "loadeddata", "stalled", "waiting", "error"];
function timing(url) {
  return performance.getEntriesByName(new URL(url, location.href).href).map(function (e) {
    return {start: e.startTime, request: e.requestStart, response: e.responseStart, end: e.responseEnd, size: e.transferSize};
  });
}
function phase(name, url, video) {
  return new Promise(function (resolve) {
    var t = {t0: performance.now()}, over = false, guard;
    function done() {
      if (over) return;
      over = true;
      clearTimeout(guard);
      setTimeout(function () { t.timing = timing(url); out.phases[name] = t; resolve(); }, 100);
    }
    guard = setTimeout(function () { t.timeout = true; done(); }, 6000);
    if (mode === "video") {
      EVENTS.forEach(function (e) {
        video.addEventListener(e, function () { if (!(e in t)) t[e] = performance.now(); if (e === "loadeddata" || e === "error") done(); });
      });
      video.src = url;
    } else {
      fetch(url).then(function (r) { t.response = performance.now(); return r.arrayBuffer(); })
        .then(function (b) { t.body = performance.now(); t.bytes = b.byteLength; done(); }, function (e) { t.error = String(e); done(); });
    }
  });
}
function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
function fresh() { var v = document.createElement("video"); document.body.appendChild(v); return v; }
var parsing = phase("parse", src + "?p=" + n, document.getElementById("v"));
</script>
</video>
<script>
parsing
  .then(function () { return new Promise(function (r) { if (document.readyState === "complete") r(); else addEventListener("load", function () { r(); }); }); })
  .then(function () { return wait(1000); })
  .then(function () { return phase("loaded", src + "?l=" + n, fresh()); })
  .then(function () {
    var u = src + "?pipe=header(Cache-Control,max-age=3600)&c=" + n;
    return fetch(u).then(function (r) { return r.arrayBuffer(); }).then(function () { return wait(200); })
      .then(function () { performance.clearResourceTimings(); return phase("cached", u, fresh()); });
  })
  .then(function () { return fetch("/_invpw/collect.py", {method: "POST", body: JSON.stringify(out)}); });
</script>
"""


# The second probe (--juggler): the Juggler of the engine changed inside omni.ja on the runner only, one copy of the engine per arm.
# b: the data reaches the real listener before the client is told. c: no hook per request (the ceiling). d: the agents of the content
# process are born at the load of a document of the web, not at its birth (to measure only).
NET = "NetworkObserver.js"
CHILD = "JugglerFrameChild.sys.mjs"
PATCHES = {
    "b-listener-first": [
        (NET, "    this._sendOnRequest(false);\n    this._originalListener.onStartRequest(aRequest);\n",
              "    this._originalListener.onStartRequest(aRequest);\n    this._sendOnRequest(false);\n"),
        (NET, "    this._sendOnResponse(false);\n\n    // Stealthfox 2026-12-13",
              "    try { this._handOver(aRequest, aInputStream, aOffset, aCount); } finally { this._sendOnResponse(false); }\n  }\n\n"
              "  _handOver(aRequest, aInputStream, aOffset, aCount) {\n    // Stealthfox 2026-12-13"),
    ],
    "c-nohook": [(NET, "  _onRequest(channel, topic) {\n", "  _onRequest(channel, topic) {\n    return;\n")],
    "d-late-init": [
        (CHILD, "    let agents = topBrowingContextToAgents.get(this.browsingContext);\n    traceFrameChild(",
                "    let agents = topBrowingContextToAgents.get(this.browsingContext);\n"
                "    if (!agents && this.document.documentURI.startsWith('http') && this.document.readyState !== 'complete') {\n"
                "      this._late = true;\n      return;\n    }\n    traceFrameChild("),
        (CHILD, "    const agents = this._agents();\n    if (['DOMWindowCreated'",
                "    if (this._late && aEvent.type === 'load' && aEvent.target === this.document) {\n"
                "      this._late = false;\n      const born = initialize(this.browsingContext, this.docShell);\n"
                "      topBrowingContextToAgents.set(this.browsingContext, born);\n      born.channel.bindToActor(this);\n"
                "      born.actor = this;\n      return;\n    }\n    const agents = this._agents();\n    if (['DOMWindowCreated'"),
    ],
}


def read_jar(jar: Path) -> dict:
    """Entries of Mozilla's optimized jar: the central directory comes first, so zipfile refuses it (probe/78-hdx, probe/qi.py)."""
    data = jar.read_bytes()
    end = data.rfind(b"PK\x05\x06")
    count, _, at = struct.unpack_from("<HII", data, end + 10)
    entries = {}
    for _ in range(count):
        method, = struct.unpack_from("<H", data, at + 10)
        size, = struct.unpack_from("<I", data, at + 20)
        n, extra, comment = struct.unpack_from("<HHH", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        name = data[at + 46:at + 46 + n].decode("utf-8")
        ln, le = struct.unpack_from("<HH", data, local + 26)
        raw = data[local + 30 + ln + le:local + 30 + ln + le + size]
        entries[name] = zlib.decompress(raw, -15) if method == 8 else raw
        at += 46 + n + extra + comment
    return entries


def patched_engine(engine: str, edits: list) -> str:
    """firefox.exe of a copy of the engine whose Juggler carries <edits>."""
    folder = Path(tempfile.mkdtemp(prefix="invpw-f415-engine-")) / "e"
    shutil.copytree(Path(engine).parent, folder)
    done = 0
    for jar in (folder / "omni.ja", folder / "browser" / "omni.ja"):
        entries = read_jar(jar)
        hit = False
        for entry in [e for e in entries if "juggler" in e and not e.startswith("jsloader/")]:
            mine = [(old, new) for name, old, new in edits if entry.endswith("/" + name)]
            if mine:
                text = entries[entry].decode("utf-8").replace("\r\n", "\n")
                for old, new in mine:
                    assert text.count(old) == 1, (entry, old, text.count(old))
                    text = text.replace(old, new)
                    done += 1
                entries[entry] = text.encode("utf-8")
                hit = True
        if hit:
            with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
                for entry, body in entries.items():
                    if not (entry.startswith("jsloader/") and "juggler" in entry):
                        out.writestr(entry, body)
    assert done == len(edits), (done, len(edits))
    return str(folder / Path(engine).name)


def cells_of(line: dict) -> dict:
    """{(phase, measure): milliseconds} of one navigation."""
    found = {}
    for phase, t in line["report"]["phases"].items():
        if line["mode"] == "video":
            for name, a, b in (("set>loadstart", "t0", "loadstart"), ("ls>meta", "loadstart", "loadedmetadata"), ("meta>data", "loadedmetadata", "loadeddata"), ("ls>data", "loadstart", "loadeddata")):
                if a in t and b in t:
                    found[phase, name] = t[b] - t[a]
        else:
            for name, a, b in (("set>response", "t0", "response"), ("set>body", "t0", "body")):
                if a in t and b in t:
                    found[phase, name] = t[b] - t[a]
        if t.get("timing"):
            e = t["timing"][0]
            if e["request"]:
                found[phase, "rt queue"] = e["request"] - e["start"]
                found[phase, "rt ttfb"] = e["response"] - e["request"]
            found[phase, "rt body"] = e["end"] - e["response"] if e["response"] else 0.0
            found[phase, "rt total"] = e["end"] - e["start"]
            found[phase, "rt from_cache"] = 1.0 if e["size"] == 0 else 0.0
    return found


def summarize(folder: Path) -> None:
    lines = [json.loads(text) for path in sorted(folder.rglob("results-*.jsonl")) for text in path.read_text(encoding="utf-8").splitlines()]
    measured = [line for line in lines if line["round"] >= 0]
    arms = list(dict.fromkeys(line["arm"] for line in lines))
    values: dict = {}
    for line in measured:
        if line["report"]:
            for (phase, name), value in cells_of(line).items():
                values.setdefault((line["mode"], phase, name, line["arm"]), []).append(value)
    for arm in arms:
        mine = [line for line in measured if line["arm"] == arm]
        hidden = sum(1 for line in mine if line["report"] and line["report"]["visibility"] != "visible")
        bad = sum(1 for line in mine if not line["report"] or any(t.get("timeout") or t.get("error") for t in line["report"]["phases"].values()))
        print(f"ARM {arm}: navigations {len(mine)}, without report or with a timeout/error {bad}, page hidden {hidden}")
    print("median ms (n) | " + " | ".join(arms))
    for mode, phase, name in sorted(dict.fromkeys((m, p, k) for m, p, k, _ in values)):
        cells = []
        for arm in arms:
            got = values.get((mode, phase, name, arm), [])
            if name == "rt from_cache":
                cells.append(f"{sum(got):.0f}/{len(got)}" if got else "-")
            else:
                cells.append(f"{statistics.median(got):.2f} ({len(got)})" if got else "-")
        print(f"{mode} {phase} {name} | " + " | ".join(cells))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summarize", type=Path)
    parser.add_argument("--wpt", type=Path)
    parser.add_argument("--venv", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--juggler", action="store_true")
    args = parser.parse_args()
    if args.summarize:
        summarize(args.summarize)
        return 0

    sys.path.insert(0, str(HERE.parent / "tests"))
    sys.path.insert(0, str(HERE))
    import _retail_reference as retail
    import collect
    import run
    import webfont_probe
    from invisible_core._headless import _WindowsVirtualDesktop
    from invisible_core.juggler import connection
    from invisible_playwright import InvisiblePlaywright

    spawn = connection._spawn_windows
    launches: dict = {}

    def spy(executable, argv, env):
        """What the core hands to the browser at a launch, with a copy of the profile as it is before the browser writes in it."""
        profile = argv[argv.index("-profile") + 1]
        snapshot = Path(tempfile.mkdtemp(prefix="invpw-f415-snapshot-"))
        shutil.copytree(profile, snapshot, dirs_exist_ok=True)
        launches[os.path.normcase(profile)] = {"executable": executable, "argv": list(argv), "env": dict(env), "profile": profile, "snapshot": snapshot}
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

    class Ours:
        """Ours as a user drives it, in a thread of its own: the sync API takes one instance per thread."""

        def __init__(self, headless, binary=None, evaluate=False):
            self.headless, self.binary, self.evaluate = headless, binary or run.ENGINE, evaluate
            self.seen = {"request": 0, "domcontentloaded": 0}
            self.profile = Path(tempfile.mkdtemp(prefix="invpw-f415-ours-"))
            self.asked, self.answered = queue.Queue(), queue.Queue()
            self.thread = threading.Thread(target=self.serve, daemon=True)

        def serve(self):
            try:
                with InvisiblePlaywright(seed=run.SEED, binary_path=self.binary, headless=self.headless, humanize=False, show_cursor=False, profile_dir=self.profile, timezone=run.ZONE, locale=run.LANGUAGE) as context:
                    page = context.pages[0] if context.pages else context.new_page()
                    self.answered.put(("ready", page.evaluate("devicePixelRatio")))
                    while (url := self.asked.get()) is not None:
                        try:
                            context.clear_cookies()
                            fresh = context.new_page()
                            page.close()
                            page = fresh
                            if self.evaluate:
                                # the same way for every arm of --juggler: an arm without hooks cannot be driven by goto
                                for event in self.seen:
                                    page.on(event, lambda *_, event=event: self.seen.__setitem__(event, self.seen[event] + 1))
                                page.evaluate("u => { setTimeout(() => location.assign(u), 0); }", url)
                            else:
                                page.goto(url, wait_until="commit", timeout=30000)
                            self.answered.put(("ok", None))
                        except Exception as failure:  # noqa: BLE001
                            self.answered.put(("failed", repr(failure)[:300]))
            except BaseException as failure:  # noqa: BLE001
                self.answered.put(("dead", repr(failure)[:600]))

        def start(self):
            self.thread.start()
            state, value = self.answered.get(timeout=180)
            if state != "ready":
                raise RuntimeError(f"ours did not start: {value}")
            self.dpr = value

        def go(self, url):
            self.asked.put(url)
            state, value = self.answered.get(timeout=60)
            if state != "ok":
                raise RuntimeError(value)

        def stop(self):
            self.asked.put(None)
            self.thread.join(60)

    def profile_of(prefix, lines):
        profile = Path(tempfile.mkdtemp(prefix=prefix))
        Path(profile, "user.js").write_text(lines, encoding="utf-8")
        return profile

    def without_juggler(captured, drop, keep=()):
        """(executable, profile, env) of our binary as ours launches it, for Marionette: the profile of ours, less the prefs of <drop>."""
        profile = Path(tempfile.mkdtemp(prefix="invpw-f415-bare-"))
        shutil.copytree(captured["snapshot"], profile, dirs_exist_ok=True)
        user = profile / "user.js"
        kept, dropped = [], []
        for line in user.read_text(encoding="utf-8").splitlines():
            name = line.split('"')[1] if line.startswith('user_pref("') else ""
            if drop and name.startswith(drop) and not (keep and name.startswith(keep)):
                dropped.append(name)
            else:
                kept.append(line)
        names = {line.split('"')[1] for line in kept if line.startswith('user_pref("')}
        extra = {key: value for key, value in retail.PROFILE_PREFS.items() if key not in names}
        extra.update({"marionette.port": 0, "remote.prefs.recommended": False})
        user.write_text("\n".join(kept) + "\n" + retail._user_js(extra), encoding="utf-8")
        print(f"prefs of ours: {len(names)} kept, {len(dropped)} dropped: {' '.join(dropped)}", flush=True)
        old = captured["profile"]
        env = {key: value.replace(old, str(profile)) for key, value in captured["env"].items()}
        env.update({"MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1", "MOZ_CRASHREPORTER_DISABLE": "1"})
        return captured["executable"], profile, env

    args.out.mkdir(parents=True, exist_ok=True)
    (args.wpt / "_invpw").mkdir(exist_ok=True)
    (args.wpt / "_invpw" / "f415.html").write_text(PAGE, encoding="utf-8")
    reports = Path(tempfile.mkdtemp(prefix="invpw-f415-reports-"))
    arms: dict = {}
    started = time.monotonic()
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / f"server-{args.shard}.log"):
        try:
            first = "a-asis" if args.juggler else "ours-hidden"
            arms[first] = Ours(True, evaluate=args.juggler)
            arms[first].start()
            captured = next(iter(launches.values()))  # the first launch is this one
            dpr = arms[first].dpr
            print(f"dpr {dpr}; flags of ours: {[a for a in captured['argv'] if a.startswith('-')]}; env names added by ours: {sorted(set(captured['env']) - set(os.environ))}", flush=True)
            if args.juggler:
                for name, edits in PATCHES.items():
                    try:
                        arm = Ours(True, patched_engine(run.ENGINE, edits), evaluate=True)
                        arm.start()
                        arms[name] = arm
                    except Exception as failure:  # noqa: BLE001
                        print(f"arm {name} did not start: {type(failure).__name__}: {str(failure)[:300]}", flush=True)
            else:
                arms["ours-visible"] = Ours(False)
                arms["ours-visible"].start()
            prefs = dict(retail.PROFILE_PREFS)
            prefs.update({"remote.prefs.recommended": False, "layout.css.devPixelsPerPx": str(dpr), "media.navigator.streams.fake": True, "media.cubeb.force_sample_rate": 48000,
                          "widget.windows.window_occlusion_tracking.enabled": False})
            env = dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1", MOZ_CRASHREPORTER_DISABLE="1")
            for name, hidden in (("retail-visible", False),) if args.juggler else (("retail-visible", False), ("retail-hidden", True)):
                arms[name] = Driven(retail.retail_executable(), profile_of("invpw-f415-retail-", retail._user_js(prefs)), env, hidden)
                arms[name].start()
            # a group of prefs the engine cannot start without ends that arm alone: the others go on. d1b keeps the declarations of codecs
            for name, drop, keep in (("c-nojuggler", None, ()), ("d1-nomedia", ("media.",), ()), ("d1b-nomedia-codecs-kept", ("media.",), ("media.decod", "media.encoder", "media.peerconnection")),
                                     ("d2-nonetwork", ("network.",), ()), ("d3-nogfx", ("gfx.", "layers.", "webrender.", "webgl.", "layout.frame_rate", "widget.windows."), ())):
                if args.juggler and name != "c-nojuggler":
                    continue
                arm = Driven(*without_juggler(captured, drop, keep), hidden=True)
                try:
                    arm.start()
                    arms[name] = arm
                except Exception as failure:  # noqa: BLE001
                    print(f"arm {name} did not start: {type(failure).__name__}: {str(failure)[:200]}", flush=True)
                    with contextlib.suppress(Exception):
                        arm.stop()
            names = list(arms)
            failed: dict = {}
            with open(args.out / f"results-{args.shard}.jsonl", "w", encoding="utf-8") as results:
                for number in range(-2, args.rounds):
                    turn = (number + args.shard) % len(names)
                    for name in names[turn:] + names[:turn]:
                        if failed.get(name, 0) >= 3:  # an arm that answers no more must not eat the time of the others
                            continue
                        for mode in ("video", "fetch") if (number + args.shard) % 2 else ("fetch", "video"):
                            url = run.address(f"/_invpw/f415.html?mode={mode}&n={uuid.uuid4().hex}")
                            report = reports / (collect.key_of(url) + ".json")
                            found, outcome = None, None
                            try:
                                arms[name].go(url)
                                end = time.monotonic() + 30
                                while time.monotonic() < end and not report.exists():
                                    time.sleep(0.02)
                                if report.exists():
                                    found = json.loads(run.written(report))
                                else:
                                    outcome = "no report"
                            except Exception as failure:  # noqa: BLE001
                                outcome = f"{type(failure).__name__}: {str(failure)[:300]}"
                            failed[name] = failed.get(name, 0) + 1 if outcome else 0
                            if outcome:
                                print(f"round {number} {name} {mode}: {outcome}", flush=True)
                            results.write(json.dumps({"arm": name, "round": number, "mode": mode, "report": found, "outcome": outcome}) + "\n")
                            results.flush()
                    print(f"round {number} done at {time.monotonic() - started:.0f} s", flush=True)
            for name, arm in arms.items():
                if getattr(arm, "evaluate", False):
                    print(f"client of {name} saw {arm.seen}", flush=True)
        finally:
            for arm in arms.values():
                with contextlib.suppress(Exception):
                    arm.stop()
    summarize(args.out)
    lines = [json.loads(text) for text in (args.out / f"results-{args.shard}.jsonl").read_text(encoding="utf-8").splitlines()]
    wanted = ("retail-visible", "c-nojuggler", "a-asis") if args.juggler else ("retail-visible", "retail-hidden", "ours-hidden", "ours-visible", "c-nojuggler")
    short = [name for name in wanted if sum(1 for line in lines if line["arm"] == name and line["round"] >= 0 and line["report"]) < args.rounds]
    if short:
        print(f"arms with missing reports: {short}, arms started: {len(arms)}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
