"""TEMPORARY probe, never merged: the order of the times of H.264 frames on Windows, stock Firefox against ours, with and without load."""
import collections, http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time

STREAMS = json.load(open("tests/data/webcodecs_h264_times.json", encoding="utf-8"))
ROUNDS = {s["name"]: (200 if s["name"] == "base" else 50) for s in STREAMS}

PAGE = """<!doctype html><title>probe</title><script>
const one = async (stream) => {
  const times = [], errors = [];
  const decoder = new VideoDecoder({output: f => { times.push(f.timestamp / 1000); f.close(); }, error: e => errors.push(String(e))});
  const bytes = atob(stream.chunks[0].data);
  const sps = bytes.indexOf('\\x00\\x00\\x01\\x67') + 4;
  const hex = at => bytes.charCodeAt(at).toString(16).padStart(2, '0');
  decoder.configure({codec: 'avc1.' + hex(sps) + hex(sps + 1) + hex(sps + 2)});
  stream.chunks.forEach((c, i) => decoder.decode(new EncodedVideoChunk({
    type: c.key ? 'key' : 'delta', timestamp: (1000 - i) * 1000, data: Uint8Array.from(atob(c.data), x => x.charCodeAt(0))})));
  await decoder.flush().catch(e => errors.push(String(e)));
  if (decoder.state !== 'closed') decoder.close();
  return {times, errors};
};
(async () => {
  const {streams, rounds} = await (await fetch('/in')).json(), out = {};
  for (const s of streams) { out[s.name] = []; for (let i = 0; i < rounds[s.name]; i++) out[s.name].push(await one(s)); }
  await fetch('/out', {method: 'POST', body: JSON.stringify(out)});
})().catch(e => fetch('/out', {method: 'POST', body: JSON.stringify({error: String(e)})}));
</script>"""

result, done = {}, threading.Event()

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, body, kind):
        self.send_response(200); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/in": self._send(json.dumps({"streams": STREAMS, "rounds": ROUNDS}).encode(), "application/json")
        else: self._send(PAGE.encode(), "text/html")
    def do_POST(self):
        result.update(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); self._send(b"", "text/plain"); done.set()

def rule(times, n):
    """Some delivery order makes each output the smallest time entered and not used."""
    entered = [1000 - i for i in range(n)]
    used, seen = set(), 0
    if sorted(times) != sorted(entered): return False
    for k, t in enumerate(times):
        seen = max(seen, entered.index(t) + 1, k + 1)
        if min(x for x in entered[:seen] if x not in used) != t: return False
        used.add(t)
    return True

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=server.serve_forever, daemon=True).start()
sides = {"stock": sys.argv[1], "ours": sys.argv[2]}
summary, full = [], {}
for load in (0, os.cpu_count()):
    busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(load)]
    try:
        for side, exe in sides.items():
            profile = tempfile.mkdtemp()
            pathlib.Path(profile, "user.js").write_text('user_pref("browser.shell.checkDefaultBrowser", false);\nuser_pref("browser.aboutwelcome.enabled", false);\n')
            result.clear(); done.clear(); start = time.time()
            p = subprocess.Popen([exe, "-headless", "-no-remote", "-wait-for-browser", "-profile", profile, "http://127.0.0.1:%d/" % server.server_port])
            ok = done.wait(900)
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            if not ok or "error" in result: sys.exit("FAIL %s load=%d: %s" % (side, load, result.get("error", "no answer")))
            full["%s-load%d" % (side, load)] = dict(result)
            for s in STREAMS:
                got = result[s["name"]]
                orders = collections.Counter(tuple(r["times"]) for r in got)
                summary.append("%-5s load=%d %-24s runs=%d orders=%d retail=%d breaks_rule=%d errors=%d seconds=%d" % (
                    side, load, s["name"], len(got), len(orders), orders[tuple(s["retail_times"])],
                    sum(not rule(r["times"], len(s["chunks"])) for r in got), sum(bool(r["errors"]) for r in got), time.time() - start))
                print(summary[-1], flush=True)
                for order, count in orders.most_common(4):
                    print("     %4d x %s" % (count, list(order)), flush=True)
    finally:
        for b in busy: b.kill()
json.dump(full, open("h264-times.json", "w"))
print("=== SUMMARY"); print("\n".join(summary))
