"""Probe (branch only). Measures, judges nothing: the state of the window and of its processes on each arm, and how often the message of a cross-site frame
reaches the page before the load of the frame element (a listener added after the load, as fetch/api/resources/keepalive-helper.js adds it, then never hears it).

    python probe/keepalive_tao/state.py --wpt wpt --venv <venv> --arms <arms.json> --out <dir> --passes N --shard K [--smoke]

Arms (a fresh browser per arm and pass, arms rotating): retail; our binary with Marionette only; the client with no Marionette (engine "off", and the product);
the client with a Marionette connection that only reads; the client whose window Marionette focuses; who opens the window crossed with who navigates it.
"""
import argparse
import contextlib
import ctypes
import importlib.util
import json
import os
import platform
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("probe_run", HERE / "run.py")
keep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(keep)
bank, cells, retail = keep.bank, keep.cells, keep.retail

ARMS = ("retail-win", "m2-win", "off-pure", "ours-pure", "off", "off-focus", "cli-mar", "mar-cli")
TOP = "https://web-platform.test:8443/probe-state/top.html?n=%d"
ALONE, TOGETHER, ALONE_LOADS = 1, 30, 10

FRAME_HTML = """<!doctype html><script>
addEventListener("load", () => parent.postMessage({focus: document.hasFocus(), visibility: document.visibilityState}, "*"));
</script>
"""
TOP_HTML = """<!doctype html><body><script>
const n = Number(new URL(location).searchParams.get("n"));
(async () => {
  let messageFirst = 0, frameState = null;
  for (let i = 0; i < n; i++) {
    const frame = document.createElement("iframe");
    const order = [];
    const both = new Promise(resolve => {
      const seen = kind => { order.push(kind); if (order.length === 2) resolve(); };
      const heard = e => { if (e.source !== frame.contentWindow) return; removeEventListener("message", heard); frameState = e.data; seen("message"); };
      addEventListener("message", heard);
      frame.addEventListener("load", () => seen("load"), {once: true});
    });
    frame.src = "https://not-web-platform.test:8443/probe-state/frame.html?" + i + "-" + Math.random();
    document.body.appendChild(frame);
    await both;
    if (order[0] === "message") messageFirst++;
    if (i < n - 1) frame.remove();
  }
  document.body.dataset.state = JSON.stringify({messageFirst, focus: document.hasFocus(), visibility: document.visibilityState, frame: frameState});
})();
</script>
"""

# The windows of the browser and the browsing contexts of the tab each shows, as the parent process holds them.
CHROME_JS = """
const active = Services.focus.activeWindow;
const walk = c => [c, ...c.children.flatMap(walk)];
const windows = [];
for (const win of Services.wm.getEnumerator("navigator:browser")) {
  const browser = win.gBrowser.selectedBrowser;
  windows.push({
    activeWindow: win === active, windowState: win.windowState, occluded: win.isFullyOccluded, shellActive: browser.docShellIsActive,
    size: [win.outerWidth, win.outerHeight], at: [win.screenX, win.screenY],
    tree: walk(browser.browsingContext).map(c => ({url: (c.currentWindowGlobal?.documentURI?.spec ?? "").split("?")[0], active: c.isActive,
      pid: c.currentWindowGlobal?.osPid ?? 0, type: c.currentWindowGlobal?.domProcess?.remoteType ?? ""})),
  });
}
const pref = n => {
  const t = Services.prefs.getPrefType(n);
  return t === 128 ? Services.prefs.getBoolPref(n) : t === 64 ? Services.prefs.getIntPref(n) : t === 32 ? Services.prefs.getStringPref(n) : null;
};
return JSON.stringify({windows, prefs: Object.fromEntries(["focusmanager.testmode", "dom.ipc.processPriorityManager.enabled",
  "dom.ipc.processPrelaunch.enabled", "widget.windows.window_occlusion_tracking.enabled", "widget.gtk.window_occlusion_tracking.enabled"].map(n => [n, pref(n)]))});
"""
READ_JS = 'return document.body ? document.body.getAttribute("data-state") : null;'


