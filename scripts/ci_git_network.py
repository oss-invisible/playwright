#!/usr/bin/env python3
"""One git command that asks the network for something, tried again when it fails.

    python scripts/ci_git_network.py git fetch --no-tags --depth=1 origin main:refs/remotes/origin/main

A step of a workflow that sends git to the network does it through this script (tests/test_a_step_asks_the_network_more_than_once.py reads the workflows).

Why: a runner loses its network for some seconds now and then. On 2026-12-22 a job of a round got "Could not resolve host: github.com" for its
`git fetch`, 15 s after a download that had worked. The command had one try, so the round was red. `actions/checkout` and pip try again by
themselves; a git command written in a step does not.

What is tried again is the transport of a commit, never a test: nothing about the product is read here. So every failure is tried again, whatever git says
about it, and a command that fails every time ends the step with the exit code of git. `WAITS_S` is how long it waits before each new try, 110 s in all.

A command that hangs is a failure too. Git gives up a transfer that stands still for 30 s (GIT_HTTP_LOW_SPEED_*, set over what the environment says;
it leaves no lock file behind), and a command with no answer after `TRY_LIMIT_S` is ended (a `git ls-remote` got none for 120 s in job
155465175470).

Ending it ends the whole tree of the command and waits until none of its processes is left: git hands the transfer to children. An ended git also leaves
its lock files behind, and every new try then stops at the first of them (job 161659522241: a `git fetch` ended after 120 s, and the four tries after it
said "Unable to create .../shallow.lock: File exists"). So the `*.lock` files that appeared in the git folder during the ended try are removed. A lock that
was there before the try is somebody else's: it stays, and the command is red with git's own words about it.
"""
from __future__ import annotations

import ctypes
import os
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path

