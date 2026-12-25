"""Study probe, not a test: what the pages hear when a window of ANOTHER process, in front of the browser, goes away.

    kf_close_probe.py --arm NAME --seconds S --out DIR [--traced] [--retail]

A round is (scenario, action). Scenarios: ``window`` and ``tab`` (the other window takes the front, Enter is held 400 ms and opens
the popup, the other window goes 100-300 ms after the call), ``two`` (opener and popup window open, then the other window takes the
front and goes), ``one`` (one page only). Actions: ``destroy``, ``hide``, ``kill`` (its process). The output is the events both
pages heard, with ``CLOSE`` at the instant the other window went: out/summary.json counts each sequence. A scenario ending in
``-first``: the other window takes the front BEFORE the page is brought forward again (the browser then holds its own active window
while the screen's front is another program's).
"""
import argparse
import collections
import ctypes
import json
import os
import queue
import random
import subprocess
import sys
import threading
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kf_probe import HOLD, Logs, serve, take_front, user32  # noqa: E402

user32.GetWindowTextW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
SCENARIOS = ("window", "tab", "two", "one")
ACTIONS = ("destroy", "hide", "kill")
FEATURES = {"window": "width=300,height=200", "tab": "", "two": "width=300,height=200", "one": ""}


def front():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "none"
    name, title = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(80)
    user32.GetClassNameW(hwnd, name, 80)
    user32.GetWindowTextW(hwnd, title, 80)
    return "%s|%s" % (name.value, title.value[:30])


def now():
    return time.time() * 1000


def thief_main():
    import tkinter

    user32.SystemParametersInfoW(0x2001, 0, None, 2)
    root = tkinter.Tk()
    root.withdraw()
    commands = queue.Queue()
    threading.Thread(target=lambda: [commands.put(line.strip()) for line in sys.stdin] and None, daemon=True).start()
    state = {"top": None, "done": None}

    def act(action):
        if action == "destroy":
            state["top"].destroy()
            state["top"] = None
        else:
            state["top"].withdraw()
        state["done"] = now()
        root.update()

    def poll():
        try:
            words = commands.get_nowait().split()
        except queue.Empty:
            words = None
        if words and words[0] == "steal":
            if state["top"] is not None:
                state["top"].destroy()
            state["top"] = top = tkinter.Toplevel(root)
            top.title("kf-thief")
            top.geometry("220x140+1500+800")
            top.update()
            state["done"] = None
            print(json.dumps(take_front(user32.GetAncestor(top.winfo_id(), 2))), flush=True)
        elif words and words[0] == "arm":
            root.after(int(words[2]), act, words[1])
            print("true", flush=True)
        elif words and words[0] == "report":
            print(json.dumps(state["done"]), flush=True)
        root.after(5, poll)

    poll()
    root.mainloop()


class Thief:
    def __init__(self):
        self.process = None
        self.timer = None
        self.killed = None
        self.spawn()

    def spawn(self):
        self.process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--thief"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True)

    def ask(self, command):
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())

    def arm(self, action, delay):
        if action != "kill":
            self.ask("arm %s %d" % (action, delay))
            return
        self.killed = None

        def kill():
            self.killed = now()
            self.process.kill()

        self.timer = threading.Timer(delay / 1000, kill)
        self.timer.start()

    def gone_at(self, action):
        """The instant the other window went; after ``kill`` a new process takes its place."""
        if action != "kill":
            return self.ask("report")
        self.timer.join(5)
        self.process.wait(timeout=5)
        self.spawn()
        return self.killed

    def close(self):
        self.process.kill()


class Tally:
    def __init__(self, out, logs, scenarios):
        self.out, self.logs, self.scenarios = out, logs, scenarios
        self.counts = collections.Counter()
        self.sequences = collections.defaultdict(collections.Counter)
        self.errors = []
        self.kept = collections.Counter()

    def add(self, label, keys, gone, took, after):
        short = {"keydown": "kd", "keyup": "ku", "focus": "focus", "blur": "blur"}
        events = [(ts, "%s:%s" % (who[0], short[kind])) for who, kind, ts in keys]
        if gone:
            events.append((gone, "CLOSE"))
        sequence = " ".join(token for _, token in sorted(events, key=lambda e: e[0]))
        self.counts[label + " rounds"] += 1
        if not took:
            self.counts[label + " other_window_did_not_take_the_front"] += 1
        self.sequences[label]["%s  [front after: %s]" % (sequence, after)] += 1
        if self.logs.folder and (label, sequence) not in self.kept and len(self.kept) < 30:
            name = "seq-%02d-%s.log" % (len(self.kept), label.replace("/", "-"))
            self.kept[(label, sequence)] += 1
            with open(os.path.join(self.out, name), "w", encoding="utf-8") as fh:
                fh.write("# %s\n# %s\n# keys %s\n# gone %s\n" % (label, sequence, json.dumps(keys), gone) + self.logs.slice())

    def error(self, label, failure):
        self.counts[label + " error"] += 1
        if len(self.errors) < 10:
            self.errors.append("%s %s: %s" % (label, type(failure).__name__, str(failure)[:200]))

    def report(self):
        return {"counts": dict(self.counts), "errors": self.errors,
                "sequences": {k: dict(v.most_common()) for k, v in sorted(self.sequences.items())}}


