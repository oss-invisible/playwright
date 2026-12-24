"""Whose are the extra csp reports: every report with the load it belongs to (n), for stock, bypass off and bypass on."""
import collections
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

POLICY = ("default-src 'none'; script-src 'self' 'nonce-x' 'report-sample'; style-src 'self' 'report-sample'; "
          "report-uri /r")

PAGE = """<!doctype html><head>@META@</head><body><div id="t">t</div><p id="s" style="color: rgb(1, 2, 3); --n: @N@">s</p>
<script>window.inline = @N@</script>
<script nonce="x">
const settled = (target, start) => new Promise(done => {
  target.onload = () => done('load');
  target.onerror = () => done('error');
  start();
});
const seen = [];
addEventListener('securitypolicyviolation', e => seen.push(e.effectiveDirective + ' ' +
  e.blockedURI.replace('http://' + location.host, '').split('?')[0] + ' ' + e.lineNumber), true);
window.report = async () => {
  const from = seen.length;
  let evalOk = false;
  window.appended = undefined;
  window.fromFrame = undefined;
  const appended = document.createElement('script');
  appended.textContent = 'window.appended = @N@';
  document.body.appendChild(appended);
  const image = new Image();
  await settled(image, () => { image.src = '/i.png?n=@N@'; });
  const frame = document.createElement('iframe');
  await settled(frame, () => {
    frame.srcdoc = '<script>parent.fromFrame = @N@</' + 'script>';
    document.body.appendChild(frame);
  });
  try {
    const w = new Worker(URL.createObjectURL(new Blob(['postMessage(1)'])));
    await settled(w, () => { w.onmessage = () => w.onload(); });
  } catch (e) {}
  const last = new Image();
  await settled(last, () => { last.src = '/last.png?n=@N@'; });
  await new Promise(done => setTimeout(done, 300));
  try { window.eval('2 + @N@'); evalOk = true; } catch (e) {}
  await new Promise(done => setTimeout(done, 0));
  return {events: seen.slice(from).sort(), appended: window.appended ?? null,
          fromFrame: window.fromFrame ?? null, evalOk};
};
if (location.search.includes('auto')) addEventListener('load', async () => {
  // the stock arm has no client: the page does what the test's client does with its two refused tags
  await report();
  const ext = document.createElement('script');
  ext.src = 'http://127.0.0.1:1/ext.js';
  document.body.appendChild(ext);
  const inline = document.createElement('script');
  inline.textContent = 'window.added = @N@';
  document.body.appendChild(inline);
  await new Promise(done => setTimeout(done, 700));
  const next = @N@ + 1;
  location.href = (next % 4 ? '/header' : '/meta') + '?n=' + next + '&auto=1';
});
</script>"""

T0 = time.monotonic()
ISSUED = [0]
REPORTS = []
DOCS = collections.Counter()
STATES = {}
TIMEOUTS = []
WAIT = os.environ.get("PROBE_ARM") == "B"


def now():
    return round((time.monotonic() - T0) * 1000)


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in ("/header", "/meta"):
            n = int(parse_qs(url.query)["n"][0])
            DOCS[n] += 1
            ISSUED[0] = max(ISSUED[0], n)
            meta = '<meta http-equiv="Content-Security-Policy" content="%s">' % POLICY if url.path == "/meta" else ""
            kind, body = "text/html", PAGE.replace("@META@", meta).replace("@N@", str(n)).encode()
        elif url.path == "/plain":
            kind, body = "text/html", b"<!doctype html><p>plain</p>"
        elif url.path == "/ext.js":
            kind, body = "text/javascript", b"window.ext = 1"
        elif url.path == "/ext.css":
            kind, body = "text/css", b"#t { background-color: rgb(7, 8, 9) }"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        if url.path == "/header":
            self.send_header("Content-Security-Policy", POLICY)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        at = now()
        r = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))["csp-report"]
        REPORTS.append((at, ISSUED[0], r, self.client_address[1]))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % server.server_address[1]


