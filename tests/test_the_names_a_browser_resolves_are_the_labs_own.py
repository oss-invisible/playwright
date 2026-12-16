"""The detector of the names that leave the dual-stack lab (``_dualstack_names.py``) and its column of the matrix (``names.control``).

The cases that were seen are the fragments of run 49732743388 (wrapper#690, cell windows.1), kept in ``tests/data/dualstack_names``: the Firefox log lines of the retail run (``cli46/standard``) and of ours
(``direct-cli46``) that name a host, and the questions the lab's DNS answered. On Windows the rule of the name-resolution policy covers the zone, the echoes and the connectivity service, so the names of
Mozilla's services (Remote Settings, the signature chain, telemetry) went to the DNS of the runner: they are in the log and in no record of the lab. The detector says so; the same name in the lab's DNS log
is not outside; a literal, ``localhost`` and the HTTPS question are no names asked at all; a run observed with no log file is red, not green.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path
from typing import List

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_matrix as matrix  # noqa: E402
import _dualstack_names as lab_names  # noqa: E402

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parent / "data" / "dualstack_names"
LOG = DATA / "run-49732743388-windows-1.moz.log"
DNS_LOG = DATA / "run-49732743388-windows-1.dns-log.jsonl"
#: The names of Mozilla's services the fragment shows resolved (type 0 or an ``uri=`` of a channel), and the lab's own.
MOZILLA = ["content-signature-2.cdn.mozilla.net", "firefox.settings.services.mozilla.com", "incoming.telemetry.mozilla.org"]
LAB = ["dual.test", "v6only.test"]


def lab_names_answered() -> List[str]:
    return sorted({json.loads(line)["name"] for line in DNS_LOG.read_text(encoding="utf-8").splitlines() if line})


def test_the_names_of_the_fragment_are_read_as_the_log_says_them() -> None:
    found = lab_names.names_in_lines(LOG.read_text(encoding="utf-8").splitlines())
    assert found == set(MOZILLA + LAB), found      # h3hint.test and the attachments host are in the fragment with their HTTPS question only: that is no name asked


def test_a_name_that_the_lab_never_answered_is_outside_it() -> None:
    found = lab_names.names_in_lines(LOG.read_text(encoding="utf-8").splitlines())
    assert lab_names.outside_the_lab(found, lab_names_answered()) == MOZILLA


def test_the_same_name_in_the_dns_log_of_the_lab_is_not_outside_it() -> None:
    found = lab_names.names_in_lines(LOG.read_text(encoding="utf-8").splitlines())
    assert lab_names.outside_the_lab(found, lab_names_answered() + MOZILLA) == []


def test_a_literal_localhost_and_an_https_question_are_no_names_asked() -> None:
    lines = [
        "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [198.51.100.65]<^partitionKey=%28https%2C198.51.100.65%29> type 0. [this=2000a0ad830]",
        "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [2001:db8:651::65]<> type 0. [this=2000a0ad830]",
        "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [localhost]<> type 0. [this=2000a0ad830]",
        "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [remote-settings.localhost]<> type 0. [this=2000a0ad830]",
        "2026-12-16 06:28:49.818000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [firefox-settings-attachments.cdn.mozilla.net]<> type 65. [this=2000a0ad830]",
        "2026-12-16 06:28:52.906000 UTC - [Parent 6852: Socket Thread]: V/nsHttp HappyEyeballsEvent::Tag::SendDnsQuery id=0 hostname=cloudflare-dns.com",
        "2026-12-16 06:28:53.100000 UTC - [Parent 6852: Main Thread]: V/nsHttp uri=http://[2001:db8:651::65]:80/x",
        "2026-12-16 06:28:53.100000 UTC - [Parent 6852: Main Thread]: V/nsHttp uri=http://127.0.0.1:8080/x",
    ]
    assert lab_names.names_in_lines(lines) == set()


def test_the_prefix_of_a_port_the_case_and_the_final_dot_do_not_make_a_name() -> None:
    assert lab_names.normal("_62564._https.Dual.TEST.") == "dual.test"
    assert lab_names.outside_the_lab(["_62564._https.dual.test", "DUAL.test."], ["dual.test"]) == []


def test_the_log_files_of_a_run_are_read_compressed_or_not(tmp_path: Path) -> None:
    plain, packed = tmp_path / "a.moz.log", tmp_path / "b.moz.log.gz"
    plain.write_text(LOG.read_text(encoding="utf-8"), encoding="utf-8")
    with gzip.open(packed, "wt", encoding="utf-8") as handle:
        handle.write(LOG.read_text(encoding="utf-8"))
    assert lab_names.names_in_files([plain]) == lab_names.names_in_files([packed]) == lab_names.names_in_lines(LOG.read_text(encoding="utf-8").splitlines())


def test_a_run_that_resolved_a_name_outside_the_lab_is_red_and_lists_it() -> None:
    problems = lab_names.control("retail", [LOG], lab_names_answered())
    assert len(problems) == 1 and all(name in problems[0] for name in MOZILLA) and "dual.test" not in problems[0], problems


def test_a_run_whose_names_the_lab_answered_is_green() -> None:
    assert lab_names.control("ours", [LOG], lab_names_answered() + MOZILLA) == []


def test_a_run_that_was_not_observed_is_not_judged_and_one_that_left_no_log_is_red() -> None:
    assert lab_names.control("ours", None, []) == []
    problems = lab_names.control("ours", [], [])
    assert len(problems) == 1 and "no file" in problems[0], problems


def test_the_column_of_the_matrix_is_off_today(monkeypatch: pytest.MonkeyPatch) -> None:
    assert matrix.NAMES_CONTROL_ON is False, "the column judges the names only once the lab of Windows is closed: turn it on in the change that closes it, and change this test with it"
    run = matrix.RunData(record={}, declared=None, site_log=[], echo_log=[], mozlog=[LOG])
    assert matrix.names_control_problems({"retail-x": run}, lab_names_answered()) == []


def test_the_column_of_the_matrix_lists_the_names_when_it_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(matrix, "NAMES_CONTROL_ON", True)
    seen = matrix.RunData(record={}, declared=None, site_log=[], echo_log=[], mozlog=[LOG])
    unseen = matrix.RunData(record={}, declared=None, site_log=[], echo_log=[], mozlog=None)
    problems = matrix.names_control_problems({"retail-x": seen, "ours-y": unseen}, lab_names_answered())
    assert len(problems) == 1 and problems[0].startswith("names.control retail-x: ") and "firefox.settings.services.mozilla.com" in problems[0], problems
