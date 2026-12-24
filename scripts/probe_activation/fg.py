"""Probe: popup windows opened and closed by our browser (headless=False), with no other application, with a window of another process brought in front
before the popup opens and before it closes, and only before it closes. A miss is a page that never hears the focus or blur of the switch."""
import contextlib
import ctypes
import glob
import os
import sys
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
from _focus_evidence import _desktop_windows, focus_evidence  # noqa: E402
from _foreign_window import foreign_window  # noqa: E402

ROUNDS = 40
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

    misses = {"open": 0, "close": 0}
    asked = {"open": 0, "close": 0}
    with contextlib.ExitStack() as scope:
        other_app = scope.enter_context(foreign_window()) if name != "none" else None
        focus = scope.enter_context(focus_evidence("fg"))
        browser = scope.enter_context(InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], humanize=False))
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
            print("  desktop foreground: %s" % foreground_of_this_desktop())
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
            if name == "foreign":
                other_app.front()
            page.keyboard.press("Enter")
            asked["open"] += 1
            opened = heard(("popup", "focus"), ("opener", "blur"))
            if not opened:
                missed("open", turn, before)
            page.evaluate("window.__keys = []")
            before = sizes(focus.folder)
            if other_app is not None:
                other_app.front()
            for other in context.pages:
                if other != page:
                    other.close()
            if opened:
                asked["close"] += 1
                if not heard(("opener", "focus")):
                    missed("close", turn, before)
            if turn % 10 == 9:
                print("PROGRESS %s %d open=%d close=%d" % (name, turn + 1, misses["open"], misses["close"]), flush=True)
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
    for name in ("none", "foreign", "foreign-at-close"):
        try:
            arm(name, "http://127.0.0.1:%d/" % server.server_address[1])
        except Exception as error:      # noqa: BLE001  the other arms still say their counts
            print("ARM %s failed: %r" % (name, error), flush=True)


if __name__ == "__main__":
    main()
