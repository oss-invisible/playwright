"""Probe, never merged: the lab's record of the birth of processes that live a few milliseconds. Prints numbers only, never a command line."""
import os
import statistics
import subprocess
import sys
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))

import psutil

import _dualstack_machine_resolver as r

COUNT = 300

before = r.enable_process_audit()
try:
    mark = r.last_birth_record_id()
    tag = "probe" + uuid.uuid4().hex[:8]
    born = {}
    first = time.monotonic()
    for index in range(COUNT):
        child = subprocess.Popen(["cmd", "/d", "/c", "rem", "%s-%d" % (tag, index)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            born[index] = (child.pid, psutil.Process(child.pid).create_time())
        except psutil.Error:
            pass
        child.wait()
    lasted = time.monotonic() - first
    started = time.monotonic()
    births = r.read_births(mark)
    waited = time.monotonic() - started
    lines = {birth.command[-1]: birth for birth in births if birth.command and birth.command[-1].startswith(tag)}
    gaps = [abs(lines["%s-%d" % (tag, index)].time - created) * 1000 for index, (_, created) in born.items() if "%s-%d" % (tag, index) in lines]
    matched = sum(1 for _, (pid, created) in born.items() if r.birth_of(births, pid, "cmd.exe", created) is not None)
    print("processes born: %d in %.1f s; with their line in the log: %d; birth also read from the live process: %d; matched by number, image and time: %d" % (COUNT, lasted, len(lines), len(born), matched))
    if gaps:
        print("event time minus birth, ms: median %.3f, max %.3f" % (statistics.median(gaps), max(gaps)))
    print("wait for the log after the last process: %.2f s; births read since the mark: %d" % (waited, len(births)))
    for text in (r._tool("wevtutil", ["gli", r.SECURITY_LOG]), r._tool("wevtutil", ["gl", r.SECURITY_LOG])):
        for line in text.splitlines():
            if line.strip().split(":")[0] in ("fileSize", "numberOfLogRecords", "oldestRecordNumber", "maxSize", "retention", "autoBackup"):
                print(line.strip())
finally:
    r.restore_process_audit(before)
sys.exit(0 if len(lines) == COUNT and matched == len(born) else 1)
