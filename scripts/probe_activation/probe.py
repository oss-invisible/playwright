"""Probe: does the opener become the active window again after its popup closes itself with window.close()?

One arm per process. Each repetition: a click opens a popup (as tests/_coherence.py does), the popup reports once it has
the focus, the opener asks enumerateDevices() while the popup is in front, tells it to close, and records for 3 s.
"""
import argparse
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PREFS = {"fission.autostart": True, "fission.webContentIsolationStrategy": 1, "dom.user_activation.transient.timeout": 0}

POPUP = b"""<!doctype html><meta charset=utf-8><title>p</title><script>
const t0 = performance.now();
onmessage = e => { if (e.data === 'close') window.close(); };
(function wait() {
  if (document.hasFocus() || performance.now() - t0 > 2000)
    opener.postMessage({front: document.hasFocus(), waited: performance.now() - t0}, '*');
  else setTimeout(wait, 20);
})();
</script>"""

OPENER = b"""<!doctype html><meta charset=utf-8><title>o</title>
<button id=open style="width:200px;height:80px">open</button><script>
let S = null;
const now = () => performance.now();
for (const k of ['focus', 'blur']) addEventListener(k, e => { if (S && e.target === window) S.events.push([k, now()]); });
open_ = document.getElementById('open');
open_.onclick = () => {
  S = {done: false, events: [], samples: [], t0: now(), focusAtClick: document.hasFocus()};
  window.__popup = window.open('/popup', 'p', 'width=400,height=300');
  if (!window.__popup) { S.blocked = true; S.done = true; }
};
onmessage = e => {
  if (!S || e.data.front === undefined) return;
  const me = S, popup = window.__popup;
  me.popupHadFocus = e.data.front; me.popupWaited = e.data.waited;
  me.openerFocusWithPopup = document.hasFocus();
  me.askedAt = now();
  navigator.mediaDevices.enumerateDevices().then(() => { me.resolvedAt = now(); }, err => { me.error = String(err); });
  setTimeout(() => {
    me.resolvedBeforeClose = me.resolvedAt !== undefined;
    me.closeAskedAt = now();
    popup.postMessage('close', '*');
    const poll = () => {
      if (!popup.closed) return setTimeout(poll, 10);
      me.closedAt = now();
      const sample = () => {
        me.samples.push([now() - me.closedAt, document.hasFocus()]);
        if (now() - me.closedAt < 3000) setTimeout(sample, 50); else me.done = true;
      };
      sample();
    };
    poll();
  }, 200);
};
window.__state = () => S;
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = POPUP if self.path.startswith("/popup") else OPENER
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def summarize(r):
    if "closedAt" not in r:
        return {"complete": False, "raw": {k: v for k, v in r.items() if k != "samples"}}
    closed = r["closedAt"]
    back = next((t for t, f in r["samples"] if f), None)
    resolved = r.get("resolvedAt")
    return {
        "complete": True,
        "focusAtClick": r["focusAtClick"],
        "popupHadFocus": r["popupHadFocus"],
        "openerFocusWithPopup": r["openerFocusWithPopup"],
        "resolvedBeforeClose": r["resolvedBeforeClose"],
        "focusBackMs": None if back is None else round(back),
        "focusAtEnd": r["samples"][-1][1],
        "resolvedAfterCloseMs": None if resolved is None else round(resolved - closed),
        "events": [[k, round(t - closed)] for k, t in r["events"]],
    }


def repeat(evaluate, click, wait):
    click()
    for _ in range(150):
        if evaluate("window.__state() ? window.__state().done : false"):
            break
        wait(100)
    result = evaluate("window.__state()") or {}
    evaluate("(window.__popup && !window.__popup.closed && window.__popup.close(), 1)")
    return summarize(result)


def report(arm, rows):
    ok = [r for r in rows if r.get("complete")]

    def count(rs, test):
        return "%d/%d" % (sum(1 for r in rs if test(r)), len(rs))

    for name, rs in (("first", [r for r in ok if r["rep"] == 0]), ("later", [r for r in ok if r["rep"] > 0]), ("all", ok)):
        back = sorted(r["focusBackMs"] for r in rs if r["focusBackMs"] is not None)
        resolved = sorted(r["resolvedAfterCloseMs"] for r in rs if r["resolvedAfterCloseMs"] is not None)
        print("SUMMARY arm=%s set=%s complete=%s focusAtClick=%s popupHadFocus=%s openerFocusWithPopup=%s resolvedBeforeClose=%s "
              "focusBack=%s focusAtEnd=%s focusBackMsMedian=%s enumResolved=%s enumMsMedian=%s focusEventAfterClose=%s" % (
                  arm, name, "%d/%d" % (len(rs), len(rs) if name != "all" else len(rows)),
                  count(rs, lambda r: r["focusAtClick"]), count(rs, lambda r: r["popupHadFocus"]),
                  count(rs, lambda r: r["openerFocusWithPopup"]), count(rs, lambda r: r["resolvedBeforeClose"]),
                  count(rs, lambda r: r["focusBackMs"] is not None), count(rs, lambda r: r["focusAtEnd"]),
                  back[len(back) // 2] if back else None, count(rs, lambda r: r["resolvedAfterCloseMs"] is not None),
                  resolved[len(resolved) // 2] if resolved else None,
                  count(rs, lambda r: any(k == "focus" and t > -50 for k, t in r["events"]))), flush=True)
    for r in rows[:4]:
        print("SAMPLE arm=%s %s" % (arm, json.dumps(r)), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--arm", required=True)
    p.add_argument("--kind", choices=("ours", "retail"), required=True)
    p.add_argument("--headed", action="store_true")
    p.add_argument("--launches", type=int, default=10)
    p.add_argument("--reps", type=int, default=3)
    a = p.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_port
    rows = []
    for launch in range(a.launches):
        try:
            if a.kind == "ours":
                from invisible_playwright import InvisiblePlaywright

                binary = os.environ.get("INVPW_BINARY_PATH")
                with InvisiblePlaywright(seed=42, locale="it-IT", timezone="Asia/Tokyo", headless=not a.headed, humanize=False,
                                         extra_prefs=PREFS, **({"binary_path": binary} if binary else {})) as browser:
                    page = browser.new_page()
                    page.goto(url)
                    for rep in range(a.reps):
                        rows.append(dict(repeat(page.evaluate, lambda: page.click("#open"), page.wait_for_timeout), launch=launch, rep=rep))
            else:
                sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
                from _retail_reference import RetailDriver, RetailSession, retail_executable

                with RetailSession(retail_executable(), 1.0, dict(PREFS, **{"webgl.force-enabled": True}), reads_focus=True) as session:
                    driver = RetailDriver(session)
                    driver.goto(url)

                    def click():
                        x, y = driver.eval("(r => [r.x + r.width / 2, r.y + r.height / 2])(document.getElementById('open').getBoundingClientRect())")
                        driver.click(x, y)

                    for rep in range(a.reps):
                        rows.append(dict(repeat(driver.eval, click, driver.wait_for_timeout), launch=launch, rep=rep))
        except Exception as e:  # a probe: the arm goes on and says what failed
            print("ERROR arm=%s launch=%d %s: %s" % (a.arm, launch, type(e).__name__, str(e)[:400]), flush=True)
    for r in rows:
        print("ROW arm=%s %s" % (a.arm, json.dumps({k: v for k, v in r.items() if k != "events"})), flush=True)
    with open("probe-%s.json" % a.arm, "w", encoding="utf-8") as out:
        json.dump(rows, out)
    report(a.arm, rows)


if __name__ == "__main__":
    main()
