"""F183 measurement: the same page read by browsers started with no automation channel, which post their counts to a local server.

Three arms, 6 launches of 12 readings each: retail Firefox, our engine on the same bare profile, our engine with the prefs and environment a product session composes.
The page is the one of the F125 e2e; after a flipped reading it also measures how long the placeholder takes to turn upright.
"""
from __future__ import annotations

import functools
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import _retail_reference  # noqa: E402
import test_a_webgl_canvas_drawn_in_a_worker_is_not_read_upside_down_e2e as f125  # noqa: E402

LAUNCHES = f125.LAUNCHES
PAGE = f125.PAGE.replace('''      result = classify(placeholder);
      if (result !== "empty" || performance.now() - t0 >= 8000) break;
      await sleep(100);
    }''', '''      result = classify(placeholder);
      if (result !== "empty" || performance.now() - t0 >= 8000) break;
      await sleep(100);
    }
    if (result === "flipped") {
      const t1 = performance.now();
      while (classify(placeholder) !== "upright" && performance.now() - t1 < 8000) await sleep(1);
      waits.push(Math.round((performance.now() - t1) * 10) / 10);
    }''').replace('window.results = results;', 'window.results = results;\nfetch("/result", {method: "POST", body: JSON.stringify({results, waits})});').replace(
    'const results = [];\ntry', 'const results = [];\ntry').replace('const sleep = ', 'const waits = [];\nconst sleep = ')
assert "waits.push" in PAGE and "/result" in PAGE and "const waits" in PAGE

posted: list = []
arrived = threading.Event()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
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


def product_profile(binary, profile, seed):
    """The profile and environment of a product session, composed with no browser started."""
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
    write_user_js(Path(profile), written, engine=binary)
    return env


def kill_tree(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=30)


def one_launch(binary, url, compose):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        env = compose(profile)
        posted.clear()
        arrived.clear()
        process = subprocess.Popen([binary, "-no-remote", "-profile", profile, url], env=env, start_new_session=os.name != "nt")
        try:
            assert arrived.wait(200), "no result posted in 200 s (exit code %s)" % process.poll()
        finally:
            kill_tree(process)
            time.sleep(2)
        return posted[0]


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    ours = os.environ["INVPW_BINARY_PATH"]
    retail = _retail_reference.retail_executable()
    arms = {
        "retail": (retail, lambda profile, seed: bare_profile(profile)),
        "ours-bare": (ours, lambda profile, seed: bare_profile(profile)),
        "ours-product-prefs": (ours, lambda profile, seed: product_profile(ours, profile, seed)),
    }
    out, failed = {}, []
    for name, (binary, compose) in arms.items():
        try:
            launches = [one_launch(binary, url, functools.partial(compose, seed=seed)) for seed in range(1, LAUNCHES + 1)]
        except Exception as error:  # the other arms are still measured; the job ends red
            failed.append(name)
            print("%s: FAILED %r" % (name, error), flush=True)
            continue
        flat = [value for launch in launches for value in launch["results"]]
        waits = sorted(wait for launch in launches for wait in launch["waits"])
        print("%s: %d readings %s, per launch flipped %s, ms to upright min/median/max %s" % (
            name, len(flat), {value: flat.count(value) for value in sorted(set(flat))},
            [launch["results"].count("flipped") for launch in launches],
            (waits[0], waits[len(waits) // 2], waits[-1]) if waits else None), flush=True)
        out[name] = launches
    server.shutdown()
    Path(os.environ.get("F125_EVIDENCE", "f183.json")).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
