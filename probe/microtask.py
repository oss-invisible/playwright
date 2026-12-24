"""Diagnostic only (never merged): does a microtask queued by one listener of the page run before the next listener?

A localhost page with two listeners per event type. Ours is driven by the client; retail Firefox is launched by itself
(no Marionette) and driven by the input of the system (SendInput, Windows only).
Usage: python probe/microtask.py ours|retail
"""
import json, os, pathlib, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html><meta charset=utf-8><title>microtask</title>
<style>body{margin:0;height:3000px}input,div{position:absolute;left:40px;width:300px;height:40px;margin:0}
#a{top:40px}#b{top:120px}#c{top:200px}#w{top:280px;background:#ddd}#s{top:360px;background:#bdf}
#t{top:460px;background:#fdb}</style>
<input id=a><input id=b><input id=c><div id=w></div><div id=s draggable=true>drag</div><div id=t>drop</div>
<script>
const seen = {}, $ = id => document.getElementById(id);
function probe(el, type) {
  let ran;
  el.addEventListener(type, () => { ran = false; queueMicrotask(() => ran = true); });
  el.addEventListener(type, () => { (seen[(window.phase || '') + type] ||= []).push(ran); });
}
for (const t of ['keydown','keypress','beforeinput','input','keyup','mousemove','mousedown','mouseup','click','focus','blur'])
  probe($('a'), t);
probe($('w'), 'wheel'); probe($('s'), 'dragstart'); probe($('t'), 'dragover'); probe($('t'), 'drop');
for (const t of ['dragover','dragenter']) $('t').addEventListener(t, e => e.preventDefault());
$('s').addEventListener('dragstart', e => e.dataTransfer.setData('text/plain', 'x'));
$('c').addEventListener('keydown', e => {
  if (e.key === 'l') e.preventDefault();
  if (e.key === 'o') Promise.resolve().then(() => e.preventDefault());
});
$('a').addEventListener('input', e => { (seen.values ||= []).push(e.target.value); });
// the control: an event dispatched by script runs no checkpoint between its listeners
probe(document.body, 'synthetic'); document.body.dispatchEvent(new Event('synthetic'));
const box = id => { const r = $(id).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
setInterval(() => fetch('/post', {method: 'POST', body: JSON.stringify({
  seen, prevented: $('c').value, x: window.mozInnerScreenX, y: window.mozInnerScreenY, dpr: devicePixelRatio,
  focus: document.hasFocus(), box: Object.fromEntries(['a','b','c','w','s','t'].map(i => [i, box(i)]))})}), 200);
</script>"""

state = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        state.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()


def ours(url):
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], humanize=False,
                             headless=True) as browser:
        page = browser.new_page()
        page.goto(url)
        page.click("#a")
        page.keyboard.press("a")
        page.keyboard.press("b")
        page.keyboard.insert_text("é")
        page.click("#c")
        page.keyboard.type("Hello World!")
        page.click("#b")
        page.hover("#w")
        page.mouse.wheel(0, 100)
        page.wait_for_timeout(500)
        page.mouse.wheel(0, -100)
        page.wait_for_timeout(500)
        page.drag_and_drop("#s", "#t")
        page.wait_for_timeout(1500)
        # focus and text asked by the client as a site's code would ask them: reported apart
        page.evaluate("() => { window.phase = 'code-'; document.activeElement.blur(); }")
        page.focus("#a")
        page.fill("#a", "z")
        page.wait_for_timeout(1000)


def retail(url):
    import ctypes
    from ctypes import wintypes as w
    sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "tests"))
    import _retail_reference as rr

    class MOUSE(ctypes.Structure):
        _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                    ("extra", ctypes.c_size_t)]

    class KEY(ctypes.Structure):
        _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD),
                    ("extra", ctypes.c_size_t)]

    class UNION(ctypes.Union):
        _fields_ = [("mi", MOUSE), ("ki", KEY)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", w.DWORD), ("u", UNION)]

    user32 = ctypes.windll.user32
    user32.SetProcessDPIAware()

    def send(item):
        if user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(INPUT)) != 1:
            raise OSError("SendInput refused")
        time.sleep(0.05)

    def mouse(flags, x=0, y=0, data=0):
        send(INPUT(0, UNION(mi=MOUSE(x, y, data & 0xFFFFFFFF, flags, 0, 0))))

    def move(name):
        x = (state["x"] + state["box"][name][0]) * state["dpr"]
        y = (state["y"] + state["box"][name][1]) * state["dpr"]
        sx, sy = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        for dx in (-6, -3, 0):
            mouse(0x8001, round((x + dx) * 65535 / (sx - 1)), round(y * 65535 / (sy - 1)))

    def click(name):
        move(name)
        mouse(0x0002)
        mouse(0x0004)
        time.sleep(0.6)

    def key_event(vk, flags=0):
        send(INPUT(1, UNION(ki=KEY(vk, user32.MapVirtualKeyW(vk, 0), flags, 0, 0))))

    def key(vk):
        key_event(vk)
        key_event(vk, 2)

    def type_text(text):
        for char in text:
            packed = user32.VkKeyScanW(ord(char))
            if packed & 0x100:
                key_event(0x10)
            key(packed & 0xFF)
            if packed & 0x100:
                key_event(0x10, 2)

    profile = tempfile.mkdtemp()
    prefs = {"browser.shell.checkDefaultBrowser": "false", "browser.aboutwelcome.enabled": "false",
             "browser.startup.homepage_override.mstone": '"ignore"', "datareporting.policy.dataSubmissionEnabled": "false",
             "browser.preonboarding.enabled": "false", "termsofuse.bypassNotification": "true"}
    pathlib.Path(profile, "user.js").write_text("".join('user_pref("%s", %s);\n' % p for p in prefs.items()))
    process = subprocess.Popen([str(rr.retail_executable()), "-no-remote", "-profile", profile,
                                "-width", "1000", "-height", "700", url])
    try:
        deadline = time.monotonic() + 90
        while "box" not in state:
            if time.monotonic() > deadline:
                raise TimeoutError("the retail page never posted")
            time.sleep(0.5)
        time.sleep(5)
        click("a")
        key(0x41)
        key(0x42)
        for flags in (4, 6):
            send(INPUT(1, UNION(ki=KEY(0, ord("é"), flags, 0, 0))))
        click("c")
        type_text("Hello World!")
        click("b")
        move("w")
        mouse(0x0800, data=-120)
        time.sleep(0.6)
        mouse(0x0800, data=120)
        time.sleep(0.6)
        move("s")
        mouse(0x0002)
        for step in ("s", "w", "t", "t"):
            move(step)
            time.sleep(0.2)
        mouse(0x0004)
        time.sleep(2)
        print("retail focus", state.get("focus"), flush=True)
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    {"ours": ours, "retail": retail}[sys.argv[1]](url)
    seen = state.get("seen", {})
    values = seen.pop("values", [])
    for name in ("keydown", "keypress", "beforeinput", "input", "keyup", "mousemove", "mousedown", "mouseup", "click",
                 "wheel", "focus", "blur", "dragstart", "dragover", "drop", "synthetic",
                 "code-focus", "code-blur", "code-beforeinput", "code-input"):
        got = seen.get(name, [])
        print("ROW %s n=%d true=%d false=%d" % (name, len(got), got.count(True), got.count(False)), flush=True)
    print("VALUES", json.dumps(values), "PREVENTED_FIELD", json.dumps(state.get("prevented")), flush=True)


if __name__ == "__main__":
    main()
