"""The times and the order of events of WebAuthn create()/get() and abort(), the same page on retail Firefox 162.0.2 and on ours.

The page measures itself and posts the record to the server of this script, so no driver call is inside a measurement. One browser per process.

    python probe/wa_times.py --arm retail|ours --label NAME --out FILE [--reps 25]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = r"""<!doctype html><meta charset="utf-8"><title>p</title><script>
const REPS = %REPS%;
const bytes = () => crypto.getRandomValues(new Uint8Array(32));
const request = (kind, signal) => kind === "create"
  ? navigator.credentials.create({signal, publicKey: {rp: {name: "t", id: location.hostname}, user: {id: bytes(), name: "u", displayName: "u"},
      challenge: bytes(), pubKeyCredParams: [{type: "public-key", alg: -7}], timeout: 60000}})
  : navigator.credentials.get({signal, publicKey: {challenge: bytes(), rpId: location.hostname, timeout: 60000}});
const now = () => performance.now();
const after = (ms) => new Promise((r) => setTimeout(r, ms));
const ping = () => fetch("/ping", {cache: "no-store"}).then((r) => r.text());
const timedPing = async () => { const t = now(); await ping(); return now() - t; };
// the window of the browser in front again (the dialog of Windows Hello took it), and the page focused
const focus = async () => { await fetch("/focus", {cache: "no-store"}); const t = now();
  while (!document.hasFocus() && now() - t < 3000) await after(50); await after(300); return document.hasFocus(); };

// abort() and a new request in the same task: the order of what follows and the time of each, from the abort
async function sameTask(kind) {
  const focused = await focus();
  const log = [], mark = (name) => log.push([name, now()]);
  const one = new AbortController(), two = new AbortController();
  const c0 = now(); const p1 = request(kind, one.signal); const createCall = now() - c0;
  const first = p1.then(() => mark("first:resolved"), (e) => mark("first:" + e.name));
  await after(200);
  one.signal.addEventListener("abort", () => mark("abort-event"));
  const a0 = now(); one.abort(); const a1 = now(); mark("abort-returned");
  queueMicrotask(() => mark("microtask"));
  setTimeout(() => mark("timeout0"), 0);
  const focusAtSecond = document.hasFocus(); let message = "";
  const b0 = now(); const p2 = request(kind, two.signal); const secondCall = now() - b0;
  let done = null;
  const second = p2.then(() => { done = "resolved"; mark("second:resolved"); }, (e) => { done = e.name; message = e.message; mark("second:" + e.name); });
  const fetched = ping().then(() => mark("fetch"));
  await Promise.race([second, after(1000)]);
  const outcome = done || "pending";
  two.abort(); await second; await first; await fetched;
  const times = {}; for (const [name, t] of log) times[name] = t - a0;
  return {focused, focusAtSecond, message, createCall, abortCall: a1 - a0, secondCall, outcome, order: log.slice().sort((x, y) => x[1] - y[1]).map((x) => x[0]), times};
}

// one request which waits, then abort(): the blur and focus events of the window and document.hasFocus() in both halves
async function waits(kind) {
  const focused = await focus();
  const events = [];
  let t0 = now();
  const note = (name) => events.push([name, now() - t0]);
  const onBlur = (e) => { if (e.target === window) note("blur"); };
  const onFocus = (e) => { if (e.target === window) note("focus"); };
  const onVis = () => note("visibility:" + document.visibilityState);
  addEventListener("blur", onBlur); addEventListener("focus", onFocus); document.addEventListener("visibilitychange", onVis);
  const one = new AbortController();
  const samples = [];
  let done = null, message = "";
  t0 = now();
  const p = request(kind, one.signal).then(() => { done = "resolved"; note("resolved"); }, (e) => { done = e.name; message = e.message; note("rejected:" + e.name); });
  for (const at of [0, 10, 25, 50, 100, 200, 400, 800, 1600]) {
    const wait = at - (now() - t0); if (wait > 0) await after(wait);
    samples.push([String(at), document.hasFocus(), done]);
  }
  const aborted = now() - t0; note("abort"); one.abort(); await p;
  for (const at of [0, 10, 25, 50, 100, 200, 400, 800]) {
    const wait = aborted + at - (now() - t0); if (wait > 0) await after(wait);
    samples.push(["+" + at, document.hasFocus()]);
  }
  removeEventListener("blur", onBlur); removeEventListener("focus", onFocus); document.removeEventListener("visibilitychange", onVis);
  return {focused, outcome: done, message, events, samples};
}

