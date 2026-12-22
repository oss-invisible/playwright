"""A retail session ends every process it started, and waits until each is gone, so the log of its browser is free when the run is read.

THE FAULT. ``RetailSession.__exit__`` killed ``psutil.Process(<the process Popen started>).children()``. On Windows that process is the launcher of Firefox: it starts the browser and ends, and the browser is an orphan whose
``ppid`` is still the pid of the launcher (``_dualstack_machine_resolver.ProcessTree``). The launcher is not there when the session closes, so the browser was not in the set, was not killed and not waited for, and held the file
``MOZ_LOG_FILE`` names open: ``_dualstack_mozlog.compress`` then failed to remove it, ``PermissionError [WinError 32]`` at ``_dualstack_mozlog.py:120``, in the setup of the three tests of
``tests/test_dualstack_matrix_e2e.py`` (run 50654742848, job ``dualstack, windows, part 6``, file ``mozlog-retail-cli46_dual-only.-main.4404.moz.log.moz_log``). The children it did kill were not waited for either.

THE RULE. The session ends the root, every process whose command line holds its profile (unique to the session), and every descendant of those, and waits until each is gone: the event that frees what the process holds, never a time.
A process that does not end in the bound is a red run called "blocked" (the bound is a guard, never the pace of a process that ends).

Known-bad input: a "launcher" that starts a "browser" holding a file open, and ends. Old code: the browser is alive after the session closes (and, on Windows, its file cannot be removed). Green: it is gone. Nothing outside the profile is touched.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path
from typing import List, Optional

import psutil
import pytest

import _retail_reference as retail

pytestmark = pytest.mark.unit

#: The "browser": holds the log open (as the browser holds ``MOZ_LOG_FILE``), says it is ready, and stays until it is killed.
BROWSER = textwrap.dedent(
    """
    import sys, threading
    held = open(sys.argv[1], "wb")
    held.write(b"log")
    held.flush()
    print("READY", flush=True)
    threading.Event().wait()
    """
)
#: The "launcher": starts the browser given on its command line (with the profile among the arguments), waits until the browser is ready, says its pid and ends, as the launcher of Firefox on Windows does.
LAUNCHER = textwrap.dedent(
    """
    import subprocess, sys
    browser = subprocess.Popen([sys.executable, sys.argv[1], sys.argv[2], "-profile", sys.argv[3]], stdout=subprocess.PIPE, text=True)
    assert browser.stdout.readline().strip() == "READY"
    print(browser.pid, flush=True)
    """
)
#: A root that stays: starts a child and stays until it is killed (what the tree of a browser that does not end its parent looks like).
ROOT = textwrap.dedent(
    """
    import subprocess, sys, threading
    child = subprocess.Popen([sys.executable, "-c", "import threading; threading.Event().wait()"])
    print(child.pid, flush=True)
    threading.Event().wait()
    """
)
SLEEPER = "import threading; threading.Event().wait()"


def _running(pid: int) -> bool:
    try:
        process = psutil.Process(pid)
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _session(process: Optional[subprocess.Popen], profile: Path) -> retail.RetailSession:
    """A session as ``__enter__`` leaves it, for the parts ``__exit__`` reads: the process it started and its profile; no Marionette and no display."""
    session = retail.RetailSession(sys.executable, 1.0)
    session._process = process
    session._profile = str(profile)
    return session


def _orphan_of_a_launcher_that_ended(tmp_path: Path, profile: Path):
    """The launcher of the session, already ended, and the pid of the browser it left behind (holding ``held.log``)."""
    (tmp_path / "browser.py").write_text(BROWSER, encoding="utf-8")
    (tmp_path / "launcher.py").write_text(LAUNCHER, encoding="utf-8")
    launcher = subprocess.Popen([sys.executable, str(tmp_path / "launcher.py"), str(tmp_path / "browser.py"), str(tmp_path / "held.log"), str(profile)], stdout=subprocess.PIPE, text=True)
    out, _ = launcher.communicate()
    assert launcher.returncode == 0, "the launcher of the test did not run: %r" % out
    return launcher, int(out.strip())


def _kill(pids: List[int]) -> None:
    for pid in pids:
        try:
            psutil.Process(pid).kill()
        except psutil.Error:
            pass


def test_the_browser_a_launcher_left_behind_is_ended_and_its_log_is_free_when_the_session_closes(tmp_path: Path) -> None:
    profile = tmp_path / "invpw-retail-profile"
    profile.mkdir()
    launcher, browser = _orphan_of_a_launcher_that_ended(tmp_path, profile)
    try:
        assert _running(browser), "the test is not the case: the browser the launcher left behind must be running when the session closes"
        _session(launcher, profile).__exit__(None, None, None)
        assert not _running(browser), "the browser the launcher left behind (pid %d) still runs after the session closed: it holds its log open" % browser
        (tmp_path / "held.log").unlink()      # on Windows a file a process holds open cannot be removed: the PermissionError of the run
    finally:
        _kill([browser])


def test_a_browser_whose_number_was_of_a_process_listed_before_is_ended_too(tmp_path: Path) -> None:
    """The system gives the number of a process that ended to a new one, and ``psutil.process_iter`` remembers every process it has listed: a session that listed with it found, under the number of its browser, the process of before,
    which is not running, killed nothing and left the browser alive (run 51136277135, job 157919901678, Windows, pid 5436).
    Known-bad input: under the number of the browser psutil remembers a process of another birth."""
    profile = tmp_path / "invpw-retail-profile"
    profile.mkdir()
    launcher, browser = _orphan_of_a_launcher_that_ended(tmp_path, profile)
    try:
        before = psutil.Process(browser)
        before._ident = (browser, -1.0)      # the same number, another birth: what psutil compares to tell a number that was given again
        list(psutil.process_iter())
        psutil._pmap[browser] = before
        assert {p.pid: p for p in psutil.process_iter()}[browser] is before, "the test is not the case: psutil must yield the process it remembers for the number of the browser"
        _session(launcher, profile).__exit__(None, None, None)
        assert not _running(browser), "the browser (pid %d) still runs after the session closed: the session took the process psutil remembers for its number" % browser
    finally:
        _kill([browser])
        psutil.process_iter.cache_clear()


def test_a_root_that_stays_and_its_children_are_ended_and_waited_for(tmp_path: Path) -> None:
    profile = tmp_path / "invpw-retail-profile"
    profile.mkdir()
    (tmp_path / "root.py").write_text(ROOT, encoding="utf-8")
    root = subprocess.Popen([sys.executable, str(tmp_path / "root.py")], stdout=subprocess.PIPE, text=True)
    child = int(root.stdout.readline().strip())
    try:
        assert _running(root.pid) and _running(child)
        _session(root, profile).__exit__(None, None, None)
        assert root.poll() is not None and not _running(child), "the root (%s) and its child (%d, running: %s) must both be gone" % (root.poll(), child, _running(child))
    finally:
        _kill([root.pid, child])
        root.stdout.close()


def test_a_process_that_is_not_of_the_session_is_left_alone(tmp_path: Path) -> None:
    profile = tmp_path / "invpw-retail-profile"
    profile.mkdir()
    stranger = subprocess.Popen([sys.executable, "-c", SLEEPER, str(tmp_path / "another-profile")])
    launcher, browser = _orphan_of_a_launcher_that_ended(tmp_path, profile)
    try:
        _session(launcher, profile).__exit__(None, None, None)
        assert not _running(browser), "the browser of the session must be gone"
        assert stranger.poll() is None and _running(stranger.pid), "a process whose command line does not hold the profile of the session is not the session's: it must be running"
    finally:
        _kill([stranger.pid, browser])
        stranger.wait()


def test_a_process_that_does_not_end_makes_the_run_red_blocked_after_the_profile_is_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    profile = tmp_path / "invpw-retail-profile"
    profile.mkdir()
    monkeypatch.setattr(retail, "end_session_processes", lambda root_pid, profile_dir, seconds=0: [4242])
    ended = subprocess.Popen([sys.executable, "-c", "pass"])
    ended.wait()
    with pytest.raises(RuntimeError, match=r"^blocked: .*\[4242\]"):
        _session(ended, profile).__exit__(None, None, None)
    assert not profile.exists(), "the profile of the session is removed even when a process does not end"


def test_a_browser_that_is_still_alive_after_the_bound_is_given_back_and_makes_the_run_red_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The return of the live pids is the real one here (no stand-in for ``end_session_processes``): with the kill made ineffective the orphan browser is alive when the bound ends, so it must be in the answer and ``__exit__`` must say blocked.
    A function that always answered "nothing alive" would hide a live browser and pass every other test of this file."""
    profile = tmp_path / "invpw-retail-profile"
    profile.mkdir()
    launcher, browser = _orphan_of_a_launcher_that_ended(tmp_path, profile)
    try:
        with monkeypatch.context() as ineffective:
            ineffective.setattr(psutil.Process, "kill", lambda self: None)
            ineffective.setattr(retail, "SESSION_END_DEADLINE_S", 0.5)
            assert retail.end_session_processes(None, str(profile), 0.5) == [browser], "the browser that was not ended (pid %d) must be in the answer" % browser
            with pytest.raises(RuntimeError, match=r"^blocked: .*\[%d\]" % browser):
                _session(launcher, profile).__exit__(None, None, None)
            assert not profile.exists(), "the profile of the session is removed even when a process does not end"
        assert _running(browser), "the test is not the case: the browser must still be alive while the kill was ineffective"
    finally:
        _kill([browser])
