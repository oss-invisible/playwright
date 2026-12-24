"""The first page of a fresh profile, watched.

Job 158996509412 (e2e linux, part 4): ``Browser.newPage`` of a new profile had no reply in 30 s and the job said nothing else. The next time,
the job says by itself where the wait was: whether the window came (``Browser.attachedToTarget``) tells the wait before the window (the end of
FirstStartup, ``StealthFirstPage.stealthBeforeFirstWindow``) from the wait after it (the end of ``ExperimentManager.onStartup``), with the last
event of the launch, the processes and their state, the output of the parent and its log. FirstStartup itself logs nothing a test can read.

It changes no deadline and no verdict: it only prints, when the first page takes more than ``SLOW_S`` seconds or fails.
"""
import contextlib
import glob
import os
import subprocess
import sys
import threading
import time
import warnings

SLOW_S = 10
#: How long the window of a failed first page may still take to come.
LATE_S = 15
MOZ_LOG = "timestamp,sync,DocLoader:4,BCWebProgress:4"


def logged_env(env, profile_dir):
    """``env`` with the log of the first windows in the profile. A ``MOZ_LOG`` the caller already set is kept."""
    if env.get("MOZ_LOG"):
        return env
    return dict(env, MOZ_LOG=MOZ_LOG, MOZ_LOG_FILE=os.path.join(profile_dir, "first-page"))


def _processes(root):
    """``pid name state`` of the browser and its children."""
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/V", "/FO", "CSV", "/NH", "/FI", "IMAGENAME eq firefox.exe"],
                             capture_output=True, text=True, errors="replace", timeout=60).stdout
        rows = [line.strip('"').split('","') for line in out.splitlines() if line.startswith('"')]
        return ["%s %s %s" % (r[1], r[0], r[5]) for r in rows if len(r) > 5]
    table = {}
    for stat in glob.glob("/proc/[0-9]*/stat"):
        try:
            with open(stat, errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        pid = int(text.split(" ", 1)[0])
        name = text[text.index("(") + 1:text.rindex(")")]
        state, parent = text[text.rindex(")") + 2:].split()[:2]
        table[pid] = (int(parent), name, state)
    mine = {root}
    while True:
        more = {pid for pid, row in table.items() if row[0] in mine} - mine
        if not more:
            break
        mine |= more
    return ["%d %s %s" % (pid, table[pid][1], table[pid][2]) for pid in sorted(mine) if pid in table]


def _report(c, profile_dir, events, start, failed):
    lines = ["first page: %s after %.1f s" % ("FAILED" if failed else "slow", time.monotonic() - start)]
    seen = [(t - start, method) for t, method in events]
    window = [t for t, method in seen if method == "Browser.attachedToTarget"]
    lines.append("window (Browser.attachedToTarget): %s" % ("at %.1f s" % window[0] if window else "never"))
    lines.append("events: " + (", ".join("%.1f %s" % e for e in seen[-20:]) or "none"))
    process = getattr(c, "_process", None)
    if process is not None:
        lines.append("parent exit code: %s" % process.poll())
        try:
            lines.append("processes (pid name state): " + "; ".join(_processes(process.pid)))
        except Exception as e:  # the report never takes the place of the failure it reports
            lines.append("processes: %r" % e)
    lines.append("output of the browser:")
    lines.extend(c.output.tail(200) if c.output is not None else [])
    for path in sorted(glob.glob(os.path.join(profile_dir, "first-page*"))):
        if "child" in os.path.basename(path):
            continue
        with open(path, errors="replace") as f:
            lines.append("parent log %s:" % os.path.basename(path))
            lines.extend(f.read().splitlines()[-200:])
    return "\n".join(lines)


@contextlib.contextmanager
def watched_first_page(c, profile_dir):
    """Around the commands that make the first page of the connection ``c``."""
    events = []
    window = threading.Event()

    def heard(method, params, session):
        events.append((time.monotonic(), method))
        if method == "Browser.attachedToTarget":
            window.set()

    c.add_listener(heard)
    start = time.monotonic()
    try:
        yield
    except BaseException:
        window.wait(LATE_S)
        print(_report(c, profile_dir, events, start, failed=True))
        raise
    if time.monotonic() - start > SLOW_S:
        warnings.warn(_report(c, profile_dir, events, start, failed=False))
