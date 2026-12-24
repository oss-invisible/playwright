"""Study only: who hears the keyup of the key whose keydown opened a window, on the retail Firefox with real system input (SendInput). No browser of ours, no verdict.

A button's keydown (Enter) calls window.open(''); the opener puts the listeners on both windows. Each case is made 30 times, with the hold between the press and the release as given.
"""
import collections
import http.server
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ime_retail_measure import key, mouse_click, user32, window  # noqa: E402
from _retail_reference import RetailDriver, RetailSession, retail_executable  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8><title>opener</title><body style="margin:0">
<button id=b style="position:absolute;left:20px;top:20px;width:200px;height:40px">open</button>
<script>
window.__log = [];
window.__features = '';
window.__times = [];
function at(w, e) { return Math.round((e.timeStamp + w.performance.timeOrigin - performance.timeOrigin) * 10) / 10; }
function listen(w, name) {
  for (const type of ['keydown', 'keypress', 'keyup', 'focus', 'blur'])
    w.addEventListener(type, e => { window.__log.push(name + ':' + type + (e.key ? ':' + e.key : '') + ':' + document.visibilityState); if (e.key) window.__times.push([name + ':' + type, at(w, e)]); }, true);
  w.document.addEventListener('visibilitychange', () => window.__log.push(name + ':visibilitychange:' + w.document.visibilityState));
}
listen(window, 'opener');
document.getElementById('b').addEventListener('keydown', e => {
  if (e.key !== 'Enter' || e.repeat) return;
  e.preventDefault();
  window.__times.push(['open:start', Math.round(performance.now() * 10) / 10]);
  window.__popup = window.open('', '_blank', window.__features);
  window.__times.push(['open:end', Math.round(performance.now() * 10) / 10]);
  listen(window.__popup, 'popup');
  window.__log.push('opened');
});
</script>
"""

REPEATS = 30
CASES = [(label, features, hold) for label, features in (("tab", ""), ("window", "width=300,height=200")) for hold in (0.0, 0.03, 0.1, 0.4)]


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode("utf-8"))

    def log_message(self, *args):
        pass


def script(session, text):
    return session.call("content", "WebDriver:ExecuteScript", {"script": text, "args": []}).get("value")


def one(session, features, hold):
    script(session, "window.__features = %s; document.getElementById('b').focus(); window.__log = []; window.__times = [];" % json.dumps(features))
    time.sleep(0.3)
    before = window()
    key("Enter")
    time.sleep(hold)
    key("Enter", up=True)
    time.sleep(1.0)
    state = script(session, "return JSON.stringify([document.hidden, document.visibilityState, document.hasFocus(), window.__popup && window.__popup.document.visibilityState]);")
    out = {"log": json.loads(script(session, "return JSON.stringify(window.__log);")), "after": json.loads(state), "foreground": [before.get("handle"), window().get("handle")]}
    out["times"] = json.loads(script(session, "return JSON.stringify(window.__times);"))
    script(session, "if (window.__popup) window.__popup.close(); window.__popup = null;")
    time.sleep(0.5)
    return out


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    user32.SetProcessDPIAware()
    report = {}
    for label, features, hold in CASES:
        name = "%s hold %d ms" % (label, round(hold * 1000))
        out = report[name] = {"runs": []}
        try:
            with RetailSession(retail_executable(), 1.0) as session:
                session.set_inner_size((800, 500))
                driver = RetailDriver(session)
                driver.goto(url)
                origin = driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
""")
                mouse_click((origin["x"] + 500) * origin["dpr"], (origin["y"] + 300) * origin["dpr"])
                time.sleep(1)
                for _ in range(REPEATS):
                    out["runs"].append(one(session, features, hold))
        except Exception as error:  # a study: the case says why it could not be made, the others are made
            out["error"] = "%s: %s" % (type(error).__name__, error)
        counts = collections.Counter(tuple(run["log"] + ["after[hidden,state,focus,popup]=" + json.dumps(run["after"])]) for run in out["runs"])
        out["sequences"] = [[n, list(seq)] for seq, n in counts.most_common()]
        print("=== %s: %d runs %s" % (name, len(out["runs"]), out.get("error", "")))
        for n, seq in out["sequences"]:
            print("  %d x %s" % (n, " ".join(seq)))
        gaps = sorted(t["popup:keyup" if "popup:keyup" in t else "opener:keyup"] - t["opener:keydown"] for t in (dict(run["times"]) for run in out["runs"]) if "popup:keyup" in t or "opener:keyup" in t)
        opens = sorted(t["open:end"] - t["open:start"] for t in (dict(run["times"]) for run in out["runs"]) if "open:end" in t)
        for what, values in (("keyup-keydown", gaps), ("window.open", opens)):
            if values:
                print("  %s ms: n=%d min=%.1f median=%.1f max=%.1f" % (what, len(values), values[0], values[len(values) // 2], values[-1]))
        sys.stdout.flush()
        with open("popup-keyup.json", "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1)


if __name__ == "__main__":
    main()
