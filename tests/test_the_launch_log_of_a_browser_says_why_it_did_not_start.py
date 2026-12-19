"""The launch log of a browser we launch says why it did not start, and a diagnosis that breaks does not hide the error it was written for.

`open_launch_log` writes the record of the launch as the first line of `<profile>.launch.log` before the process exists, and the browser's stdout and stderr follow it. When Marionette
never writes its port, `marionette_diagnosis` prints `launch_log_report`: the record and the last lines. These tests drive the two functions on files in a temporary folder: no browser
and no process.
"""
import pytest

import webfont_probe

pytestmark = pytest.mark.unit

ENV = {"DISPLAY": ":99", "HOME": "/home/runner"}


def _launched(tmp_path, output_lines):
    """A launch log as `open_launch_log` leaves it, with `output_lines` written after the record by the 'browser'; -> (profile, executable)."""
    profile = tmp_path / "invpw-retail-x"
    executable = tmp_path / "firefox"
    log = webfont_probe.open_launch_log(profile, executable, ENV)
    try:
        log.write("".join(line + "\n" for line in output_lines).encode("utf-8"))
    finally:
        log.close()
    return profile, executable


def test_the_first_line_is_the_record_of_the_launch_with_its_fields(tmp_path):
    profile, executable = _launched(tmp_path, ["one", "two", "three"])
    assert webfont_probe.launch_log_path(profile).name == "invpw-retail-x.launch.log"
    first = webfont_probe.launch_log_path(profile).read_text(encoding="utf-8").splitlines()[0]
    assert first == webfont_probe.launch_record(executable, ENV)
    report = webfont_probe.launch_log_report(profile)
    assert report.startswith("launch: %s; user " % executable), report
    for field in ("owner of the folder of the binary: ", "DISPLAY=:99", "HOME=/home/runner", "XAUTHORITY=<unset>", "XDG_RUNTIME_DIR=<unset>"):
        assert field in report, (field, report)
    assert "the last 3 of 3 lines the browser wrote:" in report, report


def test_the_last_forty_lines_are_the_ones_printed_in_their_order(tmp_path):
    profile, _ = _launched(tmp_path, ["line %d" % n for n in range(1, 101)])
    report = webfont_probe.launch_log_report(profile)
    printed = [line.strip() for line in report.splitlines()[1:]]
    assert printed == ["line %d" % n for n in range(61, 101)], printed
    assert "the last 40 of 100 lines the browser wrote:" in report, report
    assert webfont_probe.LAUNCH_LOG_LINES == 40


def test_a_missing_launch_log_is_said_not_raised(tmp_path):
    report = webfont_probe.launch_log_report(tmp_path / "nothing")
    assert "no launch log" in report and "nothing.launch.log" in report, report
