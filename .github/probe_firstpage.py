# ruff: noqa
"""Probe (branch only, never merged): how long the first page of a new profile takes, and where the time goes, ours and retail Firefox 159."""
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

LOG_LEVELS = (("nsHostResolver", 4), ("nsSocketTransport", 5))  # log levels of the two modules
LOG_PREFS = dict({"logging." + name: level for name, level in LOG_LEVELS}, **{"logging.config.add_timestamp": True})
READ_JS = ("const {FirstStartup} = ChromeUtils.importESModule('resource://gre/modules/FirstStartup.sys.mjs');"
           "return JSON.stringify([FirstStartup.elapsed, FirstStartup._state]);")
LINE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC .*?[VDIEW]/(nsHostResolver|nsSocketTransport) (.*)")
HOST = re.compile(r"(?:host \[|host=|\bhost: |\[host )([A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+)+)")


def read_first_startup(marionette):
    marionette.call("Marionette:SetContext", {"value": "chrome"})
    return marionette.call("WebDriver:ExecuteScript", {"script": READ_JS, "args": []})["value"]


def timeline(log_base, born):
    """Per host and module: first and last line that names it, in seconds from the start of the launch. Host names only, never a line of the log."""
    seen = {}
    for path in Path(log_base).parent.glob(Path(log_base).name + "*"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            found = LINE.search(line)
            if not found:
                continue
            host = HOST.search(found.group(3))
            if not host:
                continue
            at = datetime.strptime(found.group(1), "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=timezone.utc).timestamp() - born
            first, last, count = seen.get((host.group(1), found.group(2)), (at, at, 0))
            seen[(host.group(1), found.group(2))] = (min(first, at), max(last, at), count + 1)
    for (host, module), (first, last, count) in sorted(seen.items(), key=lambda item: item[1][0]):
        print("    %-55s %-18s first %7.2f last %7.2f lines %d" % (host, module, first, last, count))


def ours(index):
    import webfont_probe
    from invisible_core import windows_version_to_declare
    from invisible_core._udp_exit import launch_proxy_command
    from invisible_core.juggler import connection as conn
    from invisible_core.launch import build_launch_plan

    binary = os.environ.get("INVPW_BINARY_PATH") or os.environ["FF"]
    profile = tempfile.mkdtemp(prefix="probe_first_")
    plan = build_launch_plan(9, profile_dir=profile, binary_path=binary, timezone="UTC", locale="en-US")
    log = os.path.join(tempfile.mkdtemp(prefix="probe_log_"), "net")
    prefs = dict(LOG_PREFS, **{"logging.config.LOG_FILE": log, "remote.prefs.recommended": False, "marionette.port": 0})
    with open(os.path.join(profile, "user.js"), "a", encoding="utf-8") as handle:
        handle.write("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()))
    born = time.time()
    c = conn.launch(binary, profile, headless=True, env=plan.env, proxy_command=launch_proxy_command(None, exit=None),
                    windows_version=windows_version_to_declare(9), argv_extra=["--marionette", "--remote-allow-system-access"], ready_timeout=120.0)
    try:
        launched = time.time()
        c.send("Browser.enable", {"attachToDefaultContext": True})
        context = c.send("Browser.createBrowserContext", {"removeOnDetach": True})
        c.send("Browser.newPage", {"browserContextId": context["browserContextId"]}, timeout=None)
        paged = time.time()
        try:
            marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port(Path(profile), timeout=30), timeout=30)
            marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
            first = read_first_startup(marionette)
        except Exception as failure:  # the figure is extra; the times stand without it
            first = "unread (%s: %s)" % (type(failure).__name__, str(failure)[:200])
    finally:
        c.close()
    print("RESULT ours %d launch %.2f newpage %.2f total %.2f firststartup %s" % (index, launched - born, paged - launched, paged - born, first), flush=True)
    if paged - born > 8 or index == 0:
        timeline(log, born)


def retail(index):
    import _retail_reference
    from _dualstack_cells import CellRetailSession

    log = os.path.join(tempfile.mkdtemp(prefix="probe_log_"), "net")
    session = CellRetailSession(_retail_reference.retail_executable(), {}, {}, first_startup=True,
                                environment={"MOZ_LOG": "timestamp," + ",".join("%s:%d" % pair for pair in LOG_LEVELS), "MOZ_LOG_FILE": log})
    born = time.time()
    with session:
        ready = time.time()
        first = session.call("chrome", "WebDriver:ExecuteScript", {"script": READ_JS, "args": []})["value"]
    print("RESULT retail %d ready %.2f firststartup %s" % (index, ready - born, first), flush=True)
    if ready - born > 8 or index == 0:
        timeline(log, born)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent.parent / "tests"))
    for name, run, count in (("ours", ours, 8), ("retail", retail, 2)):
        for number in range(count):
            try:
                run(number)
            except Exception as failure:
                print("RESULT %s %d FAILED %s: %s" % (name, number, type(failure).__name__, str(failure)[:300]), flush=True)
