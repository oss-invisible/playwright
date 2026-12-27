"""Probe only (never merged): where the time goes between the key and the request of a new document, on ours and on retail.

The browsers, the opener, the keys and the blocks are those of ``test_a_new_tab_and_a_popup_send_their_first_request_as_soon_as_on_retail_e2e.py``. Both browsers also run Marionette, and the same script of its chrome scope notes the events of Firefox
in the parent process, with ``Date.now()``. The events are read once, when the block is over. On Linux the processor time of each thread is read before the first counted opening and after the last one.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

import _marionette
import test_a_new_tab_and_a_popup_send_their_first_request_as_soon_as_on_retail_e2e as f430
from _retail_reference import PROFILE_PREFS, retail_executable
from _servers import LocalServer

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

PAIRS = 5

INSTALL = """
const log = [];
const at = what => log.push([what, Date.now()]);
const seen = new WeakSet();
const hook = win => {
  if (seen.has(win)) return;
  seen.add(win);
  win.addEventListener('keydown', e => { if (e.key === 'Enter') at('chrome keydown'); }, true);
  win.addEventListener('TabOpen', () => at('TabOpen'), true);
  win.addEventListener('XULFrameLoaderCreated', () => at('XULFrameLoaderCreated'), true);
};
for (const win of Services.wm.getEnumerator('navigator:browser')) hook(win);
const on = (topic, fn) => Services.obs.addObserver(fn, topic);
on('domwindowopened', win => {
  at('domwindowopened');
  win.addEventListener('DOMContentLoaded', e => { if (e.target === win.document) { at('window DOMContentLoaded'); hook(win); } }, true);
  win.addEventListener('load', e => { if (e.target === win.document) at('window load'); }, true);
});
for (const topic of ['browser-window-before-show', 'browser-delayed-startup-finished', 'browsing-context-attached'])
  on(topic, () => at(topic));
for (const topic of ['http-on-opening-request', 'http-on-modify-request'])
  on(topic, subject => { if (subject.QueryInterface(Ci.nsIChannel).URI.spec.includes('/p?run=')) at(topic); });
