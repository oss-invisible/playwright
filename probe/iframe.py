"""F290: how long after the message of a cross-site iframe's inline script its `load` comes in the parent, ours and retail."""
import json, os, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

N = 200
TOP = """<!doctype html><body><script>
const q = new URLSearchParams(location.search), N = +q.get('n'), cold = q.get('cold') === '1', out = [];
const site = (k) => cold ? '127.0.' + (1 + Math.floor(k / 250)) + '.' + (1 + k % 250) : '127.0.0.1';
function frame(src) { const f = document.createElement('iframe'); f.src = src; return f; }
function trial(k) {
  return new Promise((res) => {
    const f = frame('http://' + site(k) + ':' + location.port + '/child'), v = {};
    let msg = null, load = null, seq = 0, start = performance.now();
    const t = setTimeout(() => done(), 15000);
    function done() { clearTimeout(t); removeEventListener('message', on); f.remove(); res(v); }
    function both() {
      if (msg && load && v.re !== undefined) { v.diff = load.t - msg.t; v.early = msg.seq < load.seq; v.tmsg = msg.t - start; v.tload = load.t - start; done(); }
    }
    function on(e) {
      if (e.source !== f.contentWindow) return;
      if (e.data.k === 'msg') msg = {t: performance.now(), seq: ++seq}; else Object.assign(v, e.data);
      both();
    }
    addEventListener('message', on);
    f.onload = () => { load = {t: performance.now(), seq: ++seq}; both(); };
    document.body.appendChild(f);
  });
}
onload = async () => {
  if (!cold) await new Promise((r) => { const k = frame('http://127.0.0.1:' + location.port + '/keeper'); k.onload = r; document.body.appendChild(k); });
  for (let i = 0; i < N; i++) out.push(await trial(i));
  await fetch('/report', {method: 'POST', body: JSON.stringify(out)});
};
</script>"""
CHILD = """<!doctype html><script>
const run = performance.now();
parent.postMessage({k: 'msg'}, '*');
addEventListener('load', () => setTimeout(() => {
  const n = performance.getEntriesByType('navigation')[0];
  parent.postMessage({k: 'nav', run, re: n.responseEnd, dcl: n.domContentLoadedEventEnd, le: n.loadEventEnd}, '*');
}, 0));
</script>"""
got, result = threading.Event(), {}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        self.send({"/top": TOP, "/child": CHILD}.get(path, "<!doctype html>").encode())

    def do_POST(self):
        result["out"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send(b"")
        got.set()


def wait(url, go):
    got.clear()
    result.clear()
    go(url)
    got.wait(240)
    return result.get("out", [])


def main():
    sys.path[:0] = ["tests", "scripts"]
    engine, retail, out = sys.argv[1], sys.argv[2], sys.argv[3]
    shard = int(os.environ.get("SHARD", "0"))
    server = ThreadingHTTPServer(("0.0.0.0", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    seal = os.path.join(tempfile.mkdtemp(), "ours.seal.json")
    subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", engine, "--tag", os.environ["SEAL_TAG"], "-o", seal],
                   check=True, env={**os.environ, "INVISIBLE_CORE_AUTOFIX": "off", "INVISIBLE_CORE_PIN": "allow"})
    os.environ["INVISIBLE_SEAL_FILE"] = seal
    arms = [(side, cold) for side in ("ours", "retail") for cold in (0, 1)]
    with open(out, "w") as log:
        for arm in arms[shard % 4:] + arms[:shard % 4]:
            side, cold = arm
            url = "http://localhost:%d/top?n=%d&cold=%d" % (port, N, cold)
            rows, err = [], ""
            try:
                if side == "ours":
                    from invisible_playwright import InvisiblePlaywright
                    with InvisiblePlaywright(seed=7, binary_path=engine, headless=True, humanize=False, show_cursor=False,
                                             profile_dir=tempfile.mkdtemp(), locale="en-US", timezone="America/Los_Angeles") as context:
                        page = context.new_page()
                        rows = wait(url, lambda u: page.goto(u, wait_until="commit", timeout=30000))
                else:
                    import _retail_reference as reference
                    with reference.RetailSession(retail, 1.0) as session:
                        rows = wait(url, lambda u: session.call("content", "WebDriver:Navigate", {"url": u}))
            except Exception as e:
                err = "%s %s" % (type(e).__name__, str(e)[:300])
            log.write(json.dumps({"shard": shard, "side": side, "cold": cold, "err": err, "out": rows}) + "\n")
            log.flush()
            full = [r for r in rows if "diff" in r]
            print(side, "cold" if cold else "warm", len(full), "early", sum(r["early"] for r in full),
                  "median", sorted(r["diff"] for r in full)[len(full) // 2] if full else None, err, flush=True)


main()