// abort(), then a fetch right after it (does the parent wait in the cancel?), then a new request which waits, then its own abort
async function apart(kind) {
  const focused = await focus();
  const one = new AbortController(), two = new AbortController();
  const first = request(kind, one.signal).then(() => "resolved", (e) => e.name);
  await after(200);
  const fetchBase = await timedPing();
  await after(20);
  const fetchControl = await timedPing();  // a second fetch with no abort(): what the connection alone costs
  await after(20);
  const a0 = now(); one.abort(); const abortCall = now() - a0;
  const fetchAfter = await timedPing();
  const firstName = await first;
  await after(100);
  let done = null, at = 0;
  const second = request(kind, two.signal).then(() => { done = "resolved"; at = now(); }, (e) => { done = e.name; at = now(); });
  await Promise.race([second, after(500)]);
  const outcome = done || "pending";
  const b0 = now(); two.abort(); const secondAbortCall = now() - b0;
  await second;
  return {focused, abortCall, fetchBase, fetchControl, fetchAfter, first: firstName, outcome, rejectedAfterAbort: at - b0, secondAbortCall, secondName: done};
}

// abort() before the dialog is up, and a new request in the same task: when it ends, and what the page reads after
async function early(kind, ms) {
  const focused = await focus();
  const events = [];
  let t0 = now();
  const note = (name) => events.push([name, now() - t0]);
  const onBlur = (e) => { if (e.target === window) note("blur"); };
  const onFocus = (e) => { if (e.target === window) note("focus"); };
  addEventListener("blur", onBlur); addEventListener("focus", onFocus);
  const one = new AbortController(), two = new AbortController();
  let done = null, message = "", at = 0;
  t0 = now();
  const p1 = request(kind, one.signal).then(() => note("first:resolved"), (e) => note("first:" + e.name));
  await after(ms);
  const blurredBefore = !document.hasFocus();
  const a0 = now() - t0; one.abort(); note("abort");
  const p2 = request(kind, two.signal).then(() => { done = "resolved"; at = now() - t0; },
    (e) => { done = e.name; message = e.message; at = now() - t0; note("second:" + e.name); });
  await Promise.race([p2, after(1500)]);
  await after(1500);
  const outcome = done || "pending", secondMs = done ? at - a0 : null;
  two.abort(); await p2; await p1;
  await after(500);
  removeEventListener("blur", onBlur); removeEventListener("focus", onFocus);
  return {focused, ms, blurredBefore, outcome, secondMs, message, events};
}

(async () => {
  const record = {ua: navigator.userAgent, rows: []};
  try {
    await timedPing(); await after(1000);
    for (let i = 0; i < REPS; i++) {
      for (const kind of ["create", "get"]) {
        for (const ms of [20, 70]) {
          record.rows.push(Object.assign({kind, case: "early", rep: i}, await early(kind, ms)));
          await after(500);
        }
      }
    }
  } catch (e) { record.error = e.name + ": " + e.message; }
  await fetch("/result", {method: "POST", body: JSON.stringify(record)});
})();
</script>"""


class Box:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.record = None
        self.want_focus, self.focused = threading.Event(), threading.Event()


def serve(box: Box, reps: int) -> ThreadingHTTPServer:
    page = PAGE.replace("%REPS%", str(reps)).encode()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True   # headers and body are two writes: Nagle and a delayed ACK would add 40 ms of their own
        wbufsize = 65536

        def _send(self, body: bytes, kind: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/focus":
                box.focused.clear()
                box.want_focus.set()
                box.focused.wait(10)
                self._send(b"ok", "text/plain")
            elif self.path.startswith("/ping"):
                self._send(b"ok", "text/plain")
            elif self.path == "/":
                self._send(page, "text/html; charset=utf-8")
            else:
                self._send(b"", "text/plain")

        def do_POST(self) -> None:
            box.record = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self._send(b"ok", "text/plain")
            box.done.set()

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=("retail", "ours"), required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--reps", type=int, default=25)
    args = parser.parse_args()
    box = Box()
    server = serve(box, args.reps)
    url = "http://localhost:%d/" % server.server_address[1]
    started = time.time()
    if args.arm == "retail":
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
        import _retail_reference as retail

        with retail.RetailSession(retail.retail_executable(), 1.0, reads_focus=True) as session:
            retail.RetailDriver(session).goto(url)
            pump(box, lambda: time.sleep(0.05))
    else:
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], headless=True, locale="en-US",
                                 timezone="America/New_York") as browser:
            page = browser.new_page()
            page.goto(url, timeout=60_000)
            pump(box, lambda: page.wait_for_timeout(50))
    server.shutdown()
    if box.record is None:
        print(args.label, "NO RECORD after %.0f s" % (time.time() - started))
        return 1
    box.record["label"] = args.label
    Path(args.out).write_text(json.dumps(box.record), encoding="utf-8")
    summarise(box.record)
    return 0


FRONT = {}


def bring_to_front() -> None:
    """The browser window in front of the runner's desktop again: what a person does by closing the dialog."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.windll.user32
    u32.GetForegroundWindow.restype = wintypes.HWND

    def cls(handle) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        u32.GetClassNameW(wintypes.HWND(handle), buffer, 256)
        return buffer.value

    front = u32.GetForegroundWindow()
    name = cls(front) if front else "none"
    FRONT[name] = FRONT.get(name, 0) + 1
    if name == "MozillaWindowClass":
        return
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        if u32.IsWindowVisible(wintypes.HWND(handle)) and cls(handle) == "MozillaWindowClass":
            found.append(handle)
        return True

    u32.EnumWindows(each, 0)
    for handle in found[:1]:
        u32.keybd_event(0x12, 0, 0, 0)   # an ALT press lets SetForegroundWindow through
        u32.keybd_event(0x12, 0, 2, 0)
        u32.ShowWindow(wintypes.HWND(handle), 9)
        u32.SetForegroundWindow(wintypes.HWND(handle))


