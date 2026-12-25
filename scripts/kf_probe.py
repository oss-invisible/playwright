"""Study probe, not a test: who puts the opener back in front while its popup is open (a popup window, Enter held 400 ms).

    kf_probe.py --arm NAME --seconds S --conditions plain,foreign[,neighbors] --out DIR
    kf_probe.py --retail --arm retail --seconds S --conditions plain,foreign --out DIR

A round is the round of tests/test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e.py. ``foreign``: before each round
a window of another process takes the foreground; on even rounds it goes away 150 ms later ("leaves"), on odd rounds it stays
("stays"). ``neighbors``: three copies of the plain condition run at once. No verdict: the output is out/summary.json.
"""
import argparse
import collections
import ctypes
import datetime
import json
import os
import queue
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<!doctype html><meta charset=utf-8><title>opener</title><body style="margin:0"><button id=b>open</button>
<script>
window.__features = '';
window.__keys = [];
function listen(w, name) {
  const note = e => window.__keys.push([name, e.type, e.timeStamp + w.performance.timeOrigin]);
  for (const type of ['keydown', 'keyup'])
    w.addEventListener(type, note, true);
  for (const type of ['focus', 'blur'])
    w.addEventListener(type, e => { if (e.target === w) note(e); }, true);
}
listen(window, 'opener');
document.getElementById('b').addEventListener('keydown', e => {
  if (e.key !== 'Enter' || e.repeat) return;
  e.preventDefault();
  window.__popup = window.open('', '_blank', window.__features);
  listen(window.__popup, 'popup');
});
</script>
"""
FEATURES = "width=300,height=200"
HOLD = 400
KEPT_PER_JOB = 6

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
user32.GetAncestor.argtypes, user32.GetAncestor.restype = [ctypes.c_void_p, wintypes.UINT], ctypes.c_void_p


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t), ("pad", ctypes.c_uint64)]


class _IN(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("ki", _KI)]


def own_input():
    """A process that has just sent input may take the foreground: an unassigned virtual key, down and up."""
    for flags in (0, 2):
        event = _IN(1, _KI(0xE8, 0, flags, 0, 0, 0))
        user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))


def take_front(hwnd):
    own_input()
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    return user32.GetForegroundWindow() == hwnd


def front_info():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return [None, None, ""]
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name = ctypes.create_unicode_buffer(80)
    user32.GetClassNameW(hwnd, name, 80)
    return [hwnd, pid.value, name.value]


def thief_main():
    import tkinter

    user32.SystemParametersInfoW(0x2001, 0, None, 2)
    root = tkinter.Tk()
    root.title("kf-thief")
    root.geometry("220x140+1500+800")
    commands = queue.Queue()
    threading.Thread(target=lambda: [commands.put(line.strip()) for line in sys.stdin] and None, daemon=True).start()

    def poll():
        try:
            command = commands.get_nowait()
        except queue.Empty:
            command = None
        if command == "steal":
            root.deiconify()
            root.update()
            ok = take_front(user32.GetAncestor(root.winfo_id(), 2))
            print(json.dumps(ok), flush=True)
        elif command == "leave":
            root.iconify()
            root.update()
            print("true", flush=True)
        root.after(5, poll)

    poll()
    root.mainloop()


class Thief:
    def __init__(self):
        self.process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--thief"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True)

    def ask(self, command):
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())

    def close(self):
        self.process.kill()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_address[1]


def classify(keys):
    """What the two pages heard, and the three ways it can be wrong."""
    first = {}
    for who, type_, ts in keys:
        first.setdefault((who, type_), ts)
    ups = [(who, ts) for who, type_, ts in keys if type_ == "keyup"]
    popup_focus = first.get(("popup", "focus"))
    back = popup_focus is not None and any(w == "opener" and t == "focus" and ts > popup_focus for w, t, ts in keys)
    judged = bool(ups) and ups[0][0] == "opener" and any(w == "opener" and t == "blur" and ts < ups[0][1] for w, t, ts in keys)
    return {"popup_focus": popup_focus is not None, "opener_back": back, "test_red": judged,
            "popup_blur": ("popup", "blur") in first, "keyup_to": [u[0] for u in ups],
            "keydown": sum(1 for k in keys if k[1] == "keydown")}


class Logs:
    """The MOZ_LOG files of the browser (traced jobs): the slice of the parent process written during a round."""

    def __init__(self, folder):
        self.folder = folder
        self.sizes = {}

    def mark(self):
        if self.folder:
            self.sizes = {n: os.path.getsize(os.path.join(self.folder, n)) for n in os.listdir(self.folder)}

    def slice(self):
        out = []
        for name in sorted(os.listdir(self.folder)) if self.folder else []:
            with open(os.path.join(self.folder, name), "rb") as fh:
                fh.seek(self.sizes.get(name, 0))
                text = fh.read().decode("utf-8", "replace")
            for line in text.splitlines():
                if "[Parent " not in line:
                    continue
                if "WindowsEvent" in line and not any(m in line for m in (
                        "WM_ACTIVATE", "WM_NCACTIVATE", "WM_SETFOCUS", "WM_KILLFOCUS", "WM_SHOWWINDOW", "WM_WINDOWPOSCHANG",
                        "WM_MOUSEACTIVATE", "WM_CHILDACTIVATE")):
                    continue
                out.append(line[:400])
        return "\n".join(out)


def record_commands(commands):
    """Every command the client writes to the browser, with its instant (the call that falls when the opener comes back)."""
    try:
        from invisible_core.juggler.connection import Connection
        original = Connection._write
    except (ImportError, AttributeError) as error:
        commands.append([0, "no hook: %s" % error, "", ""])
        return

    def _write(self, msg):
        params = msg.get("params") or {}
        commands.append([time.time() * 1000, msg.get("method"), str(msg.get("sessionId") or "")[-6:],
                         json.dumps(params, default=str)[:160]])
        return original(self, msg)

    Connection._write = _write


class Condition:
    def __init__(self, name, out):
        self.name, self.out = name, out
        self.counts = collections.Counter()
        self.examples = []
        self.good = None
        self.kept = 0

    def add(self, index, variant, keys, fg_before, fg_after, logs, commands, start, error=None):
        label = "%s/%s" % (self.name, variant or "-")
        self.counts[label + " rounds"] += 1
        if error:
            self.counts[label + " error"] += 1
            self.examples.append({"round": index, "variant": variant, "error": error}) if len(self.examples) < 20 else None
            return
        found = classify(keys)
        for key in ("opener_back", "test_red"):
            if found[key]:
                self.counts[label + " " + key] += 1
        if not found["popup_focus"]:
            self.counts[label + " popup_never_focused"] += 1
        if found["popup_blur"]:
            self.counts[label + " popup_blur"] += 1
        if found["keydown"] != 1 or len(found["keyup_to"]) != 1:
            self.counts[label + " odd_keys"] += 1
        self.counts["%s keyup_to_%s" % (label, "+".join(found["keyup_to"]) or "none")] += 1
        self.counts["%s front_before_%s" % (label, fg_before[2])] += 1
        bad = found["opener_back"] or found["test_red"]
        if not bad and self.good is not None:
            return
        down = next((ts for w, t, ts in keys if t == "keydown"), start)
        record = {"round": index, "variant": variant, "found": found, "keydown_utc": _utc(down),
                  "keys": [[w, t, round(ts - down, 1)] for w, t, ts in keys],
                  "front_before": fg_before, "front_after": fg_after,
                  "commands": [[round(c[0] - down, 1)] + c[1:] for c in commands if c[0] >= start or c[0] == 0][:80]}
        name = None
        if logs.folder and (self.good is None and not bad or bad and self.kept < KEPT_PER_JOB):
            name = "%s-%s-%03d-%s.log" % ("bad" if bad else "good", self.name, index, variant or "x")
            with open(os.path.join(self.out, name), "w", encoding="utf-8") as fh:
                fh.write(logs.slice())
            record["log"] = name
        if bad:
            self.kept += 1
            if len(self.examples) < 20:
                self.examples.append(record)
        else:
            self.good = record

    def report(self):
        return {"counts": dict(self.counts), "bad": self.examples, "good": self.good}


def _utc(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%H:%M:%S.%f")


def loop(seconds, condition, thief, one_round):
    end = time.time() + seconds
    index = 0
    while time.time() < end and index < 400:
        variant = ""
        if condition.name == "foreign":
            variant = "leaves" if index % 2 == 0 else "stays"
            if not thief.ask("steal"):
                condition.counts["foreign thief_could_not_take_the_front"] += 1
            if variant == "leaves":
                time.sleep(0.15)
                thief.ask("leave")
        one_round(index, variant)
        if variant == "stays":
            thief.ask("leave")
        index += 1
        if index % 25 == 0:
            print(condition.name, index, dict(condition.counts), flush=True)


def ours(args, url):
    logs_dir = None
    commands = []
    if args.traced:
        logs_dir = os.path.abspath(os.path.join(args.out, "moz"))
        trace_dir = os.path.abspath(os.path.join(args.out, "juggler-trace"))
        os.makedirs(logs_dir, exist_ok=True)
        os.makedirs(trace_dir, exist_ok=True)
        os.environ["MOZ_LOG"] = "timestamp,sync,Focus:5,Widget:5,WindowsEvent:4"
        os.environ["MOZ_LOG_FILE"] = os.path.join(logs_dir, "moz%PID")
        os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = trace_dir
    record_commands(commands)
    from invisible_playwright import InvisiblePlaywright

    options = {"seed": 42, "humanize": False}
    if os.environ.get("INVPW_BINARY_PATH"):
        options["binary_path"] = os.environ["INVPW_BINARY_PATH"]
    logs = Logs(logs_dir)
    reports = {}
    thief = Thief()
    try:
        for name in args.conditions.split(","):
            condition = Condition(name, args.out)
            with InvisiblePlaywright(**options) as browser:
                context = browser.new_context()
                page = context.new_page()
                page.goto(url)

                def one_round(index, variant):
                    keys, fg_before, fg_after, error = [], [None, None, ""], [None, None, ""], None
                    start = time.time() * 1000
                    try:
                        page.bring_to_front()
                        page.evaluate("f => { window.__features = f; document.getElementById('b').focus(); window.__keys = []; }",
                                      FEATURES)
                        logs.mark()
                        del commands[:]
                        start = time.time() * 1000
                        fg_before = front_info()
                        page.keyboard.press("Enter", delay=HOLD)
                        waited = time.time()
                        while not any(k[1] == "keyup" for k in page.evaluate("window.__keys")) and time.time() - waited < 10:
                            page.wait_for_timeout(50)
                        page.wait_for_timeout(250)
                        keys = page.evaluate("window.__keys")
                        fg_after = front_info()
                    except Exception as failure:
                        error = "%s: %s" % (type(failure).__name__, str(failure)[:200])
                    condition.add(index, variant, keys, fg_before, fg_after, logs, list(commands), start, error)
                    for other in context.pages:
                        if other != page:
                            try:
                                other.close()
                            except Exception:
                                pass

                loop(args.seconds, condition, thief, one_round)
            reports[name] = condition.report()
            yield reports
    finally:
        thief.close()


def retail(args, url):
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    sys.path.insert(0, os.path.join(os.path.dirname(here), "tests"))
    from ime_retail_measure import key, mouse_click
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    def script(session, text):
        return session.call("content", "WebDriver:ExecuteScript", {"script": text, "args": []}).get("value")

    reports = {}
    thief = Thief()
    try:
        for name in args.conditions.split(","):
            condition = Condition(name, args.out)
            with RetailSession(retail_executable(), 1.0) as session:
                session.set_inner_size((800, 500))
                driver = RetailDriver(session)
                driver.goto(url)
                raise_window = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
"""
                origin = driver.chrome.script(raise_window)
                mouse_click((origin["x"] + 500) * origin["dpr"], (origin["y"] + 300) * origin["dpr"])
                time.sleep(1)
                window = user32.GetForegroundWindow()
                logs = Logs(None)

                def one_round(index, variant):
                    keys, fg_before, fg_after, error = [], [None, None, ""], [None, None, ""], None
                    start = time.time() * 1000
                    try:
                        driver.chrome.script(raise_window)
                        take_front(window)
                        script(session, "window.__features = %s; document.getElementById('b').focus(); window.__keys = [];"
                               % json.dumps(FEATURES))
                        time.sleep(0.1)
                        start = time.time() * 1000
                        fg_before = front_info()
                        key("Enter")
                        time.sleep(HOLD / 1000)
                        key("Enter", up=True)
                        time.sleep(0.4)
                        keys = json.loads(script(session, "return JSON.stringify(window.__keys);"))
                        fg_after = front_info()
                        script(session, "if (window.__popup) window.__popup.close(); window.__popup = null;")
                        time.sleep(0.2)
                    except Exception as failure:
                        error = "%s: %s" % (type(failure).__name__, str(failure)[:200])
                    condition.add(index, variant, keys, fg_before, fg_after, logs, [], start, error)

                loop(args.seconds, condition, thief, one_round)
            reports[name] = condition.report()
            yield reports
    finally:
        thief.close()


