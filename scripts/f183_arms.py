"""Probe, not for merge: the upside-down reading of a worker's WebGL canvas on Linux, by arm, with the stretches of each reading.

Arms: retail Firefox; our product (automation, headless); our product prefs with no automation; the same with the GL files of the engine
replaced by the host's; our engine on the bare profile (the engine's switch off). Launches alternate between the arms. The page is the one of the
e2e of the worker canvas, plus timestamps: the worker's post, the first moment the worker is past its commit, the message and the read in the page.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import _retail_reference  # noqa: E402
import test_a_webgl_canvas_drawn_in_a_worker_is_not_read_upside_down_e2e as gate  # noqa: E402

LAUNCHES = int(os.environ.get("F183_LAUNCHES", "30"))
PROFILED = 3
ARMS = ("retail", "full", "noauto", "hostgl", "bare")


def marked(page):
    edits = (
        ("onmessage = (ev) => {\n",
         "const now = () => performance.timeOrigin + performance.now();\nconst mc = new MessageChannel(); let t0 = 0, tp = 0;\n"
         'mc.port1.onmessage = () => { performance.mark("w-committed"); postMessage({t: [t0, tp, now()]}); };\n'
         'onmessage = (ev) => {\n  t0 = now(); performance.mark("w-got");\n'),
        ('  postMessage("drawn");', '  performance.mark("w-posted"); tp = now();\n  postMessage("drawn");\n  mc.port2.postMessage(0);'),
        ('const said = new Promise(r => { w.onmessage = (ev) => r(ev.data);',
         'let tr; const times = new Promise(r => { tr = r; });\n  const said = new Promise(r => { w.onmessage = (ev) => ev.data.t ? tr(ev.data.t) : r(ev.data);'),
        ("  const message = await said;\n",
         '  const message = await said;\n  const tg = performance.timeOrigin + performance.now(); performance.mark("p-got");\n  let tread = 0;\n'),
        ("      result = classify(placeholder);\n",
         '      result = classify(placeholder);\n      if (!tread) { tread = performance.timeOrigin + performance.now(); performance.mark("p-read"); }\n'),
        ("  w.terminate();\n",
         '  if (message === "drawn") { const t = await times; rows.push({v: result, work: t[1] - t[0], commit: t[2] - t[1], got: tg - t[1], read: tread - t[1]}); }\n  w.terminate();\n'),
        ("const results = [];\n", "const rows = [];\nconst results = [];\n"),
        ("window.results = results;\n</script>",
         'window.rows = rows; window.results = results;\nfetch("/result", {method: "POST", body: JSON.stringify({results, rows, coi: crossOriginIsolated})})'
         '.then(() => { if (location.hash === "#prof") setTimeout(() => window.close(), 1000); });\n</script>'),
    )
    for old, new in edits:
        assert page.count(old) == 1, "page changed: %r" % old
        page = page.replace(old, new)
    return page


PAGE = marked(gate.PAGE)
posted: list = []
arrived = threading.Event()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()
        arrived.set()

    def log_message(self, *args):
        pass


def bare_profile(profile):
    prefs = dict(_retail_reference.PROFILE_PREFS)
    prefs["webgl.force-enabled"] = True
    Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()), encoding="utf-8")
    return dict(os.environ)


printed_prefs = []


def product_profile(binary, profile, seed):
    from invisible_core import prepare_session_geo
    from invisible_core.juggler.keyboard import KEYBOARD_LAYOUT_PREF
    from invisible_playwright import InvisiblePlaywright, _session
    from invisible_playwright._juggler.server import take_session_motion, write_user_js

    session = InvisiblePlaywright(seed=seed, headless=False, binary_path=binary)
    geo = prepare_session_geo(session._timezone, session._proxy, session._locale_requested, seed=session.seed,
                              udp_stun_servers=session._udp_stun_servers)
    _session.apply_session_geo(session, geo)
    prefs = session._build_prefs()
    env = session._build_env(prefs)
    written, _, _ = take_session_motion(prefs)
    written.pop(KEYBOARD_LAYOUT_PREF, None)
    written["webgl.force-enabled"] = True
    if not printed_prefs:
        printed_prefs.append(1)
        for k in sorted(written):
            if k.startswith(("gfx.", "webgl.", "dom.worker", "layers.", "widget.gl", "zoom.stealth.fpp")):
                print("product pref %s = %r" % (k, written[k]), flush=True)
    write_user_js(Path(profile), written, engine=binary)
    return env


def host_gl_copy(binary, dest):
    """A copy of the engine whose llvmpipe/libEGL and libGLESv2 are links to the host's: the product's own hooks load them."""
    shutil.copytree(Path(binary).parent, dest, symlinks=True)
    for name in ("libEGL.so.1", "libGLESv2.so.2"):
        target = Path("/usr/lib/x86_64-linux-gnu", name)
        assert target.exists(), "no host %s" % target
        link = Path(dest, "llvmpipe", name)
        assert link.exists(), "the engine has no %s" % link
        link.unlink()
        link.symlink_to(target)
    return str(Path(dest, Path(binary).name))


def mapped_gl(folder):
    """The GL libraries mapped by the processes of the browser in `folder`."""
    found = set()
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if not os.readlink(proc / "exe").startswith(str(folder)):
                continue
            for line in (proc / "maps").read_text().splitlines():
                path = line.split(None, 5)[-1]
                base = os.path.basename(path)
                if any(w in base for w in ("EGL", "GLES", "libGL", "gallium", "_dri", "vulkan")):
                    found.add(path.replace(str(folder), "<browser>"))
        except OSError:
            continue
    return sorted(found)


def kill_tree(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait(timeout=30)


def command_line_launch(binary, url, compose, want_maps):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        env = compose(profile)
        posted.clear()
        arrived.clear()
        process = subprocess.Popen([binary, "-no-remote", "-profile", profile, url], env=env, start_new_session=True)
        try:
            assert arrived.wait(120), "no result posted in 120 s (exit code %s)" % process.poll()
            if want_maps:
                print("maps %s: %s" % (want_maps, mapped_gl(Path(binary).resolve().parent)), flush=True)
        finally:
            kill_tree(process)
            time.sleep(1)
        return posted[0]


def full_launch(binary, url, seed, want_maps):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=seed, binary_path=binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(url)
        page.wait_for_function("window.results !== null", timeout=120000)
        result = {"results": page.evaluate("window.results"), "rows": page.evaluate("window.rows"), "coi": page.evaluate("crossOriginIsolated")}
        if want_maps:
            print("maps %s: %s" % (want_maps, mapped_gl(Path(binary).resolve().parent)), flush=True)
    return result


def quartiles(values):
    if len(values) < 2:
        return [round(v, 3) for v in values]
    return [round(v, 3) for v in statistics.quantiles(values, n=4, method="inclusive")]


def marker_table(path):
    """Per reading: the markers of every thread between the worker's post and its being past the commit."""
    profile = json.loads(Path(path).read_text(encoding="utf-8"))
    events = []

    def walk(process):
        start = process["meta"]["startTime"]
        for thread in process.get("threads", []):
            markers = thread.get("markers") or {}
            schema = markers.get("schema") or {}
            strings = thread.get("stringTable") or []
            for row in markers.get("data", []):
                label = strings[row[schema["name"]]]
                data = row[schema["data"]] if len(row) > schema["data"] else None
                if isinstance(data, dict):
                    for key in ("name", "messageType", "eventType"):
                        detail = data.get(key)
                        if isinstance(detail, int) and key == "name" and detail < len(strings):
                            detail = strings[detail]
                        if isinstance(detail, str):
                            label = "%s %s" % (label, detail)
                            break
                at = row[schema["startTime"]]
                if at is None:
                    at = row[schema["endTime"]]
                if at is None:
                    continue
                events.append((start + at, thread.get("name", "?"), label[:100]))
        for child in process.get("processes", []):
            walk(child)

    walk(profile)
    events.sort()
    out = []
    for i, (at, _, label) in enumerate(events):
        if not label.endswith(" w-posted"):
            continue
        end = next((e[0] for e in events[i:] if e[2].endswith(" w-committed")), None)
        if end is None:
            continue
        inside = [(e[1], e[2], e[0] - at) for e in events if at - 0.3 <= e[0] <= end and not e[2].startswith("UserTiming")]
        out.append({"span": end - at, "events": inside})
    return out


