"""faulthandler's thread dump reads the frames of every thread without the GIL, and the e2e stack watchdog only with it: the hazard behind the Windows part 3 deaths.

Two proofs, each on a child python.

* What each of the two reads, and when. The main thread of the child sits in a C call that keeps the GIL (a ``read`` of its stdin through ``ctypes.PyDLL``) with both
  watchdogs armed at a period of 1 ms. ``faulthandler.dump_traceback_later(0.001, repeat=True)`` goes on writing the frames of the very thread that holds the GIL, so it
  reads them without it: the thread they belong to can free them meanwhile, and that killed the workers. The watchdog of ``tests/_stack_watchdog.py`` writes nothing until
  the GIL is free, so no frame changes under it. No clock decides: the child is let go once the first has written 50 more dumps, and it ends once the second has
  written one more.
* The stack watchdog at a period of 1 ms, on a load of 32 threads that call a recursive function and start and join a short thread, over and over, so that frames are
  created and freed all the time. It must let the child run for SURVIVAL_S = 6 s (sixty times what the dump of faulthandler let it live on CPython 3.11 and 3.12), and for
  as long as the first 20 dumps take, and end with status 0, with the dumps of the threads in the file.

The death of a child under the dump of faulthandler is NOT asked for: it is a race, and one that does not show proves nothing. On that load it came in under 100 ms on CPython
3.11 and 3.12. Since 3.13.10 and 3.14.1 the dump looks for freed frames before it reads them (python/cpython gh-140815), which makes the race rare and does not close it:
on 3.14.11 on Windows the child died after 5, 13, 17 and 40 s in four rounds, and in the fifth it was alive after 60 s and the round was red (job 157840945830).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from _waits import watch

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent
SURVIVAL_S = 6.0
LEAST_DUMPS = 20
THREADS = 32
MORE_DUMPS = 50
#: Only against a child that hangs: no verdict depends on it.
BLOCKED_AFTER_S = 120.0

HELD = """
import ctypes, faulthandler, sys, time

tests_dir, without_path, with_path = sys.argv[1:4]
sys.path.insert(0, tests_dir)
import _stack_watchdog as dog


def wait_for_more_than(dumps):
    deadline = time.monotonic() + 60
    while count() <= dumps:
        if time.monotonic() > deadline:
            sys.exit("BLOCKED: the stack watchdog wrote no dump more than %d in 60 s with the GIL free" % dumps)
        time.sleep(0.001)


def count():
    with open(with_path, encoding="utf-8", errors="replace") as log:
        return log.read().count("Timeout (")


# A C function called through PyDLL keeps the GIL until it returns.
libc = ctypes.PyDLL("ucrtbase" if sys.platform == "win32" else None)
read, write = (libc._read, libc._write) if sys.platform == "win32" else (libc.read, libc.write)
byte = ctypes.create_string_buffer(1)
without_the_gil = open(without_path, "w", encoding="utf-8")
with_the_gil = open(with_path, "w", encoding="utf-8")
dog.arm("held", 0.001, 0.001, file=with_the_gil)
wait_for_more_than(0)

# A thread that wants the GIL asks its holder for it after the switch interval, so from here the main thread lets go of it only where it blocks. The last such place is
# inside arm(), which writes under the lock a dump is written under: when it returns no dump of the watchdog is in progress, and none can start before the end of the read.
sys.setswitchinterval(1000.0)
dog.arm("held", 0.001, 0.001, file=with_the_gil)
faulthandler.dump_traceback_later(0.001, repeat=True, file=without_the_gil)
write(1, b"h", 1)
read(0, byte, 1)
faulthandler.cancel_dump_traceback_later()
sys.setswitchinterval(0.005)

wait_for_more_than(count())
dog.cancel()
"""

BUSY = """
import json, sys, threading, time

