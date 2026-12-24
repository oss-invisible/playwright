"""Study only: one notch of the real wheel (SendInput, WHEEL 120) on the retail Firefox under a saved zoom, and what Cache usage counts for 4 MiB of
zeros and of random bytes. No verdict."""
import json
import sys
import threading
import time
import http.server

from wheel_retail_measure import clear_the_desktop, mouse_click, move, notch, script, user32  # also puts tests/ on the path
from _retail_reference import RetailDriver, RetailSession, retail_executable

LISTEN = """
window.__log = [];
function seen(e) {
  const r = {type: e.type, frame: window !== top, target: e.target.nodeName};
  if (window.__order === 'mode') r.deltaMode = e.deltaMode;
  r.deltaY = e.deltaY; r.deltaMode = e.deltaMode; r.wheelDelta = e.wheelDelta; r.detail = e.detail;
  r.dpr = devicePixelRatio;
  if (window === top) window.__log.push(r); else parent.postMessage(r, '*');
}
addEventListener('wheel', seen, {capture: true, passive: true});
addEventListener('message', e => { if (e.data.type) window.__log.push(e.data); else if (e.data.order) window.__order = e.data.order; });
"""
INPUT = "<input id=quantity type=number value=1 style='position:absolute;box-sizing:border-box;left:40px;top:40px;width:193px;height:30px'>"
# `short`: nothing scrolls, as the page of test_zoomed_motion_and_wheel. `tall`: the root scrolls, with a box and a frame of another site.
SHORT = "<!doctype html><meta charset=utf-8><body style=margin:0><script>%s</script>%s" % (LISTEN, INPUT)
TALL = ("<!doctype html><meta charset=utf-8><body style='margin:0;height:8000px'><script>%s</script>%s"
        "<div id=box style='position:absolute;left:40px;top:90px;width:200px;height:80px;overflow:auto;background:#ddd'><div style=height:8000px>box</div></div>"
        "<iframe id=frame style='position:absolute;left:40px;top:190px;width:240px;height:100px;border:0'></iframe>"
        "<script>document.getElementById('frame').src = 'http://127.0.0.2:' + location.port + '/child';</script>") % (LISTEN, INPUT)
CHILD = "<!doctype html><meta charset=utf-8><body style='margin:0;height:4000px;background:#eef'><script>%s</script>child" % LISTEN
PAGES = {"/short": SHORT, "/tall": TALL, "/child": CHILD}
TARGETS = {"/short": ("quantity",), "/tall": ("quantity", "box", "frame")}
SCALES = {1.0: (1.0, 0.5, 2.0), 1.25: (1.2,)}

CACHE = """
window.__usage = null;
(async () => {
  const usage = async () => (await navigator.storage.estimate()).usage;
  const out = {};
  const cache = await caches.open('study');
  for (const kind of ['zeros', 'random']) {
    const block = new Uint8Array(4 * 1024 * 1024);
    if (kind === 'random') for (let i = 0; i < block.length; i += 65536) crypto.getRandomValues(block.subarray(i, i + 65536));
    const before = await usage();
    await cache.put('/' + kind, new Response(block));
    out[kind] = (await usage()) - before;
  }
  window.__usage = out;
})().catch(e => window.__usage = {error: String(e)});
"""


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGES.get(self.path, "").encode("utf-8"))

    def log_message(self, *args):
        pass


def serve(address, port):
    server = http.server.ThreadingHTTPServer((address, port), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def main():
    port = serve("127.0.0.1", 0)
    serve("127.0.0.2", port)
    url = "http://127.0.0.1:%d" % port
    user32.SetProcessDPIAware()
    report = {}
    for scale, zooms in SCALES.items():
        with RetailSession(retail_executable(), scale) as session:
            session.set_inner_size((int(800 / scale), int(520 / scale)))
            driver = RetailDriver(session)
            driver.goto(url + "/short")
            if scale == 1.0:
                script(session, "const s = document.createElement('script'); s.textContent = %s; document.body.append(s);" % json.dumps(CACHE))
                for _ in range(100):
                    time.sleep(0.2)
                    usage = script(session, "return JSON.stringify(window.wrappedJSObject.__usage);")
                    if usage != "null":
                        break
                report["cache usage of 4 MiB"] = json.loads(usage)
                print("cache usage of 4 MiB:", usage)
            for zoom in zooms:
                for path, targets in TARGETS.items():
                    driver.goto(url + path)
                    origin = driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
win.ZoomManager.zoom = %f;
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
""" % zoom)
                    time.sleep(1.5)
                    clear_the_desktop()
                    k = origin["dpr"] * zoom
                    mouse_click(origin["x"] * origin["dpr"] + 600, origin["y"] * origin["dpr"] + 400)
                    time.sleep(1)
                    for target in targets:
                        rect = json.loads(script(session, "return JSON.stringify(document.getElementById('%s').getBoundingClientRect());" % ("quantity" if target == "quantity" else target)))
                        x = origin["x"] * origin["dpr"] + (rect["left"] + rect["width"] / 2) * k
                        y = origin["y"] * origin["dpr"] + (rect["top"] + rect["height"] / 2) * k
                        for order in ("delta", "mode"):
                            runs = report.setdefault("scale %s, zoom %s, %s, %s, %s first" % (scale, zoom, path, target, order), [])
                            for _ in range(2):
                                move(x, y)
                                time.sleep(0.1)
                                move(x + 2, y)
                                time.sleep(1.6)
                                script(session, "const w = window.wrappedJSObject; w.__order = '%s'; w.__log = new w.Array(); if (w.frames.length) w.frames[0].postMessage(w.JSON.parse('{\"order\":\"%s\"}'), '*'); w.scrollTo(0, 0);" % (order, order))
                                time.sleep(0.3)
                                notch()
                                time.sleep(1.5)
                                runs.append(json.loads(script(session, "return JSON.stringify(window.wrappedJSObject.__log);")))
                            print("scale %s zoom %s %s %s %s first:" % (scale, zoom, path, target, order), json.dumps(runs))
                            sys.stdout.flush()
    with open("wheel-zoom-measure.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh)


if __name__ == "__main__":
    main()
