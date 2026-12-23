"""What the forced crash of `test_the_windows_version_is_the_declared_one_e2e.py` is red for: a reporter the engine started and the count missed, never a crash that started none.

Whether Firefox's crash handler manages to start `crashreporter.exe` is no promise (`LaunchProgram` of `nsExceptionHandler.cpp` ignores what `CreateProcess` says): run 51227324456 saw 55 of 2680
forced crashes start none. The verdict of the e2e test is this function, asked here with records, on every system."""
import test_the_windows_version_is_the_declared_one_e2e as launch

MAIN = 100


def reporter(pid, ppid=MAIN, reason="in the job of the launch (IsProcessInJob)", cmdline="crashreporter.exe C:\\x\\aaaa.dmp", outside=False):
    return {"pid": pid, "ppid": ppid, "name": "crashreporter.exe", "cmdline": cmdline, "reason": reason, "outside_the_job": outside}


def test_a_crash_that_started_no_reporter_misses_none():
    assert launch._the_reporters_not_counted([], MAIN) == []


def test_a_reporter_of_the_main_process_that_is_counted_is_not_missed():
    assert launch._the_reporters_not_counted([reporter(7)], MAIN) == []


def test_a_reporter_of_the_main_process_that_is_not_counted_is_missed():
    lost = reporter(8, reason=None, outside=True)
    assert launch._the_reporters_not_counted([reporter(7), lost], MAIN) == [lost]


def test_the_reporter_of_another_launch_a_cleanup_of_pings_and_one_gone_before_the_job_was_asked_are_not_missed():
    others = [reporter(9, ppid=555, reason=None, outside=True), reporter(10, reason=None, outside=True, cmdline="crashreporter.exe --ping-cleanup"), reporter(11, reason=None)]
    assert launch._the_reporters_not_counted(others, MAIN) == []