def pump(box, wait) -> None:
    deadline = time.time() + 900
    while not box.done.is_set() and time.time() < deadline:
        if box.want_focus.is_set():
            box.want_focus.clear()
            bring_to_front()
            box.focused.set()
        wait()
    print("foreground window before each measurement", FRONT)


def _spread(values) -> str:
    if not values:
        return "-"
    s = sorted(values)
    return "%.1f [%.1f..%.1f] max %.1f" % (s[len(s) // 2], s[len(s) // 10], s[(len(s) * 9) // 10], s[-1])


def summarise(record) -> None:
    label = record["label"]
    print(label, record["ua"], "rows", len(record["rows"]), record.get("error", ""))
    for r in record["rows"]:
        print(label, r["kind"], "rep", r["rep"], "ms", r["ms"], r["outcome"], "second after abort", None if r["secondMs"] is None else round(r["secondMs"]),
              "blurredBefore", r["blurredBefore"], " ".join("%s@%d" % (e[0], round(e[1])) for e in r["events"]))
    for kind in ("create", "get"):
        for case in ():
            rows = [r for r in record["rows"] if r["kind"] == kind and r["case"] == case]
            if not rows:
                continue
            count = {}
            for r in rows:
                count[r["outcome"]] = count.get(r["outcome"], 0) + 1
            print(label, kind, case, "outcome", count, "focused", sum(1 for r in rows if r.get("focused")), "of", len(rows))
            messages = {}
            for r in rows:
                messages[r.get("message", "")] = messages.get(r.get("message", ""), 0) + 1
            print(label, kind, case, "messages", messages)
            if case == "waits":
                sequences = {}
                for r in rows:
                    key = ">".join(e[0] for e in r["events"])
                    sequences[key] = sequences.get(key, 0) + 1
                for key, n in sorted(sequences.items(), key=lambda kv: -kv[1])[:4]:
                    print(label, kind, case, "events", n, key)
                for name in sorted({e[0] for r in rows for e in r["events"]}):
                    print(label, kind, case, "t(%s)" % name, _spread([e[1] for r in rows for e in r["events"] if e[0] == name]))
                for at in [x[0] for x in rows[0]["samples"]]:
                    print(label, kind, case, "hasFocus at", at, "true", sum(1 for r in rows for x in r["samples"] if x[0] == at and x[1]), "of", len(rows))
                continue
            if case == "sameTask":
                print(label, kind, case, "focusAtSecond", sum(1 for r in rows if r.get("focusAtSecond")), "of", len(rows))
            if case == "sameTask":
                orders = {}
                for r in rows:
                    key = ">".join(r["order"])
                    orders[key] = orders.get(key, 0) + 1
                for key, n in sorted(orders.items(), key=lambda kv: -kv[1])[:4]:
                    print(label, kind, case, "order", n, key)
                for name in ("createCall", "abortCall", "secondCall"):
                    print(label, kind, case, name, _spread([r[name] for r in rows]))
                names = sorted({n for r in rows for n in r["times"]})
                for name in names:
                    print(label, kind, case, "t(%s)" % name, _spread([r["times"][name] for r in rows if name in r["times"]]))
            else:
                for name in ("abortCall", "fetchBase", "fetchControl", "fetchAfter", "secondAbortCall", "rejectedAfterAbort"):
                    print(label, kind, case, name, _spread([r[name] for r in rows]))
                print(label, kind, case, "fetchAfter-fetchBase", _spread([r["fetchAfter"] - r["fetchBase"] for r in rows]))


if __name__ == "__main__":
    sys.exit(main())
