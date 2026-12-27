"""The times of the start of a video are judged over the machines that measured them, and the rows say how many those are.

The measure is tests/test_the_start_of_a_video_e2e.py and its verdict is scripts/ci_video_start_judge.py. One machine does not tell retail from retail at the margin
of a load (the counts and the two runs are in the docstring of the measure), so the verdict takes the median across the machines of a system of the differences
between ours and retail: red past 5% of retail's time AND a step of the page's clock or more, in either direction, and red when a record is missing, one too many,
short or of a system no row measures. The number of machines is the number of rows ``wrapper.e2e.video_start.<n>``, written nowhere else: every row is one leg on
each system, and a leg that does not run leaves its record missing."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ROOT / "ci" / "required-suites.json"
WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
sys.path.insert(0, str(ROOT / "scripts"))
import ci_verdict  # noqa: E402
import ci_video_start_judge as judge  # noqa: E402

VISITS = 20


def _record(system, ours, retail, visits=VISITS):
    """What one machine keeps, every visit of a browser taking the same time."""
    one = lambda value: [{key: value for key in judge.KEYS} for _ in range(visits)]
    return {"system": system, "visits_wanted": VISITS, "visits": {"ours": one(ours), "retail": one(retail)}}


def _round(differences, retail=10.0):
    """One record a machine of one system, ours ``difference`` ms past retail."""
    return [_record("windows", retail + difference, retail) for difference in differences]


def _problems(records, machines=7):
    return judge.judge(records, {"windows": machines})[1]


def test_the_same_times_on_every_machine_are_green():
    lines, problems = judge.judge(_round([0.0] * 7), {"windows": 7})
    assert problems == []
    assert len(lines) == len(judge.KEYS)


def test_a_difference_on_fewer_than_half_of_the_machines_is_no_verdict_and_on_more_it_is():
    assert _problems(_round([2.5] * 3 + [0.0] * 4)) == []
    assert len(_problems(_round([2.5] * 4 + [0.0] * 3))) == len(judge.KEYS)


def test_ours_faster_than_retail_is_red_too():
    assert len(_problems(_round([-2.0] * 7))) == len(judge.KEYS)


def test_a_difference_past_one_of_the_two_limits_only_is_green():
    assert _problems(_round([0.8] * 7, retail=10.0)) == []      # past 5% of retail, under a step of the page's clock
    assert _problems(_round([2.0] * 7, retail=50.0)) == []      # past a step of the page's clock, under 5% of retail


def test_a_record_missing_too_many_short_or_of_another_system_is_red():
    good = _round([0.0] * 7)
    assert _problems(good[:6])
    assert _problems(good + good[:1])
    assert _problems(good[:6] + [_record("windows", 10.0, 10.0, visits=VISITS - 1)])
    assert _problems(good + [_record("darwin", 10.0, 10.0)])
    assert _problems([], machines=0)


def test_every_row_of_the_measure_is_a_leg_of_both_systems_and_the_rows_are_numbered_without_a_gap():
    rows = [row for row in ci_verdict.effective_rows(str(REQUIRED)) if row["id"].startswith(judge.ROW_PREFIX)]
    numbers = sorted(int(row["id"][len(judge.ROW_PREFIX):]) for row in rows)
    assert numbers and numbers == list(range(1, len(rows) + 1))
    for row in rows:
        assert row["tests"] == ["tests/test_the_start_of_a_video_e2e.py"], row["id"]
        assert sorted(row["os"]) == sorted(judge.SYSTEMS), row["id"]
    text = WORKFLOW.read_text(encoding="utf-8")
    legs = sorted(re.findall(r"suite: (%s\d+)," % re.escape(judge.ROW_PREFIX), text))
    assert legs == sorted(row["id"] for row in rows for _ in judge.SYSTEMS)
    assert "python scripts/ci_video_start_judge.py" in text


def test_the_command_reads_the_records_of_every_artifact_and_is_red_when_one_is_missing(tmp_path, capsys):
    wanted = judge.machines(ci_verdict.effective_rows(str(REQUIRED)), "windows")
    for system in judge.SYSTEMS:
        for number in range(wanted):
            folder = tmp_path / ("%s-%d" % (system, number))
            folder.mkdir()
            (folder / judge.RECORD).write_text(json.dumps(_record(system, 10.0, 10.0)), encoding="utf-8")
    assert judge.main([str(tmp_path), "--required", str(REQUIRED)]) == 0
    (tmp_path / "linux-0" / judge.RECORD).unlink()
    assert judge.main([str(tmp_path), "--required", str(REQUIRED)]) == 1
    assert "::error::" in capsys.readouterr().out
