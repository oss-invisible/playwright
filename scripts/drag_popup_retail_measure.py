"""Study only: the point of each drag event of a page, after a drop made with real system input (SendInput) in the retail Firefox, in a window
that is not at the screen's origin: the main window and a popup. No verdict.
"""
import http.server
import json
import sys
import threading
import time

from wheel_retail_measure import clear_the_desktop, move, script, send, INPUT, MOUSEINPUT, UNION, mouse_click, user32  # noqa: E402
from _retail_reference import RetailDriver, RetailSession, retail_executable  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8><title>drag</title><body style="margin:0">
<div id=from draggable=true style="position:absolute;left:20px;top:20px;width:100px;height:80px;background:#88f">from</div>
<div id=to style="position:absolute;left:200px;top:160px;width:120px;height:120px;background:#8f8">to</div>
<button id=open style="position:absolute;left:20px;top:200px;width:120px;height:60px">popup</button>
<script>
const root = window.opener || window;
root.__log = root.__log || [];
const where = window.opener ? 'popup' : 'main';
for (const type of ['dragstart', 'dragover', 'drop', 'dragend']) addEventListener(type, e => {
  if (type === 'dragstart') e.dataTransfer.setData('text', 'x');
  if (type === 'dragover' || type === 'drop') e.preventDefault();
  if (type === 'dragover' && root.__log.length && root.__log[root.__log.length - 1].type === 'dragover') root.__log.pop();
  root.__log.push({type, where, client: [e.clientX, e.clientY], screen: [e.screenX, e.screenY], page: [e.pageX, e.pageY],
    inner: [mozInnerScreenX, mozInnerScreenY], win: [screenX, screenY], outer: [outerWidth, outerHeight], dpr: devicePixelRatio,
    drop: e.dataTransfer.dropEffect});
}, true);
document.getElementById('open').onclick = () => { window.__popup = window.open(location.href, 'p', 'left=420,top=300,width=600,height=500'); };
window.__place = () => window.__popup ? JSON.stringify([__popup.mozInnerScreenX, __popup.mozInnerScreenY, __popup.devicePixelRatio]) : null;
</script>
"""


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode("utf-8"))

    def log_message(self, *args):
        pass


def parsed(value):
    return json.loads(value) if isinstance(value, str) else value


def button(flags):
    send(INPUT(0, UNION(mi=MOUSEINPUT(0, 0, 0, flags, 0, 0))))


def drag(ox, oy, dpr):
    """From the centre of #from to (260, 220), the centre of #to, of the document whose origin is (ox, oy)."""
    move((ox + 70) * dpr, (oy + 60) * dpr)
    time.sleep(0.5)
    button(0x0002)
    time.sleep(0.2)
    for i in range(1, 21):
        move((ox + 70 + 190 * i / 20) * dpr, (oy + 60 + 160 * i / 20) * dpr)
        time.sleep(0.05)
    time.sleep(0.5)
    button(0x0004)
    time.sleep(1.5)


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    user32.SetProcessDPIAware()
    report = {}
    with RetailSession(retail_executable(), 1.0) as session:
        session.set_inner_size((800, 500))
        driver = RetailDriver(session)
        driver.goto(url)
        origin = parsed(driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.moveTo(150, 90);
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
"""))
        clear_the_desktop()
        time.sleep(1)
        origin = parsed(driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
"""))
        dpr = origin["dpr"]
        mouse_click((origin["x"] + 700) * dpr, (origin["y"] + 450) * dpr)
        time.sleep(1)
        report["origin"] = origin
        drag(origin["x"], origin["y"], dpr)
        report["main"] = parsed(script(session, "const l = window.__log; window.__log = []; return JSON.stringify(l);"))
        mouse_click((origin["x"] + 80) * dpr, (origin["y"] + 230) * dpr)
        time.sleep(4)
        place = script(session, "return window.__place();")
        report["popup place"] = place
        if place:
            x, y, pdpr = parsed(place)
            mouse_click((x + 500) * pdpr, (y + 350) * pdpr)
            time.sleep(1)
            drag(x, y, pdpr)
            report["popup"] = parsed(script(session, "return JSON.stringify(window.__log);"))
    for name in ("origin", "main", "popup place", "popup"):
        value = report.get(name)
        for row in value if isinstance(value, list) else [value]:
            print("RESULT", name, json.dumps(row))
    with open("drag-popup-measure.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh)


if __name__ == "__main__":
    sys.exit(main())
