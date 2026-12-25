"""F413 probe (round 5: tabs or same tab, new or used process, during load or after it): latency of a dedicated worker and the spin loop of the WPT test, arm by arm, on one machine."""
import json, os, random, shutil, subprocess, sys, tempfile, threading, time, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOP = """<!doctype html><script>
const q = new URLSearchParams(location.search), N = +q.get('n'), out = [];
const D = [0, 0.5, 1, 2, 5, 10, 20, 50];
function trial(mode, d) {
  return new Promise(res => {
    const f = document.createElement('iframe');
    const t = setTimeout(() => done({mode, d, lost: true}), 8000);
    function done(v) { clearTimeout(t); removeEventListener('message', on); f.remove(); res(v); }
    function on(e) { if (e.source === f.contentWindow) done(e.data); }
    addEventListener('message', on);
    f.src = '/trial?mode=' + mode + '&d=' + d;
    document.body.appendChild(f);
  });
}
onload = async () => {
  for (let i = 0; i < N; i++) {
    out.push(await trial('a', 0));
    out.push(await trial('b', 0));
    out.push(await trial('c', D[i % D.length]));
    if (i % 10 === 0) out.push(await trial('n', 0));
  }
  await fetch('/report', {method: 'POST', body: JSON.stringify({isolated: crossOriginIsolated,
    cores: navigator.hardwareConcurrency, out})});
};
</script><body></body>"""

NAV = """<!doctype html><script>
const q = new URLSearchParams(location.search), i = +q.get('i'), N = +q.get('n'), alt = +q.get('alt');
const mode = i % 2 ? 'b' : 'a';
let born, worker;
async function next(v) {
  await fetch('/row', {method: 'POST', body: JSON.stringify(v)});
  if (i + 1 >= N) { await fetch('/report', {method: 'POST', body: '{}'}); return; }
  const host = alt ? (location.hostname === 'localhost' ? '127.0.0.1' : 'localhost') : location.hostname;
  location.replace('http://' + host + ':' + location.port + '/nav?i=' + (i + 1) + '&n=' + N + '&alt=' + alt);
}
function start() {
  born = performance.now();
  worker = new Worker('/worker.js');
  worker.onmessage = () => {
  const ready = performance.now() - born;
  const sab = new Uint8Array(new SharedArrayBuffer(16));
  const t0 = performance.now();
  worker.postMessage({sab, d: 0});
  if (mode === 'a') {
    const end = t0 + 2000;
    while (Atomics.load(sab, 0) != 1 && performance.now() < end);
    next({mode: 'a' + alt, d: 0, ready, ms: performance.now() - t0});
  } else {
    const end = performance.now() + 200;
    while (sab[0] != 1 && performance.now() < end);
    const ms = performance.now() - t0;
    next({mode: 'b' + alt, d: 0, ready, ms, hung: ms >= 199});
  }
};
  worker.postMessage('init');
}
if (+q.get('late')) addEventListener('load', () => setTimeout(start, 500)); else start();
</script>"""

TRIAL = """<!doctype html><script>
const q = new URLSearchParams(location.search), mode = q.get('mode'), d = +q.get('d');
const born = performance.now();
const worker = new Worker('/worker.js');
worker.onmessage = () => {
  const ready = performance.now() - born;
  const sab = new Uint8Array(new SharedArrayBuffer(16));
  const msg = {sab, d};
  const t0 = performance.now();
  worker.postMessage(msg);
  if (mode === 'a') {
    const end = t0 + 2000;
    while (Atomics.load(sab, 0) != 1 && performance.now() < end);
    parent.postMessage({mode, d, ready, ms: performance.now() - t0, hung: Atomics.load(sab, 0) != 1}, '*');
  } else if (mode === 'n') {
    let n = 0; const end = performance.now() + 50;
    while (performance.now() < end) n++;
    parent.postMessage({mode, d, ready, n}, '*');
  } else {
    const end = performance.now() + 200;
    while (sab[0] != 1 && performance.now() < end);
    const ms = performance.now() - t0;
    parent.postMessage({mode, d, ready, ms, hung: ms >= 199, seen: Atomics.load(sab, 0)}, '*');
  }
};
worker.postMessage('init');
</script>"""

