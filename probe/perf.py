"""F386 probe (never merged): what reading `.shadowRoot` costs in the isolated world, before and after.

base = D4b as built (today), new = the new FrameTree.js (a chrome call per element with no root),
list = a prototype that asks chrome once per synchronous run for the roots of the document.
"""
import json
import os
import pathlib
import shutil
import statistics
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from shadow_probe import BASE_SHA, read_jar  # noqa: F401  (same folder)

import hashlib
import zipfile

ARMS = {"fn": "FrameTree.fn.js"}


def patch(engine_dir, source):
    new = (pathlib.Path(__file__).parent / source).read_text(encoding="utf-8").replace("\r\n", "\n")
    done = 0
    ff = pathlib.Path(engine_dir)
    for jar in [ff / "omni.ja", ff / "browser" / "omni.ja"]:
        entries = read_jar(jar)
        hit = False
        for entry in [e for e in entries if "juggler" in e and e.rsplit("/", 1)[-1] == "FrameTree.js"]:
            text = entries[entry].decode("utf-8").replace("\r\n", "\n")
            assert hashlib.sha256(text.encode("utf-8")).hexdigest() == BASE_SHA, "not the base FrameTree.js"
            entries[entry] = new.encode("utf-8")
            done += 1
            hit = True
        if hit:
            with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
                for entry, body in entries.items():
                    if not (entry.startswith("jsloader/") and "juggler" in entry):
                        out.writestr(entry, body)
    assert done == 1


HEAD = ("<!doctype html><meta charset=utf-8><head><script>document.documentElement.setAttribute('data-born',"
        "performance.now() - performance.getEntriesByType('navigation')[0].responseEnd);"
        "const names = Object.getOwnPropertyNames(window); let h = 2166136261;"
        "for (const c of names.join()) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0;"
        "document.documentElement.setAttribute('data-w', names.length + ' ' + names.indexOf('Element') + ' ' +"
        "names.indexOf('Location') + ' ' + h)</script></head>")
BIG = """<body><script>
for (let i = 0; i < N; i++) document.body.appendChild(document.createElement('div')).textContent = 'x';
const hosts = document.querySelectorAll('div');
for (let i = 0; i < R; i++) hosts[i].attachShadow({mode: 'closed'}).innerHTML = '<slot></slot>';
document.body.appendChild(document.createElement('button')).textContent = 'go';
(() => {
  let last = 0, max = 0;
  const tick = t => { if (last) max = Math.max(max, t - last); last = t; requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  document.addEventListener('p-reset', () => { max = 0; last = 0; });
  document.addEventListener('p-read', () => document.documentElement.setAttribute('data-gap', max));
})();
</script>"""

WALK = """(() => {
  const els = document.querySelectorAll('*');
  const times = [];
  let k = 0;
  for (let pass = 0; pass < 7; pass++) {
    const t0 = performance.now();
    for (let i = 0; i < els.length; i++) if (els[i].shadowRoot) k++;
    times.push(performance.now() - t0);
  }
  return JSON.stringify({n: els.length, k, times});
})()"""


WALK_FN = WALK.replace("const t0 = performance.now();",
                       "const t0 = performance.now();\n    const closed = closedShadowRoots();").replace(
    "if (els[i].shadowRoot) k++;", "if (els[i].shadowRoot || (closed.size && closed.get(els[i]))) k++;")


