"""Probe F410 (never merged): does the retail Firefox composite on the same machine? Ours and the retail, one browser at a time."""
import collections
import gzip
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

import _probe_f410_prof as base
from _fission_frames import Sites
from invisible_core import _headless

from invisible_playwright import InvisiblePlaywright

# The page of the old test, which also runs by itself and posts what it saw when the address ends with ?auto (no automation on the retail).
AUTO = base.PAGE.replace("</script>", """
if (location.search === '?auto') {
  window.run().then(async () => {
    await fetch('/done', {method: 'POST', body: JSON.stringify([window.__raw, performance.timeOrigin])});
    setTimeout(() => window.close(), 500);
  });
}
</script>""")
# The first-run pages and the updater off, as tests/_retail_reference.py holds them, and nothing else.
PROFILE_PREFS = {"browser.shell.checkDefaultBrowser": False, "browser.aboutwelcome.enabled": False, "browser.startup.page": 0,
                 "browser.startup.homepage": "about:blank", "startup.homepage_welcome_url": "", "startup.homepage_override_url": "",
                 "browser.startup.homepage_override.mstone": "ignore", "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
                 "toolkit.telemetry.reportingpolicy.firstRun": False, "app.update.auto": False, "app.update.checkInstallTime": False,
                 "browser.tabs.warnOnClose": False, "dom.allow_scripts_to_close_windows": True}


def _user_js(prefs):
    return "".join("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)) for name, value in sorted(prefs.items()))


FILTERS = "GeckoMain,Compositor,Renderer,SoftwareVsync,RefreshDriver"


def profiler(path):
    for key in base.PROF:
        os.environ.pop(key, None)
    os.environ.update({"MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_FEATURES": "js,stackwalk,ipcmessages",
                       "MOZ_PROFILER_STARTUP_FILTERS": FILTERS, "MOZ_PROFILER_STARTUP_INTERVAL": "5", "MOZ_PROFILER_SHUTDOWN": path})


class Kept:
    """The browser's own profile, moved away from the path a shutdown background task writes over."""

    def __init__(self, out, tag):
        self.path = os.path.join(out, "prof-%s.json" % tag)
        self.real = os.path.join(out, "prof-%s.real.json" % tag)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=base.keep_the_browser_profile, args=(self.path, self.real, self.stop))

    def __enter__(self):
        profiler(self.path)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        time.sleep(3)
        self.stop.set()
        self.thread.join()
        for key in base.PROF:
            os.environ.pop(key, None)

    def file(self):
        return self.real if os.path.exists(self.real) else self.path


def measure(path, origin):
    """In seconds 12-30 of the page: the composites of the renderer, their reasons, and the refresh ticks of each content process."""
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    composites, reasons, ticks = 0, collections.Counter(), collections.Counter()
    nodes = [profile]
    while nodes:
        node = nodes.pop()
        nodes.extend(node.get("processes", []))
        start = node.get("meta", profile["meta"]).get("startTime", profile["meta"]["startTime"])
        lo, hi = origin + 12000 - start, origin + 30000 - start
        pages = [x.get("url", "") for x in node.get("pages") or []]
        for thread in node.get("threads", []):
            markers = thread["markers"]
            column = {k: i for i, k in enumerate(markers["schema"])}
            strings = thread.get("stringTable") or node.get("stringTable")
            for row in markers["data"]:
                when = row[column["startTime"]]
                if when is None or not lo <= when < hi:
                    continue
                name = strings[row[column["name"]]]
                if thread.get("name") == "Renderer":
                    if name.startswith("Composite #"):
                        composites += 1
                    elif name.startswith("Render reason "):
                        reasons[name[14:]] += 1
                elif name == "RefreshDriverTick" and thread.get("name") == "GeckoMain":
                    ticks[" ".join(u[:50] for u in pages[:3]) or "pid %s" % thread.get("pid")] += 1
    return composites, dict(reasons), dict(ticks)


def report(tag, job, raw, origin, kept, period, out):
    def whole(rows):
        rows = [r for r in rows if r[4] - r[3] <= 1.5 * period]
        return [sum(r[4] - r[3] >= 0.9 * period for r in rows), len(rows)]

    late = whole([r for r in raw if r[1] > 12000])
    bad = bool(late[1]) and late[0] / late[1] > 0.40
    found = (None, {}, {})
    try:
        found = measure(kept.file(), origin)
    except Exception as exc:  # the numbers of the page are still worth keeping
        print("F410X measure failed", type(exc).__name__, exc, flush=True)
    with open(os.path.join(out, "s-%s.json" % tag), "w") as f:
        json.dump({"tag": tag, "origin": origin, "raw": raw, "late": late, "composites": found[0], "reasons": found[1],
                   "ticks": found[2]}, f)
    print("F410X %s bad=%d late=%d/%d composites=%s reasons=%s" % (tag, bad, *late, found[0], json.dumps(found[1])), flush=True)
    print("F410T %s %s" % (tag, json.dumps(found[2])), flush=True)
    return bad


