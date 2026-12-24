"""Probe only, never merged: the intervals of requestAnimationFrame, ours against retail Firefox 159, in alternated arms of one job."""
import collections, http.server, json, os, queue, shutil, statistics, subprocess, sys, tempfile, threading

PAGE = b"""<!doctype html><title>raf</title><canvas id=c width=200 height=200></canvas><script>
const ts = [], now = []; let n = 0;
const c = document.getElementById('c').getContext('2d');
function f(t) {
  c.fillStyle = n & 1 ? '#000' : '#fff'; c.fillRect(0, 0, 200, 200);
  if (n++ > 120) { ts.push(t); now.push(performance.now()); }
  if (ts.length < 1201) requestAnimationFrame(f);
  else fetch('/done', {method: 'POST', body: JSON.stringify({ts, now, vis: document.visibilityState, iso: crossOriginIsolated})});
}
requestAnimationFrame(f);
</script>"""
GOT = queue.Queue()


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        GOT.put(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()


def report(arm, r):
    for key in ("ts", "now"):
        d = [b - a for a, b in zip(r[key], r[key][1:])]
        top = collections.Counter(round(x, 2) for x in d).most_common(6)
        print("RAF", arm, key, "n=%d median=%.3f mean=%.4f p5=%.3f p95=%.3f" % (
            len(d), statistics.median(d), statistics.fmean(d), sorted(d)[len(d) // 20], sorted(d)[len(d) * 19 // 20]), "top", top, r["vis"], "ms", sorted(collections.Counter(round(x) for x in d).items()), flush=True)


def retail(url):
    profile = tempfile.mkdtemp()
    prefs = {"browser.shell.checkDefaultBrowser": "false", "browser.startup.homepage_override.mstone": '"ignore"',
             "datareporting.policy.dataSubmissionEnabled": "false", "datareporting.policy.firstRunURL": '""',
             "browser.aboutwelcome.enabled": "false", "toolkit.telemetry.reportingpolicy.firstRun": "false"}
    with open(os.path.join(profile, "user.js"), "w") as f:
        f.writelines('user_pref("%s", %s);\n' % kv for kv in prefs.items())
    p = subprocess.Popen([os.environ["INVPW_RETAIL_FIREFOX"], "-no-remote", "-profile", profile, url])
    try:
        return GOT.get(timeout=120)
    finally:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            p.terminate()
        p.wait(timeout=30)
        shutil.rmtree(profile, ignore_errors=True)


def ours(url):
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=1, headless=False, binary_path=os.environ["INVPW_BINARY_PATH"]) as browser:
        page = browser.new_page()
        page.goto(url)
        return GOT.get(timeout=120)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d/" % server.server_address[1]
failed = 0
for round_ in range(3):
    for name, arm in (("retail", retail), ("ours", ours)):
        try:
            report("%s %s #%d" % (sys.platform, name, round_), arm(url))
        except Exception as e:
            failed += 1
            print("RAF", name, round_, "FAILED", type(e).__name__, str(e)[:300], flush=True)
sys.exit(1 if failed else 0)