def quiet(at_least):
    end = time.monotonic() + 10
    while time.monotonic() < end and len(REPORTS) < at_least:
        time.sleep(0.05)
    count = -1
    while count != len(REPORTS):
        count = len(REPORTS)
        time.sleep(0.5)


def ours(base, other, binary, bypass, seconds):
    from invisible_playwright import InvisiblePlaywright
    n = 0
    with InvisiblePlaywright(seed=4245, binary_path=binary, headless=True) as browser:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            n += 1
            path = "/header" if n % 4 else "/meta"
            context = browser.new_context(bypass_csp=bypass)
            page = context.new_page()
            before = len(REPORTS)
            page.goto("%s%s?n=%d" % (base, path, n), wait_until="load")
            first = page.evaluate("() => window.report()")
            STATES[n] = [first]
            quiet(before + (1 if path == "/header" else 0))
            if not bypass:
                try:
                    page.add_script_tag(url=other + "/ext.js")
                except Exception:
                    pass
                page.add_script_tag(content="window.added = %d" % n)
                quiet(before)
            else:
                page.add_script_tag(url=other + "/ext.js")
                page.add_script_tag(content="window.added = %d" % n)
                page.add_style_tag(content="#t { color: rgb(4, 5, 6) }")
                page.add_style_tag(url=other + "/ext.css")
                page.add_script_tag(content="throw new Error('boom')")
                STATES[n].append(page.evaluate("() => window.report()"))
                if WAIT and path == "/header":
                    end_wait = time.monotonic() + 10
                    while sum(1 for e in REPORTS[before:] if load_of(e[2])[:1] == [n]) < 15:
                        if time.monotonic() > end_wait:
                            TIMEOUTS.append(n)
                            break
                        time.sleep(0.05)
                page.goto(base + "/plain")
                page.set_content("<!doctype html><p id=w>written</p>")
            context.close()


def stock(base, seconds):
    profile = tempfile.mkdtemp()
    with open(os.path.join(profile, "user.js"), "w") as f:
        for name, value in (("browser.shell.checkDefaultBrowser", False), ("app.update.disabledForTesting", True),
                            ("browser.aboutwelcome.enabled", False), ("datareporting.policy.dataSubmissionEnabled", False),
                            ("browser.startup.homepage_override.mstone", "ignore")):
            f.write("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)))
    proc = subprocess.Popen([os.environ["INVPW_RETAIL_FIREFOX"], "-headless", "-no-remote", "-wait-for-browser",
                             "-profile", profile, base + "/header?n=1&auto=1"])
    try:
        time.sleep(seconds)
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], check=False)


def load_of(r):
    seen = []
    for text in (r.get("document-uri", ""), r.get("referrer", ""), r.get("blocked-uri", "")):
        found = re.search(r"[?&]n=(\d+)", text)
        if found:
            seen.append(int(found.group(1)))
    found = re.search(r"(?:inline|appended|fromFrame|added) = (\d+)|2 \+ (\d+)|--n: (\d+)", r.get("script-sample", ""))
    if found:
        seen.append(int(next(g for g in found.groups() if g)))
    return seen


def line(at, current, r, port):
    return "%7d current=%d n=%s %s blocked=%s %s:%s doc=%s ref=%s sample=%r port=%d" % (
        at, current, load_of(r), r.get("violated-directive"), r.get("blocked-uri"), r.get("line-number", ""),
        r.get("column-number", ""), r.get("document-uri"), r.get("referrer"), r.get("script-sample"), port)


