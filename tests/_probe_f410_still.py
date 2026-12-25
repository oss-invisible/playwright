"""Probe F410 (never merged): does a still tab composite in the retail Firefox too, when the preloaded New Tab page has its stories?"""
import gzip
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time

import _probe_f410_prof as base
import _probe_f410_stock as stock
from _fission_frames import Sites
from invisible_core import _headless

from invisible_playwright import InvisiblePlaywright

PAGE = """<!doctype html><meta charset=utf-8><title>still</title><p>still</p>
<script>
addEventListener('load', async () => {
  await fetch('/start', {method: 'POST', body: JSON.stringify(performance.timeOrigin)});
  if (location.search === '?auto') setTimeout(() => window.close(), 25000);
});
</script>"""
# The same Firefox pref in every arm: the home region a user in the United States has, so the stories do not wait for the region lookup.
REGION = {"browser.search.region": "US"}
# For the retail only, what the core already declares for ours: no terms of use dialog in front of a new profile.
TERMS = {"browser.preonboarding.enabled": False, "termsofuse.acceptedVersion": 4, "termsofuse.acceptedDate": "1785573000000"}
NO_STORIES = {"browser.newtabpage.activity-stream.feeds.section.topstories": False}
LOCAL = ("chrome:", "resource:", "about:", "data:", "moz-icon:", "blob:", "page-icon:", "moz-page-thumb:", "moz-extension:")
FROM, TO = 12000, 24000


def walk(node):
    yield node
    for child in node.get("processes", []):
        yield from walk(child)


def read_profile(path, origin):
    """Composites a second in seconds 12-24 of the page; in the New Tab process: its refresh ticks there and the remote images it loaded."""
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    composites, ticks, remote, local, newtab = 0, 0, set(), set(), 0
    for node in walk(profile):
        start = node.get("meta", profile["meta"]).get("startTime", profile["meta"]["startTime"])
        lo, hi = origin + FROM - start, origin + TO - start
        is_newtab = any(p.get("url") == "about:newtab" for p in node.get("pages") or [])
        newtab += is_newtab
        for thread in node.get("threads", []):
            markers = thread["markers"]
            column = {k: i for i, k in enumerate(markers["schema"])}
            strings = thread.get("stringTable") or node.get("stringTable")
            for row in markers["data"]:
                when, name = row[column["startTime"]], strings[row[column["name"]]]
                inside = when is not None and lo <= when < hi
                if thread.get("name") == "Renderer":
                    composites += inside and name.startswith("Composite #")
                elif is_newtab and thread.get("name") == "GeckoMain":
                    ticks += inside and name == "RefreshDriverTick"
                    if name in ("Image Load", "Image Paint") and len(row) > column["data"] and isinstance(row[column["data"]], dict):
                        data = row[column["data"]]
                        url = data.get("url") or data.get("name") or ""
                        url = strings[url] if isinstance(url, int) else url
                        if url:
                            (local if url.startswith(LOCAL) else remote).add(url)
    return {"composites_per_s": round(composites * 1000 / (TO - FROM), 2), "newtab_processes": newtab,
            "newtab_ticks_per_s": round(ticks * 1000 / (TO - FROM), 2), "remote_images": len(remote), "local_images": len(local),
            "sample": sorted(u[:70] for u in remote)[:3]}


def cpu_seconds(group):
    total = 0
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            fields = base.read("/proc/%s/stat" % pid).rpartition(")")[2].split()
            if len(fields) > 13 and int(fields[2]) == group:
                total += int(fields[11]) + int(fields[12])
    return total / os.sysconf("SC_CLK_TCK")


def routes(sites):
    got, started = [], threading.Event()

    def take(request):
        got.append(json.loads(request.body))
        started.set()
        return ""

    sites.route("A", "/still", PAGE)
    sites.route("A", "/start", take)
    return got, started


def say(tag, out, data):
    with open(os.path.join(out, "s-%s.json" % tag), "w") as f:
        json.dump(data, f)
    print("F410S %s %s" % (tag, json.dumps(data)), flush=True)


def ours(tag, out, ff):
    with stock.Kept(out, tag) as kept, Sites() as sites:
        got, started = routes(sites)
        with InvisiblePlaywright(seed=1, headless=True, binary_path=ff, extra_prefs=REGION) as browser:
            browser.new_page().goto(sites.url("A", "/still"))
            started.wait(60)
            time.sleep(25)
    say(tag, out, read_profile(kept.file(), got[0]))


def retail(tag, out, firefox, prefs, profiled=True):
    profile = tempfile.mkdtemp(prefix="f410-retail-")
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as f:
        f.write(stock._user_js({**stock.PROFILE_PREFS, **TERMS, **REGION, **prefs}))
    display = _headless.make_virtual_display()
    display.start()
    kept = stock.Kept(out, tag)
    cpu = None
    try:
        if profiled:
            kept.__enter__()
        with Sites() as sites:
            got, started = routes(sites)
            env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1", GDK_BACKEND="x11")
            for key, value in display.launch_env().items():
                if value is None:
                    env.pop(key, None)
                else:
                    env[key] = value
            with open(os.path.join(out, "retail-%s.log" % tag), "w") as log:
                process = subprocess.Popen([firefox, "--no-remote", "-profile", profile, sites.url("A", "/still") + "?auto"],
                                           env=env, stdout=log, stderr=log, start_new_session=True)
                try:
                    if started.wait(90):
                        time.sleep(FROM / 1000)
                        before = cpu_seconds(process.pid)
                        time.sleep((TO - FROM) / 1000)
                        cpu = round(100 * (cpu_seconds(process.pid) - before) * 1000 / (TO - FROM), 1)
                    process.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    print("F410X", tag, "the retail did not end by itself", flush=True)
                finally:
                    if process.poll() is None:  # only the group started a few lines above
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
    finally:
        if profiled:
            kept.__exit__()
        display.stop()
        shutil.rmtree(profile, ignore_errors=True)
    if not got:
        print("F410X", tag, "no result from the page", flush=True)
    elif profiled:
        say(tag, out, read_profile(kept.file(), got[0]))
    else:
        say(tag, out, {"cpu_percent_of_one_core": cpu})


def main():
    out, ff, job = os.environ["F410_OUT"], os.environ["FF"], os.environ["F410_JOB"]
    firefox = os.environ["INVPW_RETAIL_FIREFOX"]
    stock.machine(out)
    arms = [("ours", lambda t: ours(t, out, ff)), ("retail", lambda t: retail(t, out, firefox, {})),
            ("retail-nostories", lambda t: retail(t, out, firefox, NO_STORIES)),
            ("retail-cpu", lambda t: retail(t, out, firefox, {}, profiled=False)),
            ("retail-nostories-cpu", lambda t: retail(t, out, firefox, NO_STORIES, profiled=False))]
    for name, arm in arms:
        try:
            arm(job + "-" + name)
        except Exception as exc:  # the other arms still answer
            print("F410X", job, name, type(exc).__name__, str(exc)[:300], flush=True)
    for name in os.listdir(out):
        if not name.startswith("prof-"):
            continue
        full = os.path.join(out, name)
        if job == "h00":
            with open(full, "rb") as src, gzip.open(full + ".gz", "wb") as dst:
                shutil.copyfileobj(src, dst)
        os.remove(full)


if __name__ == "__main__":
    main()
