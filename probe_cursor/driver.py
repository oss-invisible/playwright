"""PROBE, never merged: 6 browsers, 5 windows each, every goto timed; ours (with or without the drawn pointer) against retail Firefox 159.

Mode "goto": all the windows exist first, then every window does goto "/" and goto "/again", then the browsers stay idle until "close".
Mode "full": the cycle of tests/test_load_of_many_browsers_e2e.py (ours only).
It waits for "go" on stdin, so that the orchestrator measures from the same instant in every arm.
"""
import argparse
import asyncio
import json
import os
import sys
import threading
import time
import traceback
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--arm", choices=("retail", "ours"), required=True)
ap.add_argument("--mode", choices=("goto", "full"), required=True)
ap.add_argument("--variant", default="")  # nocursor, still (ours); drawcovered (retail)
ap.add_argument("--dpr", type=float, default=1.0)  # retail: the scale ours declares
ap.add_argument("--browsers", type=int, default=6)
ap.add_argument("--cycles", type=int, default=5)
ap.add_argument("--base", required=True)
ap.add_argument("--label", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--gecko", default="")  # Gecko profile of the first browser, written when it quits
args = ap.parse_args()

TIMEOUT = 30.0
GECKO = {"MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_ENTRIES": "10000000", "MOZ_PROFILER_STARTUP_INTERVAL": "5",
         "MOZ_PROFILER_STARTUP_FEATURES": "js,stackwalk,cpu", "MOZ_PROFILER_SHUTDOWN": args.gecko,
         "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain,Renderer,Compositor,SwComposite,WRRenderBackend,WRWorker,SceneBuilder,IPC"}
record = {"goto": [], "errors": [], "geometry": [], "launch": [], "prefs": {}}  # goto: [tag, step, issued, returned or None, beacon or None]
GEOMETRY_JS = "() => [screenX, screenY, outerWidth, outerHeight, innerWidth, innerHeight, document.visibilityState, devicePixelRatio, screen.width, screen.height]"


def say(line):
    print(line, flush=True)


def hear():
    return sys.stdin.readline().strip()


def tag_of(b, c):
    return "%s-b%dc%d" % (args.label, b, c)


def beacons(path, tags, seconds):
    url = "%s/wait?p=%s&s=%.2f&t=%s" % (args.base, path, seconds, ",".join(tags))
    with urllib.request.urlopen(url, timeout=seconds + 20) as got:
        return json.load(got)


# --- ours -----------------------------------------------------------------------------------------------------------------------------

async def ours():
    from invisible_playwright import _session
    from invisible_playwright.async_api import InvisiblePlaywright

    if "still" in args.variant:  # the animations of the browser window off: a measure, never a fix
        built = _session.CommonLaunch._build_prefs
        _session.CommonLaunch._build_prefs = lambda self: {**built(self), "ui.prefersReducedMotion": 1}
    if "inproc" in args.variant:  # no GPU process: its threads run in the parent, whose shutdown profile keeps them
        with_gpu = _session.CommonLaunch._build_prefs
        _session.CommonLaunch._build_prefs = lambda self: {**with_gpu(self), "layers.gpu-process.enabled": False}
    built_now = _session.CommonLaunch._build_prefs

    def noted(self):  # which of the two switches of this measure the browser is launched with
        prefs = built_now(self)
        record["prefs"].update({k: v for k, v in prefs.items() if "cursor" in k.lower() or "reducedmotion" in k.lower() or "occlusion" in k.lower() or "gpu-process" in k or "core_owned" in k})
        return prefs

    _session.CommonLaunch._build_prefs = noted
    binary = os.environ["STEALTHFOX_E2E_BINARY"]
    options = {"show_cursor": False} if "nocursor" in args.variant else {}
    loop = asyncio.get_running_loop()
    ready, go, loaded, close = asyncio.Event(), asyncio.Event(), asyncio.Event(), asyncio.Event()
    waiting = {"ready": 0, "loaded": 0}

    def arrived(name, event):
        waiting[name] += 1
        if waiting[name] == args.browsers * args.cycles:
            event.set()

    async def goto(page, tag, path):
        issued = time.time()
        returned = None
        try:
            await page.goto(args.base + path + "?t=" + tag)
            returned = time.time()
        except Exception as failure:
            record["errors"].append((tag, path, str(failure)[:200]))
        got = await loop.run_in_executor(pool, beacons, path, [tag], 2.0 if returned else 0.1)
        record["goto"].append((tag, path, issued, returned, got.get(tag)))

    async def plain(browser, tag):
        context = page = None
        try:
            context = await browser.new_context()
            await context.route("**/again*", lambda route: route.continue_())
            page = await context.new_page()
        except Exception as failure:
            record["errors"].append((tag, "setup", str(failure)[:200]))
        arrived("ready", ready)
        await go.wait()
        if page:
            await goto(page, tag, "/")
            await goto(page, tag, "/again")
            record["geometry"].append([tag] + await page.evaluate(GEOMETRY_JS))
        arrived("loaded", loaded)
        await close.wait()
        if context:
            await context.close()

    async def full(browser, tag):
        try:
            context = await browser.new_context()
            await context.route("**/again*", lambda route: route.continue_())
            page = await context.new_page()
            await goto(page, tag, "/")
            record["geometry"].append([tag] + await page.evaluate(GEOMETRY_JS))
            await goto(page, tag, "/again")
            await page.wait_for_selector("body[data-data]")
            async with page.expect_download() as expected:
                await page.click("#dl")
            await (await expected.value).path()
            async with page.expect_popup() as expected:
                await page.focus("#open")
                await page.keyboard.press("Enter")
            await (await expected.value).close()
            await context.close()
        except Exception as failure:
            record["errors"].append((tag, "cycle", str(failure)[:200]))

    first = asyncio.Event()
    if args.gecko:
        from invisible_core import environment  # the core takes the MOZ_ variables of the host out of the engine's environment

        environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(GECKO)
    else:
        first.set()

    async def one(b):
        if b:
            await first.wait()
        elif args.gecko:
            os.environ.update(GECKO)
        start = time.time()
        try:
            async with InvisiblePlaywright(seed=20260723, binary_path=binary, headless=True, **options) as browser:
                if not b:
                    for key in GECKO:
                        os.environ.pop(key, None)
                    first.set()
                record["launch"].append(time.time() - start)
                each = full if args.mode == "full" else plain
                await asyncio.gather(*(each(browser, tag_of(b, c)) for c in range(args.cycles)))
        finally:
            first.set()

    async def steps():
        await ready.wait()
        say("##SETUP")
        await loop.run_in_executor(None, hear)
        record["go"] = time.time()
        go.set()
        await loaded.wait()
        record["loaded"] = time.time()
        say("##LOADED")
        await loop.run_in_executor(None, hear)
        close.set()

    if args.mode == "full":  # as in the bench: the browsers are launched after "go", everything is inside the window
        say("##SETUP")
        await loop.run_in_executor(None, hear)
        await asyncio.gather(*(one(b) for b in range(args.browsers)))
        return
    await asyncio.gather(steps(), *(one(b) for b in range(args.browsers)))


# --- retail ---------------------------------------------------------------------------------------------------------------------------

OPEN_JS = "return Array.from(Services.wm.getEnumerator('navigator:browser')).length;"
LOAD_JS = """
const [urls] = arguments;
const wins = Array.from(Services.wm.getEnumerator('navigator:browser'));
for (const [i, url] of urls) {
  wins[i].gBrowser.selectedBrowser.fixupAndLoadURIString(url, {triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()});
}
"""
PLACE_JS = """
return Array.from(Services.wm.getEnumerator('navigator:browser')).map(win => {
  win.moveTo(0, 0);
  win.resizeTo(win.screen.availWidth, win.screen.availHeight);
  const box = win.gBrowser.selectedBrowser.getBoundingClientRect();
  return [win.screenX, win.screenY, win.outerWidth, win.outerHeight, box.width, box.height, win.devicePixelRatio];
});
"""
PREFS_JS = """
return {recommended: Services.prefs.getBoolPref('remote.prefs.recommended', true),
        occlusion: Services.prefs.getBoolPref('widget.windows.window_occlusion_tracking.enabled', true),
        reducedMotion: Services.prefs.getIntPref('ui.prefersReducedMotion', -1),
        testmode: Services.prefs.getBoolPref('focusmanager.testmode', false),
        gpuProcess: Services.prefs.getBoolPref('layers.gpu-process.enabled', true)};
"""


def retail():
    from _retail_reference import RetailSession, retail_executable

    ready = threading.Barrier(args.browsers + 1)
    loaded = threading.Barrier(args.browsers + 1)
    go, close = threading.Event(), threading.Event()

    def chrome(session, script, argv=()):
        return session.call("chrome", "WebDriver:ExecuteScript", {"script": script, "args": list(argv)}).get("value")

    # as a user's desktop: none of Marionette's test prefs, window animations on (the runner has them off)
    wanted = {"remote.prefs.recommended": False, "ui.prefersReducedMotion": 0}
    if "drawcovered" in args.variant:
        wanted["widget.windows.window_occlusion_tracking.enabled"] = False
    if "inproc" in args.variant:
        wanted["layers.gpu-process.enabled"] = False

    first = threading.Event()
    if not args.gecko:
        first.set()

    def one(b):
        if b:
            first.wait()
        elif args.gecko:
            os.environ.update(GECKO)
        start = time.time()
        try:
            session = RetailSession(retail_executable(), args.dpr, prefs=wanted)
            try:
                session.__enter__()
            finally:
                if not b:
                    for key in GECKO:
                        os.environ.pop(key, None)
                    first.set()
        except Exception:
            record["errors"].append(("b%d" % b, "launch", traceback.format_exc()[-600:]))
            ready.wait()
            go.wait()
            loaded.wait()
            return
        try:
            try:
                for _ in range(args.cycles - 1):
                    session.call("content", "WebDriver:NewWindow", {"type": "window"})
                record["geometry"].append(["b%d" % b, chrome(session, PLACE_JS)])
                record["prefs"].update(chrome(session, PREFS_JS))
                assert chrome(session, OPEN_JS) == args.cycles
                record["launch"].append(time.time() - start)
            finally:
                ready.wait()
            go.wait()
            tags = [tag_of(b, c) for c in range(args.cycles)]
            issued = {}
            pending = {"/": {}, "/again": {}}

            def start_goto(path, indexes):
                at = time.time()
                chrome(session, LOAD_JS, [[[i, args.base + path + "?t=" + tags[i]] for i in indexes]])
                for i in indexes:
                    pending[path][tags[i]] = i
                    issued[(tags[i], path)] = at

            start_goto("/", list(range(args.cycles)))
            while pending["/"] or pending["/again"]:
                for path in ("/", "/again"):
                    if not pending[path]:
                        continue
                    got = beacons(path, list(pending[path]), 0.05)
                    done = []
                    for tag, at in got.items():
                        done.append(pending[path].pop(tag))
                        record["goto"].append((tag, path, issued[(tag, path)], None, at))
                    for tag, i in list(pending[path].items()):
                        if time.time() - issued[(tag, path)] > TIMEOUT:
                            pending[path].pop(tag)
                            record["errors"].append((tag, path, "no load beacon in 30 s"))
                            record["goto"].append((tag, path, issued[(tag, path)], None, None))
                            done.append(i)
                    if path == "/" and done:
                        start_goto("/again", done)
        except Exception:
            record["errors"].append(("b%d" % b, "run", traceback.format_exc()[-600:]))
        finally:
            try:
                loaded.wait()
                close.wait(120)
            finally:
                if args.gecko and not b:  # the profile is written while Firefox quits by itself
                    try:
                        session.call("chrome", "Marionette:Quit", {"flags": ["eForceQuit"]})
                        session._process.wait(200)
                    except Exception:
                        record["errors"].append(("b0", "quit", traceback.format_exc()[-600:]))
                session.__exit__(None, None, None)

    threads = [threading.Thread(target=one, args=(b,)) for b in range(args.browsers)]
    for thread in threads:
        thread.start()
    ready.wait()
    say("##SETUP")
    hear()
    record["go"] = time.time()
    go.set()
    loaded.wait()
    record["loaded"] = time.time()
    say("##LOADED")
    hear()
    close.set()
    for thread in threads:
        thread.join()


if args.arm == "ours":
    import concurrent.futures

    import invisible_playwright.async_api  # noqa: F401  imported before "go"

    pool = concurrent.futures.ThreadPoolExecutor(32)

say("##READY")
hear()
try:
    if args.arm == "ours":
        asyncio.run(ours())
    else:
        retail()
except Exception:
    record["errors"].append(("run", "", traceback.format_exc()[-1500:]))
with open(args.out, "w", encoding="utf-8") as out:
    json.dump(record, out)
say("##DONE")
hear()
