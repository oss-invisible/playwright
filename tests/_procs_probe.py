"""Probe (not for merge): which processes a session of 60 actions holds at every tenth, stock, the candidate and the published 77.65.2."""
import collections
import contextlib
import glob
import gzip
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

import psutil

ACTIONS, STEP, WARMUP = 60, 10, 5
ARMS = ("stock", "cand", "v77")
SESSIONS = ("pages", "contexts")
PREFS = re.compile(r"""["'](dom\.ipc\.(?:processCount|processPrelaunch|keepProcessesAlive|processReuse)[^"']*|fission\.[^"']*)["']\s*,\s*([^);]+)""")


def parent_of_the_browser():
    for process in psutil.Process().children(recursive=True):
        try:
            if "firefox" in process.name().lower() and "-profile" in process.cmdline():
                return process
        except psutil.Error:
            pass


def about_memory(parent):
    """pid -> (remote type as about:memory names the process, the top windows it holds). Linux only."""
    top = parent.environ().get("TMPDIR") or tempfile.gettempdir()
    found = lambda: {n for n in os.listdir(top) if n.startswith(("memory-report", "unified-memory-report", "incomplete-memory-report"))}
    before = found()
    parent.send_signal(signal.SIGRTMIN)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        new = found() - before
        if new and not any(n.startswith("incomplete") for n in new):
            break
        time.sleep(0.5)
    time.sleep(1)
    out = {}
    for n in found() - before:
        with gzip.open(os.path.join(top, n), "rt", encoding="utf-8") as source:
            for one in json.load(source)["reports"]:
                pid = re.search(r"\(pid[ =]?(\d+)\)", one["process"])
                pid = int(pid.group(1)) if pid else parent.pid
                entry = out.setdefault(pid, (re.sub(r"\s*\(pid[ =]?\d+\)", "", one["process"]).strip(), set()))
                window = re.search(r"window-objects/top\(([^)]*), id=(\d+)\)", one["path"])
                if window:
                    entry[1].add((window.group(1).replace("\\", "/")[:60], window.group(2)))
        os.remove(os.path.join(top, n))
    return out


def launched(folder):
    """What the parent's log says it was asked to launch, by remote type."""
    asked, started = collections.Counter(), collections.Counter()
    for path in glob.glob(os.path.join(folder, "*")):
        if ".child" in os.path.basename(path):
            continue
        with open(path, errors="replace") as log:
            for line in log:
                found = re.search(r"GetNewOrUsedProcess for type (\S+)", line)
                if found:
                    asked[re.sub(r":\d+", "", found.group(1))[:40]] += 1
                found = re.search(r"Launching new process immediately for type (\S+)", line)
                if found:
                    started[found.group(1)[:40]] += 1
    return dict(asked), dict(started)


def floor(tag, keeper, folder, actions):
    for _ in range(3):
        keeper.request_gc()
    time.sleep(5)  # the preallocated processes are launched with a delay
    parent = parent_of_the_browser()
    named = about_memory(parent) if os.name != "nt" else {}
    rows, kinds, total = [], collections.Counter(), 0
    for process in [parent] + parent.children(recursive=True):
        try:
            argv, name = process.cmdline(), process.name()
            uss = process.memory_full_info().uss // 1000000
        except psutil.Error:
            continue
        kind = "parent" if process.pid == parent.pid else (argv[-1] if argv else "?")
        remote, windows = named.get(process.pid, ("-", set()))
        kinds[kind] += 1
        total += uss
        rows.append("    pid %d argv=%s comm=%s remote=%s uss %d windows %d %s" % (
            process.pid, kind, name, remote, uss, len(windows), sorted(collections.Counter(url for url, _ in windows).items())))
    print("FLOOR %s actions %d: %d processes %s uss %d MB; asked %s; launched at once %s" % (
        (tag, actions, sum(kinds.values()), dict(kinds), total) + launched(folder)), flush=True)
    print("\n".join(rows), flush=True)


def prefs_of(tag, executable):
    root = os.path.dirname(executable)
    for path in glob.glob(os.path.join(root, "*.cfg")) + glob.glob(os.path.join(root, "defaults", "pref", "*.js")) + glob.glob(os.path.join(root, "browser", "defaults", "preferences", "*.js")):
        with open(path, errors="replace") as source:
            for name, value in PREFS.findall(source.read()):
                print("PREF", tag, "file", os.path.basename(path), name, value.strip(), flush=True)
    for jar in (os.path.join(root, "omni.ja"), os.path.join(root, "browser", "omni.ja")):
        try:
            with zipfile.ZipFile(jar) as archive:
                for member in archive.namelist():
                    if member.endswith(".js") and ("pref" in member.lower()):
                        for name, value in PREFS.findall(archive.read(member).decode("utf-8", "replace")):
                            print("PREF", tag, member, name, value.strip(), flush=True)
        except Exception as error:
            print("PREF", tag, "cannot read", jar, str(error)[:120], flush=True)
    parent = parent_of_the_browser()
    argv = parent.cmdline()
    profile = argv[argv.index("-profile") + 1]
    for name in ("user.js", "prefs.js"):
        with contextlib.suppress(OSError), open(os.path.join(profile, name), errors="replace") as source:
            for pref, value in PREFS.findall(source.read()):
                print("PREF", tag, "profile", name, pref, value.strip(), flush=True)


def arm(name, session, base):
    import _load

    folder = tempfile.mkdtemp(prefix="mozlog")
    os.environ["MOZ_LOG"] = "timestamp,Process:5,sync"
    os.environ["MOZ_LOG_FILE"] = os.path.join(folder, "parent")
    tag = "%s %s" % (name, session)

    @contextlib.contextmanager
    def launch():
        if name == "stock":
            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                browser = playwright.firefox.launch(headless=False)
                try:
                    yield browser, playwright.firefox.executable_path
                finally:
                    browser.close()
        else:
            from invisible_playwright import InvisiblePlaywright

            extra = {"binary_path": os.environ["INVPW_BINARY_PATH"]} if name == "cand" else {}
            running = InvisiblePlaywright(seed=20260723, headless=True, **extra)
            with running as browser:
                yield browser, extra.get("binary_path")

    with launch() as (browser, executable):
        if session == "pages":
            context = browser.new_context()

            def one():
                page = context.new_page()
                _load.visit(page, base)
                page.close()

            keeper = context.new_page()
        else:
            keeper = browser.new_context().new_page()

            def one():
                _load.context_cycle(browser, base)

        for _ in range(WARMUP):
            one()
        if session == "pages":
            prefs_of(tag, executable or parent_of_the_browser().exe())
        floor(tag, keeper, folder, 0)
        for turn in range(ACTIONS // STEP):
            for _ in range(STEP):
                one()
            floor(tag, keeper, folder, STEP * (turn + 1))


def main():
    import _load

    pythons = {"stock": sys.executable, "cand": sys.executable, "v77": os.environ["PY77"]}
    with _load.Site() as base:
        for session in SESSIONS:
            for name in ARMS:
                env = dict(os.environ)
                if name == "v77":
                    for key in ("INVISIBLE_SEAL_FILE", "INVISIBLE_CORE_PIN", "INVPW_BINARY_PATH", "STEALTHFOX_E2E_BINARY", "PYTHONPATH"):
                        env.pop(key, None)
                try:
                    run = subprocess.run([pythons[name], "-u", __file__, name, session, base], env=env, timeout=600)
                    print("ARM", name, session, "exit", run.returncode, flush=True)
                except subprocess.TimeoutExpired:
                    print("ARM", name, session, "TIMEOUT", flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        arm(*sys.argv[1:4])
    else:
        main()
