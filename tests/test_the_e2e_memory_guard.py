"""scripts/e2e_memory_guard.py: the guard that turns a machine with no memory into a red with its proof (e2e run 48707505879, job 149722355039).

* Parsing: the texts the guard reads on each system (/proc/meminfo, /proc/<pid>/status and /proc/<pid>/stat on Linux) are known texts here, and every parser runs on both
  systems. Windows has no text to parse: it reads the processes with one system call and creates no process (tests below).
* The real trip: a guard with a floor above any machine, over a child python that starts a grandchild and sleeps. The memory reader is held until the child has the
  grandchild running (a file it writes), so the first sample finds the whole tree; the guard must write LOW MEMORY with the list and the pids it ended, say on stderr
  what it saw, exit with 3, and no process of the tree may be left (the grandchild is the one that `killpg` would not reach on Linux). No time is read: the guard
  itself waits until the pids it ended are gone and the test reads the state of the grandchild when the guard has exited.
* The normal run: the child ends by itself with 5, the guard exits with 5 and writes its summary.
"""
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

GUARD = Path(__file__).resolve().parents[1] / "scripts" / "e2e_memory_guard.py"
DEADLINE_S = 180  # a hang is a failure; the test reads no time

spec = importlib.util.spec_from_file_location("e2e_memory_guard_under_test", GUARD)
guard = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = guard
spec.loader.exec_module(guard)

MEMINFO = """MemTotal:       16318464 kB
MemFree:         1203948 kB
MemAvailable:    8210492 kB
Buffers:          412356 kB
Cached:          6402112 kB
SwapTotal:       2097148 kB
"""
STATUS = """Name:\tfirefox-bin
Umask:\t0022
State:\tS (sleeping)
Tgid:\t4321
Pid:\t4321
PPid:\t1234
VmPeak:\t 2904864 kB
VmRSS:\t  524288 kB
RssAnon:\t  400000 kB
Threads:\t41
"""
STATUS_KERNEL_THREAD = "Name:\tkworker/0:1\nState:\tI (idle)\nPid:\t77\nPPid:\t2\nThreads:\t1\n"

# The child of the real trip: it starts a grandchild that sleeps, tells its pid in a file, and only then says it is ready.
TREE = r"""
import pathlib, subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3600)"])
pathlib.Path(sys.argv[1]).write_text(str(grandchild.pid))
pathlib.Path(sys.argv[2]).write_text("ready")
time.sleep(3600)
"""
# The guard of the file, with the reading of the memory held until the child says it is ready (the reading itself is the real one).
GATED = r"""
import importlib.util, os, sys, time
spec = importlib.util.spec_from_file_location("g", sys.argv[1])
g = importlib.util.module_from_spec(spec)
sys.modules["g"] = g
spec.loader.exec_module(g)
ready, real = sys.argv[2], g.read_memory
def gated():
    while not os.path.exists(ready):
        time.sleep(0.02)
    return real()
g.read_memory = gated
sys.exit(g.main(sys.argv[3:]))
"""


