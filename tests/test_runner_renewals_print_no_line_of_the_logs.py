"""``scripts/runner_renewals.py`` prints the times, kinds and host names of the program of GitHub's renewals, never a line of its logs; and the Windows job of the dual-stack matrix runs it whatever the job did."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import runner_renewals as renewals  # noqa: E402

pytestmark = pytest.mark.unit

SECRET = "ghs_0123456789abcdefSECRET"
LOG = """[2026-12-22 20:00:10Z INFO JobDispatcher] Successfully renew job abc, job is valid till 12/22/2026 20:10:10
[2026-12-22 20:01:10Z INFO JobDispatcher] Successfully renew job abc, job is valid till 12/22/2026 20:11:10
[2026-12-22 20:02:10Z ERR  JobDispatcher] Catch exception during renew runner jobrequest https://run-actions-2-azure-eastus.actions.githubusercontent.com/5/renewjob?sig=%s
System.Net.Http.HttpRequestException: No such host is known. (run-actions-2-azure-eastus.actions.githubusercontent.com:443)
[2026-12-22 20:05:10Z INFO Worker] Authorization: Bearer %s
""" % (SECRET, SECRET)


def test_the_report_names_the_failed_renewal_and_its_host_and_copies_nothing_else_of_a_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "Runner_20261222.log").write_text(LOG, encoding="utf-8")
    assert renewals.main(["--diag", str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert "Runner_20261222.log: 2 renewals that worked (first 2026-12-22 20:00:10Z, last 2026-12-22 20:01:10Z), 2 events" in said
    assert "  2026-12-22 20:02:10Z ERR renew-failed run-actions-2-azure-eastus.actions.githubusercontent.com" in said
    assert "  2026-12-22 20:02:10Z ERR name-not-resolved run-actions-2-azure-eastus.actions.githubusercontent.com" in said
    for copied in (SECRET, "sig=", "Bearer", "/renewjob", "HttpRequestException"):
        assert copied not in said, copied


def test_a_cancel_of_the_job_is_named_with_the_words_of_the_pattern_and_nothing_else_of_its_line() -> None:
    log = "[2026-12-22 20:03:10Z INFO JobDispatcher] Job cancellation request abc received, Authorization: Bearer %s\n" % SECRET
    log += "[2026-12-22 20:04:10Z ERR  Worker] The runner has received a shutdown signal. token=%s\n" % SECRET
    _, failed = renewals.events(log)
    assert failed == ['2026-12-22 20:03:10Z INFO lock - "job cancellation"', '2026-12-22 20:04:10Z ERR lock - "shutdown signal"']


def test_a_word_glued_to_the_words_of_a_cancel_is_never_printed() -> None:
    log = "[2026-12-22 20:03:10Z INFO JobDispatcher] job cancel_%s and cancel%s job\n" % (SECRET, SECRET)
    _, failed = renewals.events(log)
    assert not any(SECRET.lower() in row.lower() for row in failed), failed


@pytest.mark.parametrize("name", ["Runner.Listener.exe", "Runner.Worker"])
def test_the_program_of_github_is_found_with_and_without_the_suffix_of_windows(name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    psutil = pytest.importorskip("psutil")
    (tmp_path / "_diag").mkdir()
    process = type("Process", (), {"info": {"name": name, "exe": str(tmp_path / "bin" / name)}})()
    monkeypatch.setattr(psutil, "process_iter", lambda attributes: iter([process]))
    assert renewals.diag_folder() == tmp_path / "_diag"


def test_the_windows_job_of_the_matrix_reads_the_renewals_whatever_the_job_did() -> None:
    text = (HERE.parent / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8")
    job = re.search(r"(?ms)^  e2e-dualstack-windows:\n(.*?)(?=^  \S|\Z)", text).group(1)
    step = [s for s in re.split(r"(?m)^      - ", job) if "scripts/runner_renewals.py" in s]
    assert len(step) == 1 and re.search(r"(?m)^        if: always\(\)$", step[0]), step