WORKER = """const gate = new Int32Array(new SharedArrayBuffer(4));
if (self.location.search) console.log('hello');
onmessage = e => {
  if (e.data === 'init') { postMessage(0); return; }
  if (e.data.d > 0) Atomics.wait(gate, 0, 0, e.data.d);
  Atomics.store(e.data.sab, 0, 1);
};"""

got, result = threading.Event(), {}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, kind):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/nav"):
            self.reply(NAV, "text/html")
        elif self.path.startswith("/trial"):
            self.reply(TRIAL, "text/html")
        elif self.path.startswith("/worker.js"):
            self.reply(WORKER, "text/javascript")
        else:
            self.reply(TOP, "text/html")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.reply("ok", "text/plain")
        if self.path == "/row":
            result.setdefault("out", []).append(body)
            return
        result.update(body)
        got.set()


JUG = {
    "noinit": {"FrameTree.js": [
        ("workerDebugger.initialize('resource://gre/modules/juggler/content/WorkerMain.js');", ""),
        ("sendMessage: obj => workerDebugger.postMessage(JSON.stringify(obj)),", "sendMessage: obj => {},")]},
    "nomaindbg": {"WorkerMain.js": [
        ("const dbg = new Debugger(global);", "runtime.createExecutionContext(null, global, {}); return;\n  const dbg = null;")]},
    "noaddrt": {"Runtime.js": [
        ("this._debuggee = runtime._debugger.addDebuggee(contextGlobal);",
         "this._debuggee = runtime._isWorker ? null : runtime._debugger.addDebuggee(contextGlobal);"),
        ("this._debugger.stealthMode = true;", "this._debugger.stealthMode = true; this._isWorker = isWorker;")]},
}
JUG["nodbg"] = {**JUG["nomaindbg"], **JUG["noaddrt"]}


def variant(src, dst, edits):
    """A copy of the engine whose omni.ja has the edited Juggler JavaScript."""
    shutil.copytree(src, dst, symlinks=True)
    omni, tree = os.path.join(dst, "omni.ja"), tempfile.mkdtemp()
    rc = subprocess.run(["unzip", "-q", "-o", omni, "-d", tree], capture_output=True).returncode
    assert rc <= 2, ("unzip", rc)
    for name, pairs in edits.items():
        hits = [os.path.join(r, name) for r, _, fs in os.walk(tree) if name in fs and "juggler" in r]
        assert len(hits) == 1, (name, hits)
        text = open(hits[0], encoding="utf-8").read()
        for old, new in pairs:
            assert text.count(old) == 1, (name, old, text.count(old))
            text = text.replace(old, new)
        open(hits[0], "w", encoding="utf-8").write(text)
    os.remove(omni)
    with zipfile.ZipFile(omni, "w", zipfile.ZIP_STORED) as z:
        for r, _, fs in os.walk(tree):
            for f in fs:
                z.write(os.path.join(r, f), os.path.relpath(os.path.join(r, f), tree))
    shutil.rmtree(tree)


