"""Temporary (branch probe/79-key-hunt-b): before the walk, prove that the debugger script of the job prints a hit and goes on."""
import pathlib
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, "tests")
import _kf_watch

CHILD = "import ctypes, time\nuser32 = ctypes.WinDLL('user32')\nwhile True:\n    user32.SetFocus(0)\n    time.sleep(0.5)\n"
child = subprocess.Popen([sys.executable, "-c", CHILD])
work = pathlib.Path(tempfile.mkdtemp(prefix="invpw-kf-smoke-"))
watching = _kf_watch._Watch(1, work)
try:
    time.sleep(2)
    watching.attach([child.pid])
    time.sleep(10)
    log = (work / ("cdb-%d.log" % child.pid)).read_text(errors="replace")
    print(log[-2500:])
    hits = sum(line.startswith("HIT SetFocus") for line in log.splitlines())
    print("SMOKE hits=%d" % hits)
    assert hits >= 3, "the debugger script printed %d hits of a call made twice a second" % hits
    assert "Couldn't resolve" not in log, "a breakpoint of the script did not resolve"
finally:
    child.kill()
    for process in watching.debuggers:
        try:
            process.wait(30)
        except subprocess.TimeoutExpired:
            process.kill()