def priority(pid: int):
    """The nice value of the process on Linux, the priority class on Windows."""
    if not pid:
        return None
    if os.name == "posix":
        return os.getpriority(os.PRIO_PROCESS, pid)
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    try:
        return ctypes.windll.kernel32.GetPriorityClass(handle)
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


class Arm:
    """load(url) gives what the page wrote; chrome() the state of the windows, or None when the arm has no Marionette."""

    def __init__(self, load, chrome=None) -> None:
        self.load, self.chrome = load, chrome


def chrome_of(driver):
    def read():
        got = keep.chrome_value(driver, CHROME_JS)
        for window in got["windows"]:
            for context in window["tree"]:
                context["priority"] = priority(context.pop("pid"))
        return got
    return read


def read_marionette(driver) -> dict:
    deadline = time.monotonic() + 90
    while True:
        value = driver.call("content", "WebDriver:ExecuteScript", {"script": READ_JS, "args": []})["value"]
        if value:
            return json.loads(value)
        if time.monotonic() > deadline:
            raise AssertionError("the page wrote nothing within 90 s")
        time.sleep(0.05)


def read_client(page) -> dict:
    page.wait_for_function("document.body && document.body.dataset.state", timeout=90000)
    return json.loads(page.get_attribute("body", "data-state"))


@contextlib.contextmanager
def retail_arm(arms: dict, trust_model: Path, dpr: float):
    with keep.RetailWindow(retail.retail_executable(), dpr, trust_model) as session:
        def load(url):
            session.go(url)
            return read_marionette(session)
        yield Arm(load, chrome_of(session))


@contextlib.contextmanager
def marionette_on(arm: dict, trust_model: Path):
    """The product with Marionette beside its pipe, with none of the prefs Marionette recommends (they change the focus manager)."""
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    with keep.session_of(arm, trust_model, extra_args=list(bank.MARIONETTE_ARGS), extra_prefs={"marionette.port": 0, "remote.prefs.recommended": False}) as (session, context, profile):
        first = context.pages[0] if context.pages else context.new_page()
        marionette = bank.webfont_probe._Marionette(bank.webfont_probe.marionette_active_port(profile, timeout=120))
        try:
            marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"pageLoadStrategy": "none"}}})
            yield session, context, keep.Session(marionette), first
        finally:
            marionette.close()


@contextlib.contextmanager
def m2_arm(arms: dict, trust_model: Path, dpr: float):
    with marionette_on(arms["off"], trust_model) as (session, context, driver, _):
        context.browser.new_context(**session._default_context_kwargs()).new_page()

        def load(url):
            keep.window_go(driver, url, 0)
            return read_marionette(driver)
        yield Arm(load, chrome_of(driver))


@contextlib.contextmanager
def pure_arm(engine: str, arms: dict, trust_model: Path, dpr: float):
    with keep.session_of(arms[engine], trust_model) as (session, context, _):
        open_page = context.pages[0] if context.pages else context.new_page()

        def load(url):
            nonlocal open_page
            context.clear_cookies()
            page = context.new_page()
            open_page.close()
            open_page = page
            page.goto(url, wait_until="commit", timeout=30000)
            return read_client(page)
        yield Arm(load)


@contextlib.contextmanager
def crossed_arm(opener: str, navigator: str, focus: bool, arms: dict, trust_model: Path, dpr: float):
    with marionette_on(arms["off"], trust_model) as (session, context, driver, first):
        open_page = first

        def new_handle(before):
            deadline = time.monotonic() + 30
            while True:
                new = [handle for handle in keep.handles(driver) if handle not in before]
                if new:
                    return new[0]
                if time.monotonic() > deadline:
                    raise AssertionError("no new window within 30 s")
                time.sleep(0.02)

        def load(url):
            nonlocal open_page
            context.clear_cookies()
            before = set(keep.handles(driver))
            if opener == "client":
                page = context.new_page()
                handle = new_handle(before)
            else:
                pages = list(context.pages)
                keep.chrome_value(driver, keep.OPEN_WINDOW_JS, (0,))
                handle = new_handle(before)
                deadline = time.monotonic() + 30
                while not [p for p in context.pages if p not in pages]:
                    if time.monotonic() > deadline:
                        raise AssertionError("the client does not see the window Marionette opened")
                    open_page.wait_for_timeout(20)  # the client's events come only while a call of the client runs
                page = [p for p in context.pages if p not in pages][0]
            open_page.close()
            open_page = page
            if focus or navigator == "marionette":
                driver.call("content", "WebDriver:SwitchToWindow", {"handle": handle, "focus": True})
            if navigator == "marionette":
                driver.call("content", "WebDriver:Navigate", {"url": url})
                return read_marionette(driver)
            page.goto(url, wait_until="commit", timeout=30000)
            return read_client(page)
        yield Arm(load, chrome_of(driver))