globalThis.probeLog = log;
return String(Services.appinfo.processID);
"""
DRAIN = "return JSON.stringify(globalThis.probeLog.splice(0));"

THREADS = re.compile(r"^(GeckoMain|firefox(-bin)?|MainThread|Socket Thread|Compositor|CompositorVsync|Renderer|RenderBackend|SceneBuilder|SwComposite|WRWorker(LP)?|WRRenderBackend|WRSceneBuilder|StyleThread|HTML5 Parser|IPC I/O Parent|IPC I/O Child|IPC Launch|"
                     r"TaskController|Cache2 I/O|StreamTrans|DNS Resolver|BgIOThreadPool|BackgroundThread|Backgro~Pool|ImageIO|ImageBridgeChld|ImgDecoder|Timer|Timer Thread|IndexedDB|QuotaManager IO|mozStorage|LS Thread|DOM Worker|StyleSheetParser|ProfilerChild|"
                     r"Worker Launcher|StartupCache|Cookie|JS Watchdog|Hang Monitor|BHMgr Monitor|BHMgr Processor|Permission|GMPThread|VsyncIOThread|SoftwareVsyncTh|gmain|gdbus|dconf worker|pool-spawner|GraphRunner|PaintThread|CanvasRenderer|FontInfoLoader|"
                     r"Isolated Web Co|Web Content|Privileged Cont|WebExtensions|RemoteLzyStream|FSBroker|python|python3|node|V8Worker|libuv-worker|DelayedTaskSche)$")


class Recorder:
    """The chrome scope of a browser of a block."""

    def __init__(self, profile):
        import webfont_probe

        self.m = webfont_probe._Marionette(webfont_probe.marionette_active_port(profile))
        self.m.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        self.m.call("Marionette:SetContext", {"value": "chrome"})
        self.pid = int(self.run(INSTALL))

    def run(self, script):
        return self.m.call("WebDriver:ExecuteScript", {"script": script, "args": [], "sandbox": "f430t", "newSandbox": False})["value"]

    def drain(self):
        return json.loads(self.run(DRAIN))

    def navigate(self, url):
        self.m.call("Marionette:SetContext", {"value": "content"})
        self.m.call("WebDriver:Navigate", {"url": url})
        self.m.call("Marionette:SetContext", {"value": "chrome"})


class Retail(f430.Retail):
    async def __aenter__(self):
        self.profile = tempfile.mkdtemp(prefix="opening-retail-")
        prefs = dict(PROFILE_PREFS, **{"widget.windows.window_occlusion_tracking.enabled": False})
        prefs.update(_marionette.prefs())
        Path(self.profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)) for name, value in sorted(prefs.items())), encoding="utf-8")
        window = {"screenX": str(self.shape[0]), "screenY": str(self.shape[1]), "width": str(self.shape[2]), "height": str(self.shape[3]), "sizemode": "normal"}
        Path(self.profile, "xulstore.json").write_text(json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": window}}), encoding="utf-8")
        env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1", MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1")
        firefox = [retail_executable(), "-profile", self.profile]
        self.process = subprocess.Popen([*firefox, "-no-remote", *_marionette._ARGS, "about:blank"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=not f430.WINDOWS)
        await asyncio.sleep(f430.HANDOVER_S)
        # the opener is sent through the one session of Marionette: a URL on the command line of a Firefox with Marionette never reached the server on Linux
        self.noted = Recorder(Path(self.profile))
        self.noted.navigate(self.url)
        return self

    def recorder(self):
        return self.noted


class Ours(f430.Ours):
    async def __aenter__(self):
        import invisible_core.environment as environment
        from invisible_playwright.async_api import InvisiblePlaywright

        # the chrome scope of Marionette asks for system access, and the core drops every MOZ_ of the caller: the probe lets this one through
        environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + ("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS",)
        os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
        self.session = InvisiblePlaywright(seed=42, pin=f430.PIN, binary_path=self.binary, humanize=False, headless=False, **_marionette.launch())
        browser = await self.session.__aenter__()
        context = await browser.new_context()
        self.page = await context.new_page()
        await self.page.goto(self.url)
        return self

    def recorder(self):
        return Recorder(None)


def threads(parent):
    """(role, thread id) -> (name, nanoseconds on a processor), for the browser and for what drives it."""
    import psutil

    browser = {parent}
    try:
        browser |= {child.pid for child in psutil.Process(parent).children(recursive=True)}
    except psutil.Error:
        pass
    here = psutil.Process()
    client = ({here.pid} | {child.pid for child in here.children(recursive=True)}) - browser
    found = {}
    for pid, role in [(parent, "parent")] + [(pid, "content") for pid in browser - {parent}] + [(pid, "client") for pid in client]:
        try:
            tasks = os.listdir("/proc/%d/task" % pid)
        except OSError:
            continue
        for tid in tasks:
            try:
                comm = Path("/proc/%d/task/%s/comm" % (pid, tid)).read_text().strip()
                ran = int(Path("/proc/%d/task/%s/schedstat" % (pid, tid)).read_text().split()[0])
            except (OSError, ValueError, IndexError):
                continue
            name = re.sub(r"[\s#-]*\d+$", "", comm).rstrip(" #")
            found[(role, tid)] = (name if THREADS.match(name) else "other", ran)
    return found


async def block(browser, keys, run):
    """The events of each counted opening of one block, the processor time per thread, and where the window of the opener was."""
    shape, lost, cpu = None, 0, {}
    async with browser:
        recorder, before = None, None
        for seq in range(f430.WARMUP + f430.PER_FORM * len(f430.FORMS)):
            shape = (await f430.ready(browser, keys, run, seq))["shape"]
            if recorder is None:
                recorder = browser.recorder()
            if seq == f430.WARMUP:
                recorder.drain()
                if not f430.WINDOWS:
                    before = threads(recorder.pid)
            hit = None
            for _ in range(4):
                await keys.enter()
                hit = await f430.until(lambda seq=seq: f430.ARRIVED.get((run, seq)) or f430.READY.get((run, seq + 1)), f430.ARRIVAL_S)
                if hit:
                    break
                await browser.raise_window(keys)
            if (run, seq) not in f430.ARRIVED:
                lost += 1
                assert lost <= 3, "%s: %d openings never sent a request" % (run, lost)
        await asyncio.sleep(0.5)
        if before is not None:
            after = threads(recorder.pid)
            counted = f430.PER_FORM * len(f430.FORMS)
            for key, (name, ran) in after.items():
                label = "%s:%s" % (key[0], name)
                cpu[label] = cpu.get(label, 0.0) + (ran - before.get(key, (name, 0))[1]) / 1e6 / counted
        events = recorder.drain()
        recorder.m.close()
    openings = {form: [] for form in f430.FORMS}
    for seq in range(f430.WARMUP, f430.WARMUP + f430.PER_FORM * len(f430.FORMS)):
        if (run, seq) not in f430.ARRIVED:
            continue
        arrived, down = f430.ARRIVED[(run, seq)]
        offsets = {"request at the server": arrived - down}
        for what, when in events:
            if down - 20 <= when <= arrived + 5 and what not in offsets:
                offsets[what] = when - down
        openings[f430.FORMS[seq % len(f430.FORMS)]].append(offsets)
    return openings, cpu, shape


async def measure(binary, keys):
    server = LocalServer(("127.0.0.1", 0), f430.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/o?run=" % server.server_address[1]
    openings = {arm: {form: [] for form in f430.FORMS} for arm in ("ours", "retail")}
    cpus, shapes = {"ours": [], "retail": []}, {}
    try:
        for index in range(PAIRS):
            for arm in ("ours", "retail") if index % 2 == 0 else ("retail", "ours"):
                run = "%s-%d" % (arm, index)
                browser = Ours(url + run, binary) if arm == "ours" else Retail(url + run, shapes["ours"])
                got, cpu, shapes[arm] = await block(browser, keys, run)
                for form, rows in got.items():
                    openings[arm][form] += rows
                cpus[arm].append(cpu)
                report(openings, cpus, index, arm)
    finally:
        server.shutdown()
        server.server_close()


def report(openings, cpus, index, arm):
    print("\n=== after pair %d, arm %s" % (index, arm))
    if not all(openings[a]["popup"] for a in openings):
        return
    for form in f430.FORMS:
        names = sorted({name for a in openings for row in openings[a][form] for name in row},
                       key=lambda name: statistics.median([row[name] for row in openings["retail"][form] if name in row] or [1e9]))
        print("== %s: median ms from the Date.now() of the page's keydown handler (openings that have it)" % form)
        print("   %-34s %18s %18s %8s" % ("event", "retail", "ours", "diff"))
        for name in names:
            cells, medians = [], []
            for a in ("retail", "ours"):
                values = [row[name] for row in openings[a][form] if name in row]
                medians.append(statistics.median(values) if values else None)
                cells.append("%8.1f (n=%3d)" % (medians[-1], len(values)) if values else "-")
            diff = "%+8.1f" % (medians[1] - medians[0]) if None not in medians else ""
            print("   %-34s %18s %18s %8s" % (name, cells[0], cells[1], diff))
    if not all(cpus[a] for a in cpus) or f430.WINDOWS:
        return
    means = {a: {label: statistics.mean(cpu.get(label, 0.0) for cpu in cpus[a]) for label in {label for cpu in cpus[a] for label in cpu}} for a in cpus}
    labels = sorted(set(means["retail"]) | set(means["ours"]), key=lambda label: -max(means["retail"].get(label, 0.0), means["ours"].get(label, 0.0)))
    print("== processor time per opening, ms, by thread")
    for label in labels[:28]:
        print("   %-34s retail %7.2f ours %7.2f diff %+7.2f" % (label, means["retail"].get(label, 0.0), means["ours"].get(label, 0.0), means["ours"].get(label, 0.0) - means["retail"].get(label, 0.0)))
    for role in ("parent", "content", "client"):
        totals = {a: sum(value for label, value in means[a].items() if label.startswith(role + ":")) for a in means}
        print("   %-34s retail %7.2f ours %7.2f diff %+7.2f" % (role + " total", totals["retail"], totals["ours"], totals["ours"] - totals["retail"]))


def test_probe_the_way_to_the_first_request(firefox_binary):
    f430.READY.clear()
    f430.ARRIVED.clear()
    f430.OPENERS.clear()
    if f430.WINDOWS:
        asyncio.run(measure(str(firefox_binary), f430.WindowsKeys()))
        return
    from _os_focus import a_display_of_its_own
    from _x_window_frame import a_window_manager

    with pytest.MonkeyPatch.context() as patch, a_display_of_its_own(patch, "%dx%dx24" % f430.SCREEN) as display, a_window_manager(display):
        patch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
        keys = f430.XKeys()
        try:
            asyncio.run(measure(str(firefox_binary), keys))
        finally:
            keys.close()