seconds, least, threads, tests_dir, log_path = float(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
if sys.platform == "win32":
    import ctypes
    ctypes.windll.kernel32.SetErrorMode(0x8003)
else:
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
sys.path.insert(0, tests_dir)

import _stack_watchdog as dog

stop = threading.Event()


def deep(n):
    if n == 0:
        return sum(i for i in range(5))
    return deep(n - 1) + 1


def churn():
    while not stop.is_set():
        deep(30)
        t = threading.Thread(target=deep, args=(10,))
        t.start()
        t.join()


class Sink:
    \"\"\"Counts the dumps and keeps the first megabyte of them in the file: a dump every millisecond would fill a disk.\"\"\"

    def __init__(self, path):
        self.file = open(path, "w", encoding="utf-8")
        self.kept = 0
        self.dumps = 0

    def write(self, text):
        self.dumps += text.count("Timeout (")
        if self.kept < 1000000:
            self.kept += self.file.write(text)

    def flush(self):
        self.file.flush()


sink = Sink(log_path)
dog.arm("stress", 0.001, 0.001, file=sink)

workers = [threading.Thread(target=churn, daemon=True) for _ in range(threads)]
for w in workers:
    w.start()
time.sleep(seconds)
# A slow machine gets the time it needs for the dumps the test reads, up to a guard against a watchdog that writes none.
guard = time.monotonic() + 60
while sink.dumps < least and time.monotonic() < guard:
    time.sleep(0.01)
stop.set()
dog.cancel()
for w in workers:
    w.join()
print(json.dumps({"survived": True, "dumps": sink.dumps}))
"""


def _dumps(log: Path) -> list:
    """The dumps of a file, each from its ``Timeout (`` line on; the last one may be half written."""
    return log.read_text(encoding="utf-8", errors="replace").split("Timeout (")[1:]


def test_the_dump_of_faulthandler_reads_a_thread_that_holds_the_gil_and_the_stack_watchdog_waits_for_the_gil(tmp_path):
    script = tmp_path / "child_held.py"
    script.write_text(HELD, encoding="utf-8")
    without, holding = tmp_path / "without_the_gil.log", tmp_path / "with_the_gil.log"
    child = subprocess.Popen([sys.executable, str(script), str(TESTS), str(without), str(holding)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        said = child.stdout.read(1)
        assert said == b"h", "the child ended before its main thread held the GIL: %r" % child.communicate(timeout=BLOCKED_AFTER_S)[1][-800:]
        first, by_the_watchdog = len(_dumps(without)), len(_dumps(holding))
        seen = watch(lambda: len(_dumps(without)), lambda dumps: dumps >= first + MORE_DUMPS, BLOCKED_AFTER_S, lambda: time.sleep(0.01))
        assert seen.ok, "BLOCKED: faulthandler wrote %s dumps in %d s while a thread held the GIL, %d more were expected: does its dump take the GIL now?" % (
            seen.history[-1][1] - first, BLOCKED_AFTER_S, MORE_DUMPS)
        last = _dumps(without)[-2]
        held_at = 'File "%s", line %d in <module>' % (script, HELD.splitlines().index("read(0, byte, 1)") + 1)
        assert held_at in last, "the dump written while the main thread held the GIL does not show it in the call that holds it (%s): %r" % (held_at, last)
        assert len(_dumps(holding)) == by_the_watchdog, "the stack watchdog wrote %d dumps while another thread held the GIL: it reads frames that thread can free" % (
            len(_dumps(holding)) - by_the_watchdog)
        _, errors = child.communicate(b"g", timeout=BLOCKED_AFTER_S)
        assert child.returncode == 0, "the child ended with status %s: %r" % (child.returncode, errors[-800:])
        assert len(_dumps(holding)) > by_the_watchdog, "the stack watchdog wrote nothing once the GIL was free again"
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate()


def test_the_stack_watchdog_survives_the_same_load_for_sixty_times_as_long(tmp_path):
    script, log = tmp_path / "child_busy.py", tmp_path / "dumps.log"
    script.write_text(BUSY, encoding="utf-8")
    done = subprocess.run([sys.executable, str(script), str(SURVIVAL_S), str(LEAST_DUMPS), str(THREADS), str(TESTS), str(log)], capture_output=True, text=True,
                          timeout=SURVIVAL_S + BLOCKED_AFTER_S)
    assert done.returncode == 0, "the child ended with status %s, stderr %r" % (done.returncode, done.stderr[-800:])
    result = json.loads(done.stdout)
    assert result["survived"] and result["dumps"] >= LEAST_DUMPS, result
    text = log.read_text(encoding="utf-8", errors="replace")
    assert "Timeout (" in text and "Thread 0x" in text and "in churn" in text
