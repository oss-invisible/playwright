"""Which WebAuthn request takes the focus of its page on retail Firefox 162.0.2, and what starts it.

One browser, one page. Each case is one request: its shape (the options) and its trigger (the script alone, inside the handler of a real click, or
3 s after a real click). The page records blur, focus and document.hasFocus(); this script records the foreground window and the Windows dialog.

    python probe/wa_focus.py --arm normal|marionette --out FILE [--reps 3]
    python probe/wa_focus.py --arm quiet|click|alt|quiet-after --out FILE [--reps 3]

The last four are one variable, on a Marionette session each: the input this desktop received before the request. quiet: none at all. click: a
real click on the page starts the request, nothing else. alt: an ALT press to the window before the script starts it. quiet-after: none again, in a
new browser on the same desktop.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = r"""<!doctype html><meta charset="utf-8"><title>wa-focus</title>
<style>html,body{margin:0;height:100%}#go{width:100%;height:100%;font-size:40px}</style>
<button id="go">go</button>
<script>
const rnd = (n) => crypto.getRandomValues(new Uint8Array(n));
const now = () => performance.now();
const after = (ms) => new Promise((r) => setTimeout(r, ms));
function request(shape, signal) {
  if (shape.startsWith("create")) {
    const pk = {rp: {name: "t", id: location.hostname}, user: {id: rnd(32), name: "u", displayName: "u"}, challenge: rnd(32),
                pubKeyCredParams: [{type: "public-key", alg: -7}, {type: "public-key", alg: -257}], timeout: 60000};
    if (shape === "create-platform") pk.authenticatorSelection = {authenticatorAttachment: "platform", userVerification: "required"};
    if (shape === "create-cross") pk.authenticatorSelection = {authenticatorAttachment: "cross-platform"};
    return navigator.credentials.create({publicKey: pk, signal});
  }
  const pk = {rpId: location.hostname, challenge: rnd(32), timeout: 60000};
  if (shape === "get-internal") { pk.userVerification = "required"; pk.allowCredentials = [{type: "public-key", id: rnd(32), transports: ["internal"]}]; }
  return navigator.credentials.get({publicKey: pk, signal});
}
async function run(c) {
  const events = [], focusBefore = document.hasFocus();
  let called = 0, calledAt = 0, activation = false, done = null, message = "", promise = null;
  const note = (name) => events.push([name, now()]);
  const onBlur = (e) => { if (e.target === window) note("blur"); };
  const onFocus = (e) => { if (e.target === window) note("focus"); };
  addEventListener("blur", onBlur); addEventListener("focus", onFocus);
  const one = new AbortController();
  const go = () => {
    called = now(); calledAt = Date.now(); activation = navigator.userActivation.isActive;
    promise = request(c.shape, one.signal).then(() => { done = "resolved"; note("resolved"); }, (e) => { done = e.name; message = e.message; note("rejected:" + e.name); });
  };
  if (c.trigger === "script") go();
  else await new Promise((resolve) => {
    const button = document.getElementById("go");
    button.onclick = () => { button.onclick = null; if (c.trigger === "click") { go(); resolve(); } else setTimeout(() => { go(); resolve(); }, 3000); };
    fetch("/armed", {cache: "no-store"});
  });
  let lost = null;
  while (now() - called < 6000) { if (lost === null && !document.hasFocus()) lost = now() - called; await after(25); }
  const held = !document.hasFocus(), pendingAt6s = done === null;
  note("abort"); one.abort(); await promise; await after(800);
  removeEventListener("blur", onBlur); removeEventListener("focus", onFocus);
  return {focusBefore, activation, lost, held, pendingAt6s, outcome: done, message, calledAt, focusAfter: document.hasFocus(),
          events: events.map((e) => [e[0], Math.round(e[1] - called)])};
}
(async () => {
  for (;;) {
    const c = await (await fetch("/next", {cache: "no-store"})).json();
    if (!c) break;
    let row;
    try { row = await run(c); } catch (e) { row = {error: e.name + ": " + e.message}; }
    await fetch("/result", {method: "POST", body: JSON.stringify(row)});
  }
})();
</script>"""

SHAPES = ("create-default", "create-platform", "create-cross", "get-default", "get-internal")
TRIGGERS = ("script", "click", "click-then-3s")


class Box:
    def __init__(self) -> None:
        self.cases: queue.Queue = queue.Queue()
        self.results: queue.Queue = queue.Queue()
        self.loaded, self.armed = threading.Event(), threading.Event()


def serve(box: Box) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send(self, body: bytes, kind: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/next":
                box.loaded.set()
                self._send(json.dumps(box.cases.get()).encode(), "application/json")
            elif self.path == "/armed":
                box.armed.set()
                self._send(b"ok", "text/plain")
            elif self.path == "/":
                self._send(PAGE.encode(), "text/html; charset=utf-8")
            else:
                self._send(b"", "text/plain")

        def do_POST(self) -> None:
            box.results.put(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self._send(b"ok", "text/plain")

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ---------------------------------------------------------------- the Windows desktop

user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
user32.GetForegroundWindow.restype = wintypes.HWND
kernel32.OpenProcess.restype = wintypes.HANDLE


def describe(hwnd) -> dict:
    kind, title, pid = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256), wintypes.DWORD()
    user32.GetClassNameW(wintypes.HWND(hwnd), kind, 256)
    user32.GetWindowTextW(wintypes.HWND(hwnd), title, 256)
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    exe = ""
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if handle:
        path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, path, ctypes.byref(size)):
            exe = os.path.basename(path.value)
        kernel32.CloseHandle(wintypes.HANDLE(handle))
    return {"hwnd": int(hwnd), "pid": pid.value, "exe": exe, "class": kind.value, "title": title.value[:60]}


def windows() -> list:
    found: list = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def one(hwnd, _):
        if user32.IsWindowVisible(wintypes.HWND(hwnd)):
            found.append(describe(hwnd))
        return True

    user32.EnumWindows(proc(one), 0)
    return found


def desktop() -> tuple:
    front = user32.GetForegroundWindow()
    name = "none"
    if front:
        seen = describe(front)
        name = "%s|%s" % (seen["exe"], seen["class"])
    dialog = any(w["exe"].lower() == "credentialuibroker.exe" for w in windows())
    return name, dialog


class Watch(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.changes: list = []
        self.stop = threading.Event()

    def run(self) -> None:
        last = None
        while not self.stop.is_set():
            seen = desktop()
            if seen != last:
                last = seen
                self.changes.append([int(time.time() * 1000), seen[0], seen[1]])
            time.sleep(0.02)


def page_window():
    for w in windows():
        if w["class"] == "MozillaWindowClass" and "wa-focus" in w["title"]:
            return w["hwnd"]
    return None


INPUT = {"alt": True}  # an ALT press before each case


def front() -> str:
    if not INPUT["alt"]:
        return desktop()[0]  # nothing sent to the desktop
    target = page_window()
    if target is None:
        return "no window"
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 0x0002, 0)
    user32.ShowWindow(wintypes.HWND(target), 9)
    user32.SetForegroundWindow(wintypes.HWND(target))
    time.sleep(0.5)
    return desktop()[0]


def click() -> None:
    target = wintypes.HWND(page_window())
    rect = wintypes.RECT()
    user32.GetClientRect(target, ctypes.byref(rect))
    point = wintypes.POINT(rect.right // 2, rect.bottom // 2)
    user32.ClientToScreen(target, ctypes.byref(point))
    user32.SetCursorPos(point.x, point.y)
    time.sleep(0.2)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.09)
    user32.mouse_event(0x0004, 0, 0, 0, 0)


def close_dialogs() -> None:
    for pid in {w["pid"] for w in windows() if w["exe"].lower() == "credentialuibroker.exe"}:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
    time.sleep(0.8)


# ---------------------------------------------------------------- the cases

ARM_CASES = ""  # the one trigger of an input arm


def drive(box: Box, reps: int) -> list:
    if not box.loaded.wait(90):
        raise RuntimeError("the page did not load")
    time.sleep(3)
    cases = [{"shape": "create-default", "trigger": "script", "rep": -1}]  # the first dialog of a machine is slow: not counted
    cases += [{"shape": s, "trigger": t, "rep": r} for r in range(reps) for t in TRIGGERS for s in SHAPES]
    if ARM_CASES:
        cases = [{"shape": s, "trigger": ARM_CASES, "rep": r} for r in range(reps) for s in ("create-default", "get-default")]
    rows = []
    for case in cases:
        close_dialogs()
        before = front()
        box.armed.clear()
        watch = Watch()
        watch.start()
        box.cases.put(case)
        if case["trigger"] != "script":
            if not box.armed.wait(20):
                raise RuntimeError("the page did not arm the button")
            time.sleep(0.3)
            click()
        row = box.results.get(timeout=60)
        watch.stop.set()
        watch.join(10)
        zero = row.get("calledAt", 0)
        up = [c for c in watch.changes if c[2]]
        row.update(case, frontBefore=before, dialogAt=up[0][0] - zero if up else None,
                   desktop=[[c[0] - zero, c[1], c[2]] for c in watch.changes])
        rows.append(row)
        lost = row.get("lost")
        print("CASE", case["rep"], case["trigger"], case["shape"], "activation=%s" % row.get("activation"), "pendingAt6s=%s" % row.get("pendingAt6s"),
              "outcome=%s" % row.get("outcome"), "dialogAt=%s" % row["dialogAt"], "focusLostAt=%s" % (None if lost is None else round(lost)),
              "heldAt6s=%s" % row.get("held"), "events=%s" % row.get("events"), "front=%s" % before,
              "frontWhileDialog=%s" % sorted({c[1] for c in up if c[0] - zero < 6000}), row.get("error", ""), flush=True)
    box.cases.put(None)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=("normal", "marionette", "quiet", "click", "alt", "quiet-after"), required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--reps", type=int, default=3)
    args = parser.parse_args()
    user32.SetProcessDPIAware()
    timeout = wintypes.DWORD()
    user32.SystemParametersInfoW(0x2000, 0, ctypes.byref(timeout), 0)
    print("MACHINE foreground lock timeout ms", timeout.value, flush=True)
    box = Box()
    server = serve(box)
    url = "http://localhost:%d/" % server.server_address[1]
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
    import _retail_reference as retail

    executable = retail.retail_executable()
    global ARM_CASES
    if args.arm not in ("normal", "marionette"):
        INPUT["alt"] = args.arm == "alt"
        ARM_CASES = "click" if args.arm == "click" else "script"
    if args.arm != "normal":
        with retail.RetailSession(executable, 1.0, reads_focus=True) as session:
            retail.RetailDriver(session).goto(url)
            rows = drive(box, args.reps)
    else:
        profile = Path(tempfile.mkdtemp(prefix="wa-focus-"))
        prefs = dict(retail.PROFILE_PREFS, **retail.RETAIL_FOCUS_PREFS)
        (profile / "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()), encoding="utf-8")
        browser = subprocess.Popen([str(executable), "-profile", str(profile), "-no-remote", "-wait-for-browser", "-width", "900", "-height", "700", url],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            rows = drive(box, args.reps)
        finally:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(browser.pid)], capture_output=True)
            time.sleep(2)
            shutil.rmtree(profile, ignore_errors=True)
    close_dialogs()
    server.shutdown()
    Path(args.out).write_text(json.dumps({"arm": args.arm, "rows": rows}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