def neighbors(args):
    """Three copies of the plain condition at once: their popups take the front from one another."""
    children = []
    for n in range(3):
        out = os.path.join(args.out, "n%d" % n)
        command = [sys.executable, os.path.abspath(__file__), "--arm", args.arm, "--seconds", str(args.seconds),
                   "--conditions", "plain", "--out", out] + (["--traced"] if args.traced else [])
        children.append((out, subprocess.Popen(command)))
    counts, bad = collections.Counter(), []
    for out, child in children:
        child.wait(timeout=args.seconds + 180)
        try:
            with open(os.path.join(out, "summary.json"), encoding="utf-8") as fh:
                part = json.load(fh)["conditions"]["plain"]
        except (OSError, KeyError, ValueError) as error:
            counts["neighbors/- copy_failed %s" % type(error).__name__] += 1
            continue
        for label, value in part["counts"].items():
            counts[label.replace("plain/", "neighbors/")] += value
        for record in part["bad"]:
            record["copy"] = os.path.basename(out)
            bad.append(record)
    return {"counts": dict(counts), "bad": bad[:20], "good": None}


def main():
    if "--thief" in sys.argv:
        thief_main()
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--conditions", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--traced", action="store_true")
    parser.add_argument("--retail", action="store_true")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    user32.SystemParametersInfoW(0x2001, 0, None, 2)
    url = serve()
    summary = {"arm": args.arm, "traced": args.traced, "conditions": {}}

    def save():
        with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=1)
        print("KF", args.arm, json.dumps({n: c["counts"] for n, c in summary["conditions"].items()}), flush=True)

    wanted = args.conditions.split(",")
    single = argparse.Namespace(**vars(args))
    single.conditions = ",".join(c for c in wanted if c != "neighbors")
    if single.conditions:
        for reports in (retail if args.retail else ours)(single, url):
            summary["conditions"] = dict(reports)
            save()
    if "neighbors" in wanted:
        summary["conditions"]["neighbors"] = neighbors(args)
        save()


if __name__ == "__main__":
    main()
