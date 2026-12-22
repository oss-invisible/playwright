"""Measurement, never merged: the smallest popup a page can open on Windows, ours and retail, with the system metrics of the machine."""
import ctypes
import http.server
import json
import os
import sys
import threading
import time

sys.path.insert(0, "tests")

PAGE = b"""<!doctype html><meta charset=utf-8><title>mintrack</title><button style="position:fixed;left:0;top:0;width:200px;height:100px">open</button><script>
const read = w => ({outer: [w.outerWidth, w.outerHeight], inner: [w.innerWidth, w.innerHeight], dpr: w.devicePixelRatio});
document.querySelector('button').onclick = () => {
  const w = window.open('about:blank', '_blank', 'popup,width=1,height=1');
  setTimeout(() => { const opened = read(w); w.resizeTo(1, 1); setTimeout(() => {
    document.documentElement.dataset.result = JSON.stringify({opened, resized: read(w), own: read(window)}); w.close(); }, 1500); }, 1500);
};
</script>"""


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def system():
    u = ctypes.windll.user32
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    names = {"cxmintrack": 34, "cymintrack": 35, "cxmin": 28, "cymin": 29, "cxsize": 30, "cycaption": 4, "cxframe": 32, "cxpadded": 92}
    out = {"dpi": u.GetDpiForSystem()}
    out["plain"] = {name: u.GetSystemMetrics(i) for name, i in names.items()}
    for dpi in (96, 120, 144, 168, 192):
        out["dpi%d" % dpi] = {name: u.GetSystemMetricsForDpi(i, dpi) for name, i in names.items()}
    return out


def result(evaluate):
    for _ in range(100):
        value = evaluate("document.documentElement.dataset.result || null")
        if value:
            return json.loads(value)
        time.sleep(0.2)
    return "no result"


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    if sys.argv[1] == "ours":
        from invisible_playwright import InvisiblePlaywright

        for seed in (42, 1, 2, 3, 5, 7, 11, 13):
            with InvisiblePlaywright(seed=seed, binary_path=os.environ["FF"], headless=True, humanize=False) as browser:
                page = browser.new_page()
                page.goto(url)
                page.mouse.click(50, 50)
                print("RESULT ours seed %d %s" % (seed, json.dumps(result(lambda e: page.evaluate("() => " + e)))))
    else:
        from _retail_reference import RetailDriver, RetailSession, retail_executable

        print("RESULT system %s" % json.dumps(system()))
        for scale in (1.0, 1.25, 1.5):
            with RetailSession(retail_executable(), scale) as session:
                d = RetailDriver(session)
                d.goto(url)
                d.click(50, 50)
                print("RESULT retail scale %s %s" % (scale, json.dumps(result(d.eval))))


main()