def profiled_launch(binary, url, compose):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as out:
        env = compose(profile)
        with open(Path(profile, "user.js"), "a", encoding="utf-8") as prefs:
            prefs.write('user_pref("dom.allow_scripts_to_close_windows", true);\n')
        dump = str(Path(out, "profile.json"))
        env.update(MOZ_PROFILER_STARTUP="1", MOZ_PROFILER_STARTUP_INTERVAL="1", MOZ_PROFILER_STARTUP_ENTRIES="8388608",
                   MOZ_PROFILER_STARTUP_FEATURES="js,ipcmessages", MOZ_PROFILER_STARTUP_FILTERS="GeckoMain,DOM Worker,Compositor,CanvasRender,Renderer",
                   MOZ_PROFILER_SHUTDOWN=dump)
        posted.clear()
        arrived.clear()
        process = subprocess.Popen([binary, "-no-remote", "-profile", profile, url + "#prof"], env=env, start_new_session=True)
        try:
            assert arrived.wait(120), "no result posted in 120 s (exit code %s)" % process.poll()
            try:
                process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                print("profiler: the browser did not quit by itself", flush=True)
        finally:
            if process.poll() is None:
                kill_tree(process)
        return marker_table(dump) if Path(dump).exists() else []


def main(argv) -> int:
    ours = os.path.realpath(argv[argv.index("--ff") + 1])
    retail = _retail_reference.retail_executable()
    from invisible_core._exit import UNMEASURED, Exit, Forms
    from invisible_core._geo import SessionGeo
    from invisible_core import decide_session_locale
    from invisible_playwright import _session
    from _socks_servers import EXIT

    geo = SessionGeo("America/New_York", Exit(EXIT, EXIT, None, None, None, forms=Forms(UNMEASURED, UNMEASURED, UNMEASURED), stable=None),
                     locale=decide_session_locale("en-US"))
    _session.session_geo = lambda *_a, **_k: geo

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    hostgl_dir = tempfile.mkdtemp(prefix="hostgl-")
    hostgl = host_gl_copy(ours, str(Path(hostgl_dir, "engine")))
    compose = {
        "retail": (retail, lambda seed: (lambda p: bare_profile(p))),
        "noauto": (ours, lambda seed: (lambda p: product_profile(ours, p, seed))),
        "hostgl": (hostgl, lambda seed: (lambda p: product_profile(hostgl, p, seed))),
        "bare": (ours, lambda seed: (lambda p: bare_profile(p))),
    }
    out = {arm: [] for arm in ARMS}
    errors = {arm: 0 for arm in ARMS}
    began = time.monotonic()
    for number in range(LAUNCHES):
        if time.monotonic() - began > 36 * 60:
            print("stopping at %d launches for the time budget" % number, flush=True)
            break
        order = ARMS[number % len(ARMS):] + ARMS[:number % len(ARMS)]
        for arm in order:
            want = arm if number == 0 else None
            try:
                if arm == "full":
                    got = full_launch(ours, url, number + 1, want)
                else:
                    binary, make = compose[arm]
                    got = command_line_launch(binary, url, make(number + 1), want)
            except Exception as error:
                errors[arm] += 1
                print("%s launch %d: FAILED %r" % (arm, number, error), flush=True)
                continue
            assert got["coi"], "not cross origin isolated"
            out[arm].append(got)
            print("launch %d %s: flipped %d of %d %s" % (number, arm, got["results"].count("flipped"), len(got["results"]),
                  "" if set(got["results"]) <= {"flipped", "upright"} else set(got["results"])), flush=True)

    base = [v for launch in out["retail"] for v in launch["results"]]
    for arm in ARMS:
        flat = [v for launch in out[arm] for v in launch["results"]]
        rows = [r for launch in out[arm] for r in launch["rows"]]
        a, n = flat.count("flipped"), len(flat)
        p = gate._fisher(a, n, base.count("flipped"), len(base)) if n and base else None
        print("== %s: launches %d errors %d, flipped %d of %d, against retail p=%s, per launch %s" % (
            arm, len(out[arm]), errors[arm], a, n, None if p is None else "%.3g" % p, [launch["results"].count("flipped") for launch in out[arm]]), flush=True)
        for key in ("work", "commit", "got", "read"):
            print("== %s %s q1 med q3 = %s | upright %s | flipped %s" % (
                arm, key, quartiles([r[key] for r in rows]), quartiles([r[key] for r in rows if r["v"] == "upright"]),
                quartiles([r[key] for r in rows if r["v"] == "flipped"])), flush=True)

    tables = {}
    for arm in ("retail", "noauto", "hostgl", "bare"):
        binary, make = compose[arm]
        readings = []
        for number in range(PROFILED):
            try:
                readings += profiled_launch(binary, url, make(number + 1))
            except Exception as error:
                print("profile %s: FAILED %r" % (arm, error), flush=True)
        tables[arm] = readings
        seen = {}
        for reading in readings:
            for thread, label, at in reading["events"]:
                seen.setdefault((thread, label), []).append(at)
        print("## profile %s: %d readings, post->past commit q = %s" % (arm, len(readings), quartiles([r["span"] for r in readings])), flush=True)
        for (thread, label), ats in sorted(seen.items(), key=lambda kv: -len(kv[1]))[:30]:
            print("## %s | %s | %s | count=%d median at=%.3f" % (arm, thread, label, len(ats), statistics.median(ats)), flush=True)

    server.shutdown()
    evidence = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir()), "invpw-evidence")
    evidence.mkdir(parents=True, exist_ok=True)
    Path(evidence, "f183-arms.json").write_text(json.dumps({"arms": out, "profiles": tables}), encoding="utf-8")
    shutil.rmtree(hostgl_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