class Pages(BaseHTTPRequestHandler):
    def do_GET(self):
        path, _, query = self.path.partition("?")
        params = dict(pair.split("=") for pair in query.split("&") if pair)
        html = HEAD + (BIG.replace("N;", "%s;" % params["n"]).replace("R;", "%s;" % params.get("r", "0"))
                        if path == "/p" else "<body>x")
        data = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def run(part, arm, binary, out_file):
    from invisible_playwright import InvisiblePlaywright

    server = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    out = {}

    def say(name, value):
        out[name] = value
        print("%s %s = %s" % (arm, name, value), flush=True)

    with InvisiblePlaywright(seed=42, binary_path=binary, humanize=False, headless=True) as browser:
        page = browser.new_page()
        client = page._impl_obj._connection._transport._server

        def world(expression):
            dispatcher = client._objects[page.main_frame._impl_obj._guid]
            return dispatcher.page.injected.evaluate(dispatcher.frame_id, expression)

        def send(event):
            page.evaluate("name => { document.dispatchEvent(new Event(name)); }", event)

        if part == "a":
            for n, roots in ((10000, 0), (10000, 100), (50000, 0)):
                page.goto(base + "/p?n=%d&r=%d" % (n, roots))
                time.sleep(1)
                got = json.loads(world(WALK_FN if arm == "fn" else WALK))
                times = got["times"]
                say("a_%d_r%d" % (n, roots), {"elements": got["n"], "found": got["k"] // 7,
                                              "first_ms": round(times[0], 2),
                                              "median_rest_ms": round(statistics.median(times[1:]), 2)})
            # does the list itself answer, host by host, with the Xray identity of the walker?
            page.goto(base + "/p?n=1000&r=100")
            time.sleep(1)
            say("map", world("(() => { const m = closedShadowRoots(); const hosts = Array.from(document.querySelectorAll('div'))"
                             ".slice(0, 100); return [m.size, hosts.filter(h => m.get(h) && m.get(h).host === h).length,"
                             " hosts.filter(h => m.get(h) && m.get(h).mode === 'closed').length,"
                             " openOrClosedShadowRoot(hosts[0]) === m.get(hosts[0])].join(' '); })()"))
            page.goto(base + "/born")
            say("window_names", page.evaluate("() => document.documentElement.getAttribute('data-w')"))
        else:
            for n in (10000, 50000):
                page.goto(base + "/p?n=%d" % n)
                time.sleep(1)
                for what, action in (("count", lambda: page.locator("button").count()),
                                     ("click", lambda: page.locator("button").click())):
                    spent, gaps = [], []
                    for _ in range(5):
                        send("p-reset")
                        time.sleep(0.3)
                        t0 = time.perf_counter()
                        action()
                        spent.append((time.perf_counter() - t0) * 1000)
                        time.sleep(0.2)
                        send("p-read")
                        gaps.append(float(page.evaluate("() => document.documentElement.getAttribute('data-gap')")))
                    say("b_%s_%d" % (what, n), {"ms": round(statistics.median(spent), 1),
                                                "raf_gap_ms": round(statistics.median(gaps), 1)})
            born = []
            for i in range(40):
                page.goto(base + "/born?i=%d" % i)
                born.append(float(page.evaluate("() => document.documentElement.getAttribute('data-born')")))
            born = sorted(born[5:])
            say("c_born", {"median_ms": round(statistics.median(born), 3), "p25": born[len(born) // 4],
                           "p75": born[3 * len(born) // 4]})
    server.shutdown()
    pathlib.Path(out_file).write_text(json.dumps(out))


def drive(part):
    ff = os.environ["FF"]
    work = pathlib.Path(os.environ["RUNNER_TEMP"]) / "f386-perf"
    work.mkdir(parents=True, exist_ok=True)
    binaries = {}
    for arm, source in ARMS.items():
        folder = work / ("ff-" + arm)
        shutil.copytree(os.path.dirname(ff), folder, symlinks=True)
        if source:
            patch(folder, source)
        binaries[arm] = str(folder / os.path.basename(ff))
    lines = []
    for round_ in (1, 2):
        for arm in ARMS:
            out = work / ("%s-%s-%d.json" % (part, arm, round_))
            env = dict(os.environ, INVPW_BINARY_PATH=binaries[arm])
            try:
                subprocess.run([sys.executable, "-u", __file__, "run", part, arm, binaries[arm], str(out)],
                               env=env, timeout=150, check=True)
                for name, value in json.loads(out.read_text()).items():
                    lines.append("%s r%d %s %s %s" % (sys.platform, round_, arm, name, json.dumps(value)))
            except Exception as error:  # a probe: a failed arm is a reading
                lines.append("%s r%d %s FAILED %s" % (sys.platform, round_, arm, type(error).__name__))
    print("\n".join("READING " + line for line in lines), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(*sys.argv[2:6])
    else:
        drive(sys.argv[2])
