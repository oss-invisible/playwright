"""Study: where the first input after a goto goes. Usage: f201_layers.py move|click iframe|plain [n]
The page left (site A, with or without a frame of site B) gets one probe move, then goto A/new,
then the input under test, then one more move 1 s later. The parent's apz.manager log says which
layers id each of the three hit; go_back says whether the page left received the input itself."""
import datetime
import glob
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

action, left, count = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 30
OUT = os.path.abspath("f201-out")
os.makedirs(OUT, exist_ok=True)
NAME = "%s_%s%s" % (action, left, "_headed" if os.environ.get("HEADED") == "1" else "")
os.environ["MOZ_LOG"] = "timestamp,sync,SHIPBFCache:5,apz.manager:5,apz.child:5"
os.environ["MOZ_LOG_FILE"] = os.path.join(OUT, NAME)

from invisible_playwright import InvisiblePlaywright  # noqa: E402

PAGE = b"""<!doctype html><script>
window.__seen = [];
for (const t of ['mousemove','mousedown','mouseup','click'])
  addEventListener(t, e => window.__seen.push(t + ':' + e.clientX), true);
</script><body style='margin:0;height:600px;background:#eee'>x"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


server = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_address[1]
A, B = "http://127.0.0.1:%d" % port, "http://localhost:%d" % port
RAF2 = "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 300))))"


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


cases = []
with InvisiblePlaywright(seed=42, humanize=False, headless=os.environ.get("HEADED") != "1") as browser:
    page = browser.new_context().new_page()
    page.set_default_timeout(20000)
    for i in range(count):
        page.goto(A + "/left")
        if left == "iframe":
            page.evaluate("u => new Promise(r => { const f = document.createElement('iframe'); f.onload = r; f.src = u; document.body.append(f); })", B + "/child")
        page.evaluate(RAF2)
        case = {"i": i, "t0": now()}
        page.mouse.move(5, 400)
        time.sleep(0.2)
        case["t1"] = now()
        page.goto(A + "/new")
        case["t2"] = now()
        error = None
        try:
            (page.mouse.move if action == "move" else page.mouse.click)(100 + i, 400)
        except Exception as e:
            error = str(e).splitlines()[0][:120]
        time.sleep(0.3)
        case["t3"] = now()
        want = ("mousemove" if action == "move" else "click") + ":%d" % (100 + i)
        case["lost"] = want not in page.evaluate("__seen")
        case["error"] = error
        time.sleep(1)
        case["t4"] = now()
        page.mouse.move(7, 400)
        time.sleep(0.2)
        case["t5"] = now()
        page.go_back()
        case["old_saw"] = [s for s in page.evaluate("window.__seen || null") or [] if not s.endswith(":5")]
        cases.append(case)

LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC - (\[[^\]]*\]).*?(apz\.manager|SHIPBFCache|apz\.child)\s+(.*)$")
lines = []
for path in glob.glob(os.path.join(OUT, NAME + "*")):
    if path.endswith(".json"):
        continue
    with open(path, encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            found = LINE.match(raw.rstrip())
            if found:
                stamp = datetime.datetime.strptime(found.group(1)[:26], "%Y-%m-%d %H:%M:%S.%f")
                lines.append((stamp, found.group(2), found.group(3), found.group(4)))
lines.sort()
GUID = re.compile(r"l=0x([0-9a-fA-F]+)")


def hits(begin, end):
    """The layers ids of the hit-test results chosen between two instants, in order."""
    chosen, last = [], None
    for stamp, proc, module, text in lines:
        if stamp < begin or stamp > end:
            continue
        if "Examining result with guid" in text:
            found = GUID.search(text)
            last = found.group(1) if found else text[:80]
        if "selecting as chosen result" in text or "selecting as chosen result" in text:
            chosen.append(last)
    return sorted(set(str(c) for c in chosen))


def dump(label, begin, end, limit=120):
    window = [(s, p, m, t) for s, p, m, t in lines if begin <= s <= end and m != "SHIPBFCache"]
    print("DUMP %s %s lines=%d" % (NAME, label, len(window)))
    for stamp, proc, module, text in window[:limit]:
        print("DUMP %s | %s %s %s %s" % (NAME, stamp.strftime("%M:%S.%f"), proc, module, text[:220]))


for wanted in (True, False):
    picked = next((c for c in cases[2:] if c["lost"] is wanted), None)
    if picked:
        dump("case=%d lost=%s probe_old" % (picked["i"], wanted), picked["t0"], picked["t1"])
        dump("case=%d lost=%s input" % (picked["i"], wanted), picked["t2"], picked["t2"] + datetime.timedelta(seconds=0.4))
        dump("case=%d lost=%s after" % (picked["i"], wanted), picked["t4"], picked["t5"])
with open(os.path.join(OUT, NAME + ".lines.txt"), "w", encoding="utf-8") as handle:
    for stamp, proc, module, text in lines:
        handle.write("%s %s %s %s\n" % (stamp.strftime("%H:%M:%S.%f"), proc, module, text))

table = {}
for case in cases:
    old, hit, new = hits(case["t0"], case["t1"]), hits(case["t2"], case["t3"]), hits(case["t4"], case["t5"])
    where = "old" if hit and set(hit) <= set(old) else "new" if hit and set(hit) <= set(new) else "none" if not hit else "other"
    key = (case["lost"], where, str(case["old_saw"])[:60])
    table[key] = table.get(key, 0) + 1
    print("CASE %s i=%d lost=%s old=%s hit=%s new=%s old_saw=%s error=%s" % (NAME, case["i"], case["lost"], old, hit, new, case["old_saw"], case["error"]))
for key, number in sorted(table.items(), key=str):
    print("RESULT %s headed=%s lost=%s hit=%s old_saw=%s cases=%d" % (NAME, os.environ.get("HEADED", "0"), key[0], key[1], key[2], number))
print("LOGLINES %s total=%d apz=%d bfcache=%d" % (NAME, len(lines), sum(m == "apz.manager" for _, _, m, _ in lines), sum(m == "SHIPBFCache" for _, _, m, _ in lines)))
json.dump(cases, open(os.path.join(OUT, NAME + ".json"), "w"), default=str)