def alive(pid):
    """True when the process is there and has not ended (a zombie that waits to be reaped has ended)."""
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.OpenProcess(0x1000, 0, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        try:
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        return Path("/proc/%d/stat" % pid).read_text().rsplit(")", 1)[1].split()[0] not in ("Z", "X")
    except FileNotFoundError:
        return False


def test_meminfo_is_read_in_megabytes():
    available, total = guard.parse_meminfo(MEMINFO)
    assert (available, total) == (8210492 / 1024, 16318464 / 1024), "read %r from the text of /proc/meminfo" % ((available, total),)


def test_a_meminfo_without_memavailable_is_an_error_and_not_a_zero():
    with pytest.raises(ValueError, match="MemAvailable"):
        guard.parse_meminfo("MemTotal: 100 kB\nMemFree: 10 kB\n")


def test_a_status_gives_name_parent_and_resident_memory():
    proc = guard.parse_status(STATUS, 4321)
    assert proc == guard.Proc(pid=4321, ppid=1234, name="firefox-bin", mb=524288 / 1024), "read %r" % (proc,)


def test_a_kernel_thread_has_no_resident_memory_and_counts_zero():
    proc = guard.parse_status(STATUS_KERNEL_THREAD, 77)
    assert (proc.ppid, proc.name, proc.mb) == (2, "kworker/0:1", 0.0), "read %r" % (proc,)


@pytest.mark.parametrize("stat, state", [
    ("4321 (firefox-bin) S 1234 4321 4321 0 -1 4194560", "S"),
    ("55 (a b) c) Z 1 55 55 0 -1 4", "Z"),
    ("9 (sleep) R 1 9 9 0 -1 4", "R"),
])
def test_the_state_follows_the_last_bracket_of_the_name(stat, state):
    assert guard.parse_stat_state(stat) == state


def test_the_descendants_are_found_by_parent_and_the_root_is_not_among_them():
    procs = [guard.Proc(1, 0, "init", 1), guard.Proc(10, 1, "root", 1), guard.Proc(11, 10, "child", 1), guard.Proc(12, 11, "grandchild", 1),
             guard.Proc(13, 10, "child2", 1), guard.Proc(20, 1, "other", 1), guard.Proc(21, 20, "other child", 1)]
    assert sorted(guard.descendants(10, procs)) == [11, 12, 13]


def test_a_parent_pid_given_again_to_a_descendant_does_not_walk_for_ever():
    """The parent of the root ended and its pid went to a grandchild of the root: the links close a cycle through the root. The walk is stopped by a count of
    the lines it runs, so the code that does not remember what it saw fails here at once and does not fill the memory."""
    procs = [guard.Proc(10, 12, "root", 1), guard.Proc(11, 10, "child", 1), guard.Proc(12, 11, "grandchild with the pid of the dead parent", 1)]
    lines = []

    def count(frame, event, arg):
        if frame.f_code is not guard.descendants.__code__:
            return None
        if event == "line":
            lines.append(frame.f_lineno)
            if len(lines) > 1000:
                raise AssertionError("descendants() ran more than 1000 lines for 3 processes: it walks the cycle for ever")
        return count

    before = sys.gettrace()
    sys.settrace(count)
    try:
        found = guard.descendants(10, procs)
    finally:
        sys.settrace(before)
    assert sorted(found) == [11, 12], "found %r" % (found,)


def test_taskkill_names_the_pids_it_ended_and_not_the_parent_each_line_names_after_its_process():
    english = ("SUCCESS: The process with PID 6004 (child process of PID 5252) has been terminated.\n"
               "SUCCESS: The process with PID 5252 (child process of PID 100) has been terminated.\n")
    italian = "Il processo con PID 77 (processo figlio del processo con PID 76) è stato terminato.\n"
    assert guard.taskkill_pids(english) == [6004, 5252]
    assert guard.taskkill_pids(italian) == [77]


def test_the_machine_is_read_for_real():
    available, total = guard.read_memory()
    assert 0 < available <= total, "read available %r of total %r" % (available, total)
    procs = {p.pid: p for p in guard.list_processes()}
    assert os.getpid() in procs and procs[os.getpid()].mb > 0, "the process of the test is not in the list, or has no resident memory: %r" % procs.get(os.getpid())


def test_the_processes_are_read_without_creating_a_process(monkeypatch):
    # The read of the processes was `tasklist`: a process creation for every sample, which on a loaded Windows runner (four pytest workers) waited past its
    # 60 s (unit run 50687832302, job 156408131354). The guard reads the processes of both systems with no process created: any creation is an error here.
    def created(*args, **kwargs):
        raise AssertionError("list_processes created a process: %r" % (args[:1],))

    monkeypatch.setattr(subprocess, "Popen", created)
    monkeypatch.setattr(subprocess, "run", created)
    procs = {p.pid: p for p in guard.list_processes()}
    assert os.getpid() in procs, "the process of the test is not in the list of %d processes" % len(procs)


def test_the_parent_the_name_and_the_memory_of_this_process_are_read_as_the_system_says():
    me = {p.pid: p for p in guard.list_processes()}[os.getpid()]
    assert me.ppid == os.getppid(), "read parent %r, the system says %r: %r" % (me.ppid, os.getppid(), me)
    assert re.match(r"python", me.name, re.IGNORECASE) or me.name == Path(sys.executable).name, "read the name %r for the interpreter %r" % (me.name, sys.executable)
    assert me.mb > 1, "read %r MB of resident memory for a running interpreter" % me.mb


def test_the_children_of_this_process_are_found_by_parent_on_the_real_machine():
    # The parent of a process on Windows came from nowhere before (tasklist has none): the tree of the guard's child was found there only by taskkill.
    child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    try:
        found = guard.descendants(os.getpid(), guard.list_processes())
        assert child.pid in found, "the child %d that this process started is not among its descendants %r" % (child.pid, found)
    finally:
        child.stdin.close()
        child.wait()


def test_the_guard_ends_the_whole_tree_and_says_what_it_saw_when_the_memory_is_under_the_floor(tmp_path):
    log, pidfile, ready = tmp_path / "logs" / "memory-guard.log", tmp_path / "grandchild.pid", tmp_path / "ready"
    done = subprocess.run([sys.executable, "-c", GATED, str(GUARD), str(ready), "--log", str(log), "--floor-mb", "1000000000", "--",
                           sys.executable, "-c", TREE, str(pidfile), str(ready)], capture_output=True, text=True, timeout=DEADLINE_S)
    grandchild = int(pidfile.read_text()) if pidfile.exists() else None
    try:
        text = log.read_text(encoding="utf-8") if log.exists() else ""
        assert done.returncode == 3, "the guard exited %d, not 3; stderr: %s\nlog:\n%s" % (done.returncode, done.stderr[-1500:], text[-2500:])
        assert "LOW MEMORY" in text and "all the processes, by resident memory:" in text, "no LOW MEMORY or no list of the processes in the log:\n%s" % text[-2500:]
        ended = re.search(r"ended the tree of pid (\d+): pids ([\d ]+)", text)
        assert ended, "the log names no pids that were ended:\n%s" % text[-2500:]
        pids = [int(pid) for pid in ended.group(2).split()]
        assert int(ended.group(1)) in pids and grandchild in pids, "the pids ended %r do not hold the child %s and the grandchild %s" % (pids, ended.group(1), grandchild)
        assert "every pid of the tree is gone" in text, "the guard saw pids of the tree still alive after the end:\n%s" % text[-1500:]
        assert not any(alive(pid) for pid in pids), "pids of the tree are alive after the guard exited: %r" % [pid for pid in pids if alive(pid)]
        assert re.search(r"e2e memory guard: available [\d.]+ MB under the floor of 1000000000 MB at \S+Z, largest process .+ \(pid \d+\) [\d.]+ MB, the tree of pid \d+ ended, "
                         r"the whole list in .*memory-guard\.log; how to fix: .*; rule: ", done.stderr), "stderr does not say what the guard saw: %r" % done.stderr
    finally:
        if grandchild and alive(grandchild):
            guard.kill_tree(grandchild)


def test_the_guard_exits_with_the_code_of_the_child_and_writes_its_summary(tmp_path):
    log = tmp_path / "memory-guard.log"
    done = subprocess.run([sys.executable, str(GUARD), "--log", str(log), "--floor-mb", "0", "--", sys.executable, "-c", "import sys; sys.exit(5)"],
                          capture_output=True, text=True, timeout=DEADLINE_S)
    text = log.read_text(encoding="utf-8")
    assert done.returncode == 5, "the guard exited %d, not with the 5 of the child; stderr: %s\nlog:\n%s" % (done.returncode, done.stderr[-1500:], text[-2000:])
    assert "LOW MEMORY" not in text, "a guard with a floor of 0 reported low memory:\n%s" % text
    assert re.search(r"SUMMARY lowest available memory [\d.]+ MB at \S+Z; most memory used [\d.]+ MB of [\d.]+ MB", text), "no summary of the memory in the log:\n%s" % text
    assert re.search(r"SUMMARY largest process .+ \(pid \d+\) [\d.]+ MB at \S+Z", text), "no summary of the largest process in the log:\n%s" % text
    assert "the command ended with code 5" in text, "the log does not say how the command ended:\n%s" % text


def test_a_run_without_a_command_is_refused_with_what_to_write(tmp_path):
    done = subprocess.run([sys.executable, str(GUARD), "--log", str(tmp_path / "x.log")], capture_output=True, text=True, timeout=DEADLINE_S)
    assert done.returncode == 2 and "how to fix:" in done.stderr and "rule:" in done.stderr, "exit %d, stderr %r" % (done.returncode, done.stderr)