def run_raw(exe, url):
    profile = tempfile.mkdtemp()
    open(os.path.join(profile, "user.js"), "w").write("".join(
        'user_pref("%s", %s);\n' % p for p in [
            ("browser.shell.checkDefaultBrowser", "false"),
            ("browser.startup.homepage_override.mstone", '"ignore"'),
            ("datareporting.policy.dataSubmissionEnabled", "false"),
            ("trr.mode", "5"), ("network.trr.mode", "5")]))
    p = subprocess.Popen([exe, "--no-remote", "--new-instance", "--profile", profile, url],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    ok = got.wait(240)
    os.killpg(p.pid, 9)
    p.wait()
    shutil.rmtree(profile, ignore_errors=True)
    return ok


def url_of(port, k, fresh, late):
    # a host of its own for a trial is a site of its own, so a process that has no other document; 127.0.0.1 is the used one
    host = "127.0.%d.%d" % (1 + k // 200, 2 + k % 200) if fresh else "127.0.0.1"
    return "http://%s:%d/nav?i=%d&n=%d&alt=0&late=%d" % (host, port, k % 2, k % 2 + 1, late)


def cells(go, port, first, n):
    """For each trial one document opened by the client, the four cells taken in turn."""
    out = {}
    k = first
    for _ in range(n):
        for fresh in (0, 1):
            for late in (0, 1):
                got.clear()
                result.clear()
                k += 1
                go(url_of(port, k, fresh, late))
                got.wait(20)
                out.setdefault("%s/%s" % ("new" if fresh else "used", "late" if late else "loading"), []).extend(result.get("out", []) or [{"lost": True}])
    return out


def run_ours(exe, seal, port, first, n, tabs):
    os.environ["INVISIBLE_SEAL_FILE"] = seal
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=7, binary_path=exe, headless=True, humanize=False, show_cursor=False,
                             profile_dir=tempfile.mkdtemp(), locale="en-US", timezone="America/Los_Angeles") as context:
        current = [context.pages[0] if context.pages else context.new_page()]

        def go(u):
            if tabs:
                context.clear_cookies()
                page = context.new_page()
                current[0].close()
                current[0] = page
            current[0].goto(u, wait_until="commit", timeout=30000)

        return cells(go, port, first, n)


def run_retail(exe, port, first, n, tabs):
    import _retail_reference as reference
    with reference.RetailSession(exe, 1.0) as session:
        def go(u):
            if tabs:
                tab = session.call("content", "WebDriver:NewWindow", {"type": "tab", "focus": True})["handle"]
                session.call("content", "WebDriver:CloseWindow", {})
                session.call("content", "WebDriver:SwitchToWindow", {"handle": tab, "focus": True})
            session.call("content", "WebDriver:Navigate", {"url": u})

        return cells(go, port, first, n)


def main():
    sys.path[:0] = ["tests", "scripts"]
    engine, retail, out = sys.argv[1], sys.argv[2], sys.argv[3]
    shard = int(os.environ.get("SHARD", "0"))
    server = ThreadingHTTPServer(("0.0.0.0", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    seal = os.path.join(tempfile.mkdtemp(), "ours.seal.json")
    subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", engine,
                    "--tag", os.environ["SEAL_TAG"], "-o", seal], check=True,
                   env={**os.environ, "INVISIBLE_CORE_AUTOFIX": "off", "INVISIBLE_CORE_PIN": "allow"})
    arms = ["retail_tabs", "ours_tabs", "retail_same", "ours_same"]
    with open(out, "w") as log:
        for block in range(3):
            order = arms[(shard + block) % 4:] + arms[:(shard + block) % 4]
            for arm in order:
                err, found = "", {}
                try:
                    tabs = arm.endswith("tabs")
                    if arm.startswith("retail"):
                        found = run_retail(retail, port, block * 1000, 10, tabs)
                    else:
                        found = run_ours(engine, seal, port, block * 1000, 10, tabs)
                except Exception as e:
                    err = "%s %s" % (type(e).__name__, str(e)[:300])
                for cell, rows in (found or {"-": []}).items():
                    row = {"shard": shard, "block": block, "arm": "%s %s" % (arm, cell), "err": err, "out": rows}
                    log.write(json.dumps(row) + "\n")
                    print(summary([row]), flush=True)
                log.flush()


def pct(v, p):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p * len(v)))], 3) if v else None


def summary(rows):
    lines = []
    for arm in sorted({r["arm"] for r in rows}):
        t = [x for r in rows if r["arm"] == arm for x in r.get("out", [])]
        errs = [r["err"] for r in rows if r["arm"] == arm and r["err"]]
        a = [x for x in t if x.get("mode", "")[:1] == "a"]
        b = [x for x in t if x.get("mode", "")[:1] == "b"]
        lat, ready = [x["ms"] for x in a], [x["ready"] for x in a + b]
        lines.append("%-26s a n=%d med=%s p90=%s >0.3ms=%d ready=%s | b hung=%d/%d | lost=%d %s" % (
            arm, len(a), pct(lat, .5), pct(lat, .9), sum(v > .3 for v in lat), pct(ready, .5),
            sum(x["hung"] for x in b), len(b), sum(bool(x.get("lost")) for x in t), errs[:1] if errs else ""))
    return "\n".join(lines)


if __name__ == "__main__":
    main()