def ours(tag, job, out, ff, period, keep_prefs=None, **launch):
    with Kept(out, job + "-" + tag) as kept, Sites() as sites:
        sites.route("A", "/still", base.PAGE)
        with InvisiblePlaywright(seed=1, headless=True, binary_path=ff, **launch) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/still"))
            page.evaluate("() => { window.run(); }")
            page.wait_for_function("window.__done === true", timeout=120_000)
            raw, origin = page.evaluate("[window.__raw, performance.timeOrigin]")
            if keep_prefs:
                for line in subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout.splitlines():
                    words = line.split()
                    if "-profile" in words[:-1]:
                        user_js = os.path.join(words[words.index("-profile") + 1], "user.js")
                        if os.path.exists(user_js):
                            shutil.copy(user_js, keep_prefs)
                            break
    return report(job + "-" + tag, job, raw, origin, kept, period, out)


def retail(tag, job, out, firefox, period, prefs_file=None):
    profile = tempfile.mkdtemp(prefix="f410-retail-")
    text = ""
    if prefs_file:
        with open(prefs_file, encoding="utf-8") as f:
            text = f.read() + "\n"
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as f:
        f.write(text + _user_js(PROFILE_PREFS))
    got, done = [], threading.Event()

    def take(request):
        got.append(json.loads(request.body))
        done.set()
        return ""

    display = _headless.make_virtual_display()
    display.start()
    try:
        with Kept(out, job + "-" + tag) as kept, Sites() as sites:
            sites.route("A", "/still", AUTO)
            sites.route("A", "/done", take)
            env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1")
            for key, value in display.launch_env().items():
                if value is None:
                    env.pop(key, None)
                else:
                    env[key] = value
            env["GDK_BACKEND"] = "x11"
            with open(os.path.join(out, "retail-%s.log" % tag), "w") as log:
                process = subprocess.Popen([firefox, "--no-remote", "-profile", profile, sites.url("A", "/still") + "?auto"],
                                           env=env, stdout=log, stderr=log, start_new_session=True)
                try:
                    done.wait(120)
                    process.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    print("F410X", tag, "the retail did not end by itself", flush=True)
                finally:
                    if process.poll() is None:  # only the group started two lines above
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
    finally:
        display.stop()
        shutil.rmtree(profile, ignore_errors=True)
    if not got:
        print("F410X", tag, "no result from the page", flush=True)
        return False
    return report(job + "-" + tag, job, got[0][0], got[0][1], kept, period, out)


def machine(out):
    over = []
    for _ in range(300):
        start = time.monotonic()
        time.sleep(0.016667)
        over.append((time.monotonic() - start - 0.016667) * 1000)
    over.sort()
    lscpu = subprocess.run(["lscpu"], capture_output=True, text=True).stdout
    timers = subprocess.run("sudo -n grep -m4 -E 'resolution|hres_active|Clock Event Device' /proc/timer_list", shell=True,
                            capture_output=True, text=True).stdout
    source = "/sys/devices/system/clocksource/clocksource0/"
    data = {"lscpu": lscpu, "kernel": os.uname().release, "nproc": os.cpu_count(), "timers": timers,
            "clocksource": base.read(source + "current_clocksource").strip(), "available": base.read(source + "available_clocksource").strip(),
            "sleep_overshoot_ms": {"p50": over[150], "p95": over[285], "max": over[-1]}}
    with open(os.path.join(out, "machine.json"), "w") as f:
        json.dump(data, f)
    model = next((x.split(":", 1)[1].strip() for x in lscpu.splitlines() if x.startswith("Model name")), "?")
    print("F410M cpu=%s n=%s clock=%s overshoot_p50=%.3f p95=%.3f kernel=%s timers=%s" % (
        model, data["nproc"], data["clocksource"], over[150], over[285], data["kernel"], " ".join(timers.split())), flush=True)


def main():
    out, ff, job = os.environ["F410_OUT"], os.environ["FF"], os.environ["F410_JOB"]
    firefox = os.environ["INVPW_RETAIL_FIREFOX"]
    period = 1000.0 / base.translate_profile_to_prefs(base.generate_profile(1), timezone="America/New_York")["layout.frame_rate"]
    machine(out)
    ours_prefs = os.path.join(out, "ours-user.js")
    bad = ours("o1", job, out, ff, period, keep_prefs=ours_prefs)
    if not bad:
        bad = ours("o2", job, out, ff, period)
    if bad or job == "h00":
        retail("r-default", job, out, firefox, period)
        if os.path.exists(ours_prefs):
            retail("r-ourprefs", job, out, firefox, period, ours_prefs)
        else:
            print("F410X no user.js of ours was found", flush=True)
        ours("o-nopreload", job, out, ff, period, preload_newtab=False)
        retail("r-default2", job, out, firefox, period)
        ours("o-again", job, out, ff, period)
    for name in os.listdir(out):
        if not name.startswith("prof-"):
            continue
        full = os.path.join(out, name)
        if bad or job == "h00":
            with open(full, "rb") as src, gzip.open(full + ".gz", "wb") as dst:
                shutil.copyfileobj(src, dst)
        os.remove(full)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
