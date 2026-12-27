"""Probe (branch only, never merged): the frame of another site on each arm, one browser at a time.

    python probe/frame/run.py <out folder>      with FF=<engine executable>, MACHINE, BLOCKS (3), SAMPLES (10), INVPW_RETAIL_FIREFOX

A page of 127.0.0.1 inserts a frame of a site it has not seen (127.0.x.y, a new content process), then a second frame of that same site (the process is there), and times
both: the message the frame sends at its first script, its load, and what the frame read of itself. The arms take turns in blocks, each block a browser of its own, in an order
that rotates with the block and the machine.
"""
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ARMS = ["a", "a2", "nf", "nw", "e", "ei"]
SEGMENTS = ["importMs", "init", "tree", "shared", "chan", "agent", "created", "cleared", "scripts", "mainGlobal", "mainContext", "sandboxGlobal", "sandboxContext", "sandboxN", "dbg", "ageAtInit"]
SETTLE_MS, GAP_MS = 10000, 3000

CHILD = """<!doctype html><meta charset="utf-8"><script>
const tag = new URLSearchParams(location.search).get('t');
const born = performance.timeOrigin + performance.now();
parent.postMessage({kind: 'born', born}, '*');
addEventListener('load', () => setTimeout(() => {
  const n = performance.getEntriesByType('navigation')[0];
  parent.postMessage({kind: 'load', actor: window.__probeT || null, origin: performance.timeOrigin, born,
                      respStart: n.responseStart, respEnd: n.responseEnd, dcl: n.domContentLoadedEventEnd, loaded: n.loadEventEnd}, '*');
}, 0));
</script><p>frame</p>
"""

PARENT = """<!doctype html><meta charset="utf-8"><title>parent</title><p>parent</p><script>
const q = new URLSearchParams(location.search);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const now = () => performance.timeOrigin + performance.now();
function frame(url) {
  return new Promise(resolve => {
    const el = document.createElement('iframe');
    const got = {};
    let t0 = 0;
    const late = setTimeout(() => end({error: 'no answer in 20 s', got}), 20000);
    const end = value => { clearTimeout(late); removeEventListener('message', heard); resolve({el, got: value}); };
    const done = () => { if (got.born !== undefined && got.load !== undefined && got.child) end(got); };
    const heard = e => {
      if (e.source !== el.contentWindow) return;
      if (e.data.kind === 'born') { got.born = now() - t0; got.bornAbs = e.data.born - t0; }
      else got.child = e.data;
      done();
    };
    addEventListener('message', heard);
    el.onload = () => { got.load = now() - t0; done(); };
    el.src = url;
    t0 = now();
    document.body.appendChild(el);
  });
}
addEventListener('load', async () => {
  const out = [], n = +q.get('n'), first = +q.get('first');
  window.seen = out;
  await sleep(+q.get('settle'));
  for (let i = 0; i < n; i++) {
    const k = first + i;
    const url = 'http://127.0.' + (1 + Math.floor(k / 200)) + '.' + (2 + k % 200) + ':' + location.port + '/child?k=' + k + '&t=';
    const cold = await frame(url + 'cold');
    await sleep(300);
    const warm = await frame(url + 'warm');
    out.push({k, cold: cold.got, warm: warm.got});
    cold.el.remove();
    warm.el.remove();
    await sleep(+q.get('gap'));
  }
  window.result = out;
});
</script>
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        body = {"/parent": PARENT, "/child": CHILD}.get(path, "").encode("utf-8")
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def numbers(records, pick):
    values = [v for v in (pick(r) for r in records) if isinstance(v, (int, float))]
    return ("%.1f (n %d)" % (statistics.median(values), len(values))) if values else "-"


def main(out_dir):
    import copies

    ff, machine = os.environ["FF"], int(os.environ.get("MACHINE", "1"))
    blocks, n = int(os.environ.get("BLOCKS", "3")), int(os.environ.get("SAMPLES", "10"))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    root = tempfile.mkdtemp(prefix="invpw-frame-", dir=os.environ.get("RUNNER_TEMP"))
    binaries = {name: copies.copy(ff, os.path.join(root, name), name) for name in ("nf", "nw", "ei")}

    server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    failed, kept = [], []
    with open(out_dir / "samples.jsonl", "w", encoding="utf-8") as out:
        for block in range(blocks):
            turn = (block * 3 + machine) % len(ARMS)
            for name in ARMS[turn:] + ARMS[:turn]:
                url = "http://127.0.0.1:%d/parent?n=%d&first=%d&settle=%d&gap=%d" % (port, n, block * n, SETTLE_MS, GAP_MS)
                got = None
                try:
                    run = subprocess.run([sys.executable, "-u", str(HERE / "one.py"), name, binaries.get(name, ff), str(out_dir / "log" / ("%s-%d" % (name, block))), url],
                                         stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=600)
                    lines = [line for line in run.stdout.splitlines() if line.startswith("ARM ")]
                    if run.returncode == 0 and lines:
                        got = json.loads(lines[-1][4:])
                    else:
                        print("ARM FAILED %s block %d: rc %s %s" % (name, block, run.returncode, run.stdout[-1500:]), flush=True)
                except subprocess.TimeoutExpired:
                    print("ARM FAILED %s block %d: no end in 600 s" % (name, block), flush=True)
                if got is None:
                    failed.append("%s-%d" % (name, block))
                    continue
                record = dict(got, arm=name, block=block, machine=machine)
                if got["inner"] != [1920, 947]:
                    print("ARM INNER MISMATCH %s block %d: %s asked %s" % (name, block, got["inner"], got.get("asked")), flush=True)
                    failed.append("%s-%d-inner" % (name, block))
                out.write(json.dumps(record) + "\n")
                out.flush()
                kept.append(record)
                log = got["log"]
                print("%-3s block %d inner %s: cold born %s load %s | warm born %s load %s | adopted %d (still launching %d), use %d (still %d), reused %d, idle wait %s" % (
                    name, block, got["inner"], numbers(got["samples"], lambda s: s["cold"].get("born")), numbers(got["samples"], lambda s: s["cold"].get("load")),
                    numbers(got["samples"], lambda s: s["warm"].get("born")), numbers(got["samples"], lambda s: s["warm"].get("load")),
                    log["adopted"], log["adopted_launching"], log["use"], log["use_launching"], log["reused_site"],
                    ("%.1f" % statistics.median(log["idle_waits_ms"])) if log["idle_waits_ms"] else "-"), flush=True)
    for name in ARMS:
        samples = [s for r in kept if r["arm"] == name for s in r["samples"]]
        if not samples:
            continue
        print("TOTAL %-3s cold born %s load %s | warm born %s load %s" % (
            name, numbers(samples, lambda s: s["cold"].get("born")), numbers(samples, lambda s: s["cold"].get("load")),
            numbers(samples, lambda s: s["warm"].get("born")), numbers(samples, lambda s: s["warm"].get("load"))), flush=True)
        for which in ("cold", "warm"):
            probes = [json.loads(s[which]["child"]["actor"]) for s in samples if s[which].get("child", {}).get("actor")]
            if probes:
                print("SEG %-3s %-4s n %d %s" % (name, which, len(probes), " ".join(
                    "%s=%.2f" % (key, statistics.median([p.get(key, 0) or 0 for p in probes])) for key in SEGMENTS)), flush=True)
    server.shutdown()
    if failed:
        raise SystemExit("FAIL browsers that did not end: %s" % failed)


if __name__ == "__main__":
    main(sys.argv[1])