WAITS_S = (5, 15, 30, 60)
TRY_LIMIT_S = 120
STANDS_STILL = {"GIT_HTTP_LOW_SPEED_LIMIT": "1000", "GIT_HTTP_LOW_SPEED_TIME": "30"}
#: How long the processes of an ended command are waited for. One that is still there after it may still write, so its locks are left where they are.
GONE_LIMIT_S = 30
#: The commands that take a lock in the repository they run in. A `clone` or an `ls-remote` takes none there: a lock that appears meanwhile is not its own.
LOCKING = ("fetch", "pull")


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _git_folders(cmd, cwd=None, env=None) -> list:
    """The git folder of the repository `cmd` fetches into, and the common one where that is a linked worktree; none for any other command."""
    where, words = [], iter(cmd[1:])
    for word in words:
        if word in LOCKING:
            break
        if word == "-C":
            where += ["-C", next(words, ".")]
    else:
        return []
    done = subprocess.run(["git", *where, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    return sorted({Path(line) for line in done.stdout.splitlines()}) if done.returncode == 0 else []


def _locks(folders) -> set:
    return {lock for folder in folders for lock in folder.rglob("*.lock")}


def _kernel32():
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


class _Tree:
    """A command and every process it starts, so that all of them can be ended and waited for: a process group on Linux, a job object on Windows."""

    def __init__(self, cmd, **kwargs):
        self.job, self.held = None, []
        if os.name != "nt":
            self.proc = subprocess.Popen(cmd, start_new_session=True, **kwargs)
            return
        self.kernel = _kernel32()
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
        # started suspended (0x4) and put in the job before its first instruction: no child of it can be born outside the job
        self.proc = subprocess.Popen(cmd, creationflags=0x00000004, **kwargs)
        self.job = self.kernel.CreateJobObjectW(None, None)
        if not self.job or not self.kernel.AssignProcessToJobObject(self.job, int(self.proc._handle)):
            self.proc.kill()
            raise OSError(ctypes.get_last_error(), "the command cannot be put in a job object, so its tree could not be ended")
        ntdll.NtResumeProcess(int(self.proc._handle))

    def _living(self) -> int:
        """How many processes of the tree are left. A dead one that nobody has read yet (a zombie) neither writes nor holds a file."""
        if self.job:
            counts = (ctypes.c_uint32 * 12)()  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION: four 8-byte times, then 4-byte counts
            if not self.kernel.QueryInformationJobObject(self.job, 1, counts, ctypes.sizeof(counts), None):
                return 1
            return counts[10]  # ActiveProcesses
        if not os.path.isdir("/proc/self"):
            try:
                os.killpg(self.proc.pid, 0)
            except ProcessLookupError:
                return 0
            return 1
        living = 0
        for stat in Path("/proc").glob("[0-9]*/stat"):
            try:
                state, _, group = stat.read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[1].split()[:3]
            except OSError:
                continue
            living += int(group) == self.proc.pid and state not in "ZX"
        return living

    def _hold(self) -> None:
        """Open a handle to every process the job lists. The job's count says a process has left the job, not that it has ended: it leaves the
        count before its object is signalled, with its files still open. Only a handle opened while the job lists it can be waited on afterwards.
        A pid can pass to another process between the list and the open, so a handle is kept only if its process is of this job."""
        from ctypes import wintypes

        slots = 64
        while True:
            listed = ctypes.create_string_buffer(8 + slots * ctypes.sizeof(ctypes.c_size_t))  # JOBOBJECT_BASIC_PROCESS_ID_LIST: two counts, then the pids
            ok = self.kernel.QueryInformationJobObject(self.job, 3, listed, len(listed), None)
            assigned, count = struct.unpack_from("II", listed, 0)
            if ok or assigned <= slots:
                break
            slots = assigned + 16
        for pid in struct.unpack_from("@%dN" % (count if ok else 0), listed, 8):
            handle = self.kernel.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE, PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                continue
            member = wintypes.BOOL()
            if self.kernel.IsProcessInJob(handle, self.job, ctypes.byref(member)) and member.value:
                self.held.append(handle)
            else:
                self.kernel.CloseHandle(handle)

    def end(self, *, sleep=time.sleep) -> bool:
        """End every process of the tree and wait for them: True when none is left."""
        if self.job:
            self._hold()  # before they are told to end: afterwards the job no longer lists them
            self.kernel.TerminateJobObject(self.job, 1)
        else:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.proc.wait()
        last = time.monotonic() + GONE_LIMIT_S
        while self._living() or any(self.kernel.WaitForSingleObject(handle, 0) for handle in self.held):  # 0: that process has ended
            if time.monotonic() > last:
                return False
            sleep(0.05)
        return True

    def close(self) -> None:
        if self.job:
            for handle in (*self.held, self.job):
                self.kernel.CloseHandle(handle)
            self.job, self.held = None, []


def _wait(proc, timeout):
    return proc.wait(timeout=timeout)


def _once(cmd, *, check, timeout, **kwargs):
    """`subprocess.run(cmd, check=..., timeout=...)` for a command that fetches: at the limit its whole tree is ended and gone before the error comes out,
    and the lock files that appeared during the try are removed."""
    folders = _git_folders(cmd, kwargs.get("cwd"), kwargs.get("env"))
    before = _locks(folders)
    tree = _Tree(cmd, **kwargs)
    try:
        code = _wait(tree.proc, timeout)
    except BaseException:
        if tree.end():
            for lock in sorted(_locks(folders) - before):
                lock.unlink(missing_ok=True)
                _say("removed %s, left by the try that was ended" % lock)
        else:
            _say("a process of the ended command is still there after %d s: its lock files are left" % GONE_LIMIT_S)
        raise
    finally:
        tree.close()
    if check and code:
        raise subprocess.CalledProcessError(code, cmd)
    return subprocess.CompletedProcess(cmd, code)


def run(cmd, *, once=_once, sleep=time.sleep, say=_say, **kwargs):
    """`subprocess.run(cmd, check=True)` with as many tries as `WAITS_S` has waits, and one more. The error of the last try is the one that is raised."""
    given = kwargs.get("env")
    # over the environment, never under it: a workflow sets limits of its own for the git it runs, and a command of this script has these
    kwargs["env"] = {**(os.environ if given is None else given), **STANDS_STILL}
    for n, wait in enumerate((*WAITS_S, None), start=1):
        try:
            return once(cmd, check=True, timeout=TRY_LIMIT_S, **kwargs)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            code = getattr(exc, "returncode", None)
            what = "gave no answer in %d s" % TRY_LIMIT_S if code is None else "exited %d" % code
            say("%s %s, try %d of %d%s" % (" ".join(cmd[:2]), what, n, len(WAITS_S) + 1, "" if wait is None else ": again in %d s" % wait))
            if wait is None:
                raise
            sleep(wait)


def main(argv=None, **kwargs) -> int:
    cmd = sys.argv[1:] if argv is None else argv
    if len(cmd) < 2 or cmd[0] != "git":
        print("usage: ci_git_network.py git <command> [arguments]", file=sys.stderr)
        return 2
    try:
        run(cmd, **kwargs)
    except subprocess.CalledProcessError as exc:
        return exc.returncode
    except subprocess.TimeoutExpired:
        return 124
    return 0


if __name__ == "__main__":
    sys.exit(main())