SIDES = {
    "retail-win": retail_arm,
    "m2-win": m2_arm,
    "off-pure": lambda *a: pure_arm("off", *a),
    "ours-pure": lambda *a: pure_arm("ours", *a),
    "off": lambda *a: crossed_arm("client", "client", False, *a),
    "off-focus": lambda *a: crossed_arm("client", "client", True, *a),
    "cli-mar": lambda *a: crossed_arm("client", "marionette", True, *a),
    "mar-cli": lambda *a: crossed_arm("marionette", "client", True, *a),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--arms", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--passes", required=True, type=int)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--smoke", action="store_true", help="red if an arm failed")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    system = platform.system().lower()
    arms = json.loads(args.arms.read_text(encoding="utf-8"))
    pages = args.wpt / "probe-state"
    pages.mkdir(exist_ok=True)
    (pages / "top.html").write_text(TOP_HTML, encoding="utf-8")
    (pages / "frame.html").write_text(FRAME_HTML, encoding="utf-8")
    work = Path(tempfile.mkdtemp(prefix="probe-state-"))
    (work / "reports").mkdir()
    trust_model = work / "trust"
    cells.prepare_trust_model(retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    failed = []
    with bank.server(args.wpt.resolve(), args.venv, work / "reports", args.out / f"server-{system}-{args.shard}.log"), \
            open(args.out / f"state-{system}-{args.shard}.jsonl", "w", encoding="utf-8") as results:
        from invisible_playwright import InvisiblePlaywright

        os.environ["INVISIBLE_SEAL_FILE"] = arms["ours"]["seal"]
        with InvisiblePlaywright(seed=bank.SEED, binary_path=arms["ours"]["binary"], headless=True, timezone=bank.ZONE, locale=bank.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        del os.environ["INVISIBLE_SEAL_FILE"]
        print(f"device pixel ratio of ours: {dpr}", flush=True)
        for turn in range(args.passes):
            number = args.shard * args.passes + turn
            start = number % len(ARMS)
            for name in ARMS[start:] + ARMS[:start]:
                begun = time.monotonic()
                row = {"system": system, "arm": name, "pass": number, "alone": [], "together": None, "chrome": None}
                try:
                    with SIDES[name](arms, trust_model, dpr) as arm:
                        for _ in range(ALONE_LOADS):
                            row["alone"].append(arm.load(TOP % ALONE))
                        row["together"] = arm.load(TOP % TOGETHER)
                        row["chrome"] = arm.chrome() if arm.chrome else None
                except Exception as failure:  # noqa: BLE001  an arm that fails costs its own pass, not the job
                    failed.append((name, f"{type(failure).__name__}: {str(failure)[:300]}"))
                results.write(json.dumps(row) + "\n")
                results.flush()
                alone = sum(a["messageFirst"] for a in row["alone"])
                together = row["together"] or {}
                print("pass %d %s: message before load alone %d/%d, together %s/%d, focus %s visibility %s, %.0f s"
                      % (number, name, alone, len(row["alone"]), together.get("messageFirst"), TOGETHER, together.get("focus"), together.get("visibility"), time.monotonic() - begun), flush=True)
                if turn == 0 and row["chrome"]:
                    print("chrome %s: %s" % (name, json.dumps(row["chrome"])), flush=True)
    for name, outcome in failed:
        print(f"failed: {name} {outcome}", flush=True)
    if args.smoke and failed:
        raise SystemExit("FAIL probe: %d arms failed" % len(failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
