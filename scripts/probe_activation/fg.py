"""Probe: popup windows opened and closed by our hidden browser, alone, with another process taking the foreground of the visible desktop, and with a
visible browser beside it. A miss is a page that never hears the focus or blur of the switch."""
import ctypes
import glob
import os
import random
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
from _focus_evidence import _desktop_windows, focus_evidence  # noqa: E402

ROUNDS = 200
WAIT_S = 5.0
SHOWN = 8
PAGE = b"""<!doctype html><meta charset=utf-8><title>opener</title><button id=b>open</button>
<script>
window.__keys = [];
function listen(w, name) {
  for (const type of ['focus', 'blur'])
    w.addEventListener(type, e => { if (e.target === w) window.__keys.push([name, type]); }, true);
}
listen(window, 'opener');
document.getElementById('b').addEventListener('keydown', e => {
  if (e.key !== 'Enter' || e.repeat) return;
  e.preventDefault();
  listen(window.open('', '_blank', 'width=300,height=200'), 'popup');
});
</script>
"""


def churn():
    """A window of the visible desktop created, brought to the front and destroyed, over and over."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + [ctypes.c_int] * 4 + [
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.GetForegroundWindow.restype = wintypes.HWND
    for name in ("SetForegroundWindow", "DestroyWindow"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    message, made, front, last = wintypes.MSG(), 0, 0, time.time()
    print("READY", flush=True)
    while True:
        window = user32.CreateWindowExW(0, "STATIC", "churn", 0x10CF0000, 50, 50, 300, 200, None, None, None, None)
        user32.keybd_event(0x12, 0, 0, 0)     # an ALT tap: the process that sent the last input may take the foreground
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(window)
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            user32.DispatchMessageW(ctypes.byref(message))
        made += 1
        front += user32.GetForegroundWindow() == window
        time.sleep(0.01)
        user32.DestroyWindow(window)
        time.sleep(random.uniform(0.02, 0.05))
        if time.time() - last > 15:
            last = time.time()
            print("CHURN made=%d was_front=%d" % (made, front), flush=True)


def visible():
    """Another browser, shown on the visible desktop, opening and closing windows."""
    from invisible_playwright import InvisiblePlaywright

    made, last = 0, time.time()
    with InvisiblePlaywright(seed=7, binary_path=os.environ["FF"], headless=False, humanize=False) as browser:
        while True:
            context = browser.new_context()
            page = context.new_page()
            page.set_content("<p>x</p>")
            page.bring_to_front()
            context.close()
            made += 1
            if made == 1:
                print("READY", flush=True)
            if time.time() - last > 15:
                last = time.time()
                print("VISIBLE windows=%d" % made, flush=True)


def foreground_of_this_desktop():
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    window = user32.GetForegroundWindow()
    kind, pid = ctypes.create_unicode_buffer(128), wintypes.DWORD()
    if window:
        user32.GetClassNameW(wintypes.HWND(window), kind, 128)
        user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(pid))
    return "hwnd=%s class=%s pid=%d" % (window, kind.value, pid.value)


def sizes(folder):
    return {path: os.path.getsize(path) for path in glob.glob(os.path.join(folder, "focus*"))}


def since(folder, before):
    lines = []
    for path in sorted(glob.glob(os.path.join(folder, "focus*"))):
        with open(path, "rb") as log:
            log.seek(before.get(path, 0))
            for line in log.read().decode("utf-8", "replace").splitlines():
                if "[Parent " in line and ("D/Focus" in line or any(
                        word in line for word in ("WM_ACTIVATE", "WM_NCACTIVATE", "WM_SETFOCUS", "WM_KILLFOCUS", "WM_SHOWWINDOW"))):
                    lines.append(line[:300])
    return lines[-80:]


def arm(name, site):
    from invisible_playwright import InvisiblePlaywright

    helper = None
    if name != "alone":
        helper = subprocess.Popen([sys.executable, __file__, name], stdout=subprocess.PIPE, text=True)
        assert helper.stdout.readline().strip() == "READY", "the helper did not start"
        said = []
        threading.Thread(target=lambda: said.extend(helper.stdout), daemon=True).start()
    misses = {"open": 0, "close": 0}
    asked = {"open": 0, "close": 0}
    try:
        with focus_evidence("fg") as focus, InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], humanize=False) as browser:
            context = browser.new_context()
            page = context.new_page()
            page.goto(site)

            def heard(*wanted):
                end = time.time() + WAIT_S
                while True:
                    keys = page.evaluate("window.__keys")
                    if all(list(w) in keys for w in wanted):
                        return True
                    if time.time() > end:
                        return False
                    page.wait_for_timeout(20)

            def missed(kind, turn, before):
                misses[kind] += 1
                if misses[kind] > SHOWN:
                    return
                print("MISS %s %s round=%d heard=%r" % (name, kind, turn, page.evaluate("window.__keys")))
                print("  visible desktop foreground: %s" % foreground_of_this_desktop())
                for desktop in focus.desktops:
                    for line in _desktop_windows(desktop._handle):
                        print("  " + line)
                for line in since(focus.folder, before):
                    print("  | " + line)
                sys.stdout.flush()

            for turn in range(ROUNDS):
                page.bring_to_front()
                page.evaluate("document.getElementById('b').focus(); window.__keys = [];")
                before = sizes(focus.folder)
                page.keyboard.press("Enter")
                asked["open"] += 1
                opened = heard(("popup", "focus"), ("opener", "blur"))
                if not opened:
                    missed("open", turn, before)
                page.evaluate("window.__keys = []")
                before = sizes(focus.folder)
                for other in context.pages:
                    if other != page:
                        other.close()
                if opened:
                    asked["close"] += 1
                    if not heard(("opener", "focus")):
                        missed("close", turn, before)
                if turn % 50 == 49:
                    print("PROGRESS %s %d open=%d close=%d" % (name, turn + 1, misses["open"], misses["close"]), flush=True)
    finally:
        if helper is not None:
            time.sleep(0.2)
            helper.kill()
            print("HELPER %s: %s" % (name, said[-1].strip() if said else "nothing said"))
    print("SUMMARY %s open_missed=%d/%d close_missed=%d/%d" % (name, misses["open"], asked["open"], misses["close"], asked["close"]), flush=True)


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("visible desktop foreground at start: %s" % foreground_of_this_desktop(), flush=True)
    for name in ("alone", "churn", "visible"):
        try:
            arm(name, "http://127.0.0.1:%d/" % server.server_address[1])
        except Exception as error:      # noqa: BLE001  the other arms still say their counts
            print("ARM %s failed: %r" % (name, error), flush=True)


if __name__ == "__main__":
    {"churn": churn, "visible": visible}.get(sys.argv[1] if len(sys.argv) > 1 else "", main)()