def loop(seconds, tally, one_round, save):
    end = time.time() + seconds
    combos = [(s, a) for s in tally.scenarios for a in ACTIONS]
    index = 0
    while time.time() < end and index < 600:
        scenario, action = combos[index % len(combos)]
        label = "%s/%s" % (scenario, action)
        try:
            one_round(label, scenario, action, random.randint(100, 300))
        except Exception as failure:
            tally.error(label, failure)
            if tally.counts[label + " error"] > 5:
                raise
        index += 1
        if index % len(combos) == 0:
            save()


def ours(args, url, tally, save):
    from invisible_playwright import InvisiblePlaywright

    options = {"seed": 42, "humanize": False}
    if os.environ.get("INVPW_BINARY_PATH"):
        options["binary_path"] = os.environ["INVPW_BINARY_PATH"]
    thief = Thief()
    try:
        with InvisiblePlaywright(**options) as browser:
            context = browser.new_context()
            page = context.new_page()
            page.goto(url)

            def keys():
                return page.evaluate("window.__keys")

            def one_round(label, scenario, action, delay):
                for other in context.pages:
                    if other != page:
                        other.close()
                page.bring_to_front()
                base, first = scenario.split("-")[0], scenario.endswith("-first")
                page.evaluate("f => { window.__features = f; document.getElementById('b').focus(); window.__keys = []; }",
                              FEATURES[base])
                tally.logs.mark()
                if base == "two":
                    page.keyboard.press("Enter", delay=30)
                    page.wait_for_timeout(600)
                    page.evaluate("window.__keys.length = 0")
                took = thief.ask("steal")
                if first:
                    (context.pages[-1] if base == "two" else page).bring_to_front()
                    if base in ("window", "tab"):
                        page.evaluate("document.getElementById('b').focus()")
                if base in ("window", "tab"):
                    thief.arm(action, delay)
                    page.keyboard.press("Enter", delay=HOLD)
                else:
                    page.wait_for_timeout(300)
                    thief.arm(action, 50)
                page.wait_for_timeout(700)
                tally.add(label, keys(), thief.gone_at(action), took, front())

            loop(args.seconds, tally, one_round, save)
    finally:
        thief.close()


def retail(args, url, tally, save):
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(os.path.dirname(here), "tests"))
    from ime_retail_measure import mouse_click
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    def script(session, text):
        return session.call("content", "WebDriver:ExecuteScript", {"script": text, "args": []}).get("value")

    def press(session, hold):
        """Enter as WebDriver actions: the keys go to the page whatever window is in front, as Juggler's do."""
        session.call("content", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "k", "actions": [
            {"type": "keyDown", "value": "\ue007"}, {"type": "pause", "duration": hold},
            {"type": "keyUp", "value": "\ue007"}]}]})

    thief = Thief()
    try:
        with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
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

            def one_round(label, scenario, action, delay):
                script(session, "if (window.__popup) window.__popup.close(); window.__popup = null;")
                time.sleep(0.2)
                take_front(window)
                base, first = scenario.split("-")[0], scenario.endswith("-first")
                script(session, "window.__features = %s; document.getElementById('b').focus(); window.__keys = [];"
                       % json.dumps(FEATURES[base]))
                time.sleep(0.1)
                if base == "two":
                    press(session, 30)
                    time.sleep(0.6)
                    script(session, "window.__keys = [];")
                took = thief.ask("steal")
                if first:
                    driver.chrome.script(raise_window)
                    if base in ("window", "tab"):
                        script(session, "document.getElementById('b').focus();")
                if base in ("window", "tab"):
                    thief.arm(action, delay)
                    press(session, HOLD)
                else:
                    time.sleep(0.3)
                    thief.arm(action, 50)
                time.sleep(0.7)
                keys = json.loads(script(session, "return JSON.stringify(window.__keys);"))
                tally.add(label, keys, thief.gone_at(action), took, front())

            loop(args.seconds, tally, one_round, save)
    finally:
        thief.close()


def main():
    if "--thief" in sys.argv:
        thief_main()
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--traced", action="store_true")
    parser.add_argument("--retail", action="store_true")
    parser.add_argument("--scenarios", default=",".join(SCENARIOS))
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    user32.SystemParametersInfoW(0x2001, 0, None, 2)
    url = serve()
    logs_dir = None
    if args.traced:
        logs_dir = os.path.abspath(os.path.join(args.out, "moz"))
        os.makedirs(logs_dir, exist_ok=True)
        os.environ["MOZ_LOG"] = "timestamp,sync,Focus:5,Widget:5,WindowsEvent:4"
        os.environ["MOZ_LOG_FILE"] = os.path.join(logs_dir, "moz%PID")
    tally = Tally(args.out, Logs(logs_dir), args.scenarios.split(","))

    def save():
        with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as fh:
            json.dump(dict(tally.report(), arm=args.arm, traced=args.traced), fh, indent=1)

    try:
        (retail if args.retail else ours)(args, url, tally, save)
    finally:
        save()
        print("KFC", args.arm, json.dumps(tally.report()), flush=True)


if __name__ == "__main__":
    main()