def page_summary(by_load):
    name = "B-wait" if WAIT else "A-nowait"
    bad, short = [], []
    for path, meta in (("/header", False), ("/meta", True)):
        mine = [n for n in sorted(STATES) if (n % 4 == 0) == meta and len(STATES[n]) == 2]
        if not mine:
            continue
        for i in (0, 1):
            mode = collections.Counter(tuple(STATES[n][i]["events"]) for n in mine).most_common(1)[0][0]
            print("EVENTS %s round %d (%d): %s" % (path, i + 1, len(mode), list(mode)))
            for n in mine:
                st = STATES[n][i]
                if (collections.Counter(mode) - collections.Counter(st["events"]) or st["appended"] is not None
                        or st["fromFrame"] is not None or st["evalOk"]):
                    bad.append(n)
                    print("PAGE-BAD load %d %s round %d %s" % (n, path, i + 1, json.dumps(st)))
        full = collections.Counter(len(by_load.get(n, [])) for n in mine).most_common(1)[0][0]
        for n in mine:
            count = len(by_load.get(n, []))
            if count < full:
                short.append(n)
                print("SHORT load %d %s reports %d of %d r2=%s" % (n, path, count, full, json.dumps(STATES[n][1])))
    for n in sorted(STATES):
        print("LOAD %d reports=%d %s" % (n, len(by_load.get(n, [])), " ".join(
            "r%d:ev=%d,appended=%s,frame=%s,eval=%s" % (i + 1, len(st["events"]), st["appended"], st["fromFrame"],
                                                       st["evalOk"]) for i, st in enumerate(STATES[n]))))
    print("SUMMARY arm=%s loads=%d header=%d page_bad=%d short=%d timeouts=%d" % (
        name, len(STATES), sum(1 for n in STATES if n % 4), len(set(bad)), len(short), len(TIMEOUTS)))


def main():
    arm, seconds = sys.argv[1], int(sys.argv[2])
    base, other = serve(), serve()
    if arm == "stock":
        stock(base, seconds)
    else:
        ours(base, other, sys.argv[3], arm == "on", seconds)
    time.sleep(15)

    by_load = collections.defaultdict(list)
    for entry in REPORTS:
        ns = load_of(entry[2])
        by_load[ns[0] if ns else None].append(entry)
    loads = sorted(DOCS)
    print("ARM %s loads=%d reports=%d" % (arm, len(loads), len(REPORTS)))
    print("GET of one document:", dict(collections.Counter(DOCS.values())))
    for path, mod in (("/header", False), ("/meta", True)):
        print("reports per load %s:" % path,
              dict(collections.Counter(len(by_load.get(n, [])) for n in loads if (n % 4 == 0) == mod)))
    mixed = [e for e in REPORTS if len(set(load_of(e[2]))) > 1]
    unknown = [e for n, es in by_load.items() if n not in DOCS for e in es]
    late = [e for e in REPORTS if load_of(e[2]) and load_of(e[2])[0] < e[1]]
    print("LATE (of an earlier load) =", len(late), "UNKNOWN n =", len(unknown), "MIXED n =", len(mixed))
    for e in (late + unknown + mixed)[:60]:
        print("  ", line(*e))
    twice = []
    for n, es in sorted((k, v) for k, v in by_load.items() if k is not None):
        keys = collections.Counter((e[2].get("violated-directive"), e[2].get("blocked-uri"), e[2].get("line-number"),
                                    e[2].get("column-number"), e[2].get("script-sample")) for e in es)
        if any(c > 1 for c in keys.values()):
            twice.append(n)
    print("TWICE (same report twice in one load) loads =", len(twice), twice[:40])
    for n in twice[:8]:
        print("-- load", n, "GET", DOCS[n])
        for e in by_load[n]:
            print("  ", line(*e))
    head = [n for n in loads if n % 4]
    common = collections.Counter(len(by_load.get(n, [])) for n in head).most_common(1)[0][0]
    for n in head:
        if len(by_load.get(n, [])) != common:
            print("OUTLIER load", n, "of", loads[-1], "reports", len(by_load.get(n, [])), "expected", common)
            for e in by_load.get(n, []):
                print("  ", line(*e))
    if arm == "on":
        page_summary(by_load)


main()
