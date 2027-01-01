"""The seconds of the Linux runs of the dual-stack matrix (``tests/gates/dualstack_run_seconds.json``) weigh the runs the lab has, and the rows of the registry fit a leg of the gate with them.

The case: in the final 13 of the engine (gate run 50691081411, wrapper ``b3dfd717``) the three legs ``wrapper.e2e.dualstack.linux.2`` to ``.4`` were cancelled at the 15 minutes of the job with no line of pytest, and the leg ``.1`` ended its two
parts at 13:09 and 13:19. No step was stuck: every one of the 220 browser runs of the eight parts finished, and the parts took 766 s to 1052 s of runs, where the division of the file of the time said 556 s for each: the file was older than the
runs it weighed. The seconds of the file are those of that run, by the time between the ends of the runs of a part (``stderr.txt`` is no start in these legs), and the rows of the registry are the parts the seconds need. A retail run behind a
proxy was measured while it waited for the first update of Nimbus, which the lab no longer asks for: its seconds are now higher than the run takes, on the safe side of the division.

* no retail run behind a proxy is asked to wait for a first update, so the file holds no run of one;
* the longest part of the division in the rows of the registry, with what a leg of the gate does around the parts, is within ``LEG_WORK_LIMIT_S``: the setup of the leg before the matrix (63 s in the job of ``linux.1`` of run
  50691081411: 23:43:11 to 23:44:14), the pytest of a part over its runs (14 s: 790 s of pytest for 776 s of runs) and the close and the upload after it (8 s: 23:57:34 to 23:57:42), the numbers of the run;
* the ``timeout_minutes`` of the rows, which a leg of the gate runs under, are the ``timeout-minutes`` of the job of the same system in e2e.yml: the time of the work and of the slowest downloads seen
  (``test_a_dualstack_job_has_the_time_of_its_work_and_of_the_slowest_downloads_seen`` of the weigh tests holds that one).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import _dualstack_matrix as m
import test_dualstack_matrix_verdict as verdict

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
SECONDS = json.loads((ROOT / "tests" / "gates" / "dualstack_run_seconds.json").read_text(encoding="utf-8"))["seconds"]

#: What a leg of the gate does besides the runs of its parts, read in the job of ``wrapper.e2e.dualstack.linux.1`` of run 50691081411 (see the module text).
LEG_SETUP_S, PYTEST_OVER_THE_RUNS_S, LEG_CLOSE_S = 63, 14, 8
#: The runs of a part vary around the seconds of the division: the parts of the same weight took 766 s to 1052 s in the gate (a fifth over and under their mean), so the division must keep a fifth in hand.
SPREAD = 1.2
#: The most the work of a Linux leg may take, in seconds: 15 minutes. The limit of the rows is longer (it has the slow downloads in it), and a longer limit lets no heavier part in.
LEG_WORK_LIMIT_S = 15 * 60


def linux_rows() -> list:
    rows = json.loads((ROOT / "ci" / "required-suites.json").read_text(encoding="utf-8"))
    return [row for row in rows if row["id"].startswith("wrapper.e2e.dualstack.linux.")]


def test_a_retail_run_behind_a_proxy_is_weighed_with_no_first_update_of_its_own():
    behind_a_proxy = [ref for cell in m.cells_catalogue() for ref in cell.references if ref.road is not None]
    assert len(behind_a_proxy) > 30, "the catalogue has retail runs behind a proxy"
    for ref in behind_a_proxy:
        assert "first_startup" not in m.build_reference_case(ref, verdict.fake_ports(), "ca.pem"), "%s: ours waits for no first update, so the retail it is read against waits for none" % ref.id
    assert not [name for name in SECONDS if "first-startup" in name], "no measure of a run the lab does not make"


def test_the_longest_part_of_the_linux_division_and_what_a_leg_of_the_gate_does_around_it_fit_the_limit_of_every_row():
    rows = linux_rows()
    labs = 2      # the parts a leg runs at the same time (DUALSTACK_PREFIXES "d1 d2" of the gate and of e2e.yml)
    parts = m.plan_parts(m.cells_catalogue(), len(rows) * labs, "linux")
    longest = max(part.seconds for part in parts)
    need = longest * SPREAD + PYTEST_OVER_THE_RUNS_S + LEG_SETUP_S + LEG_CLOSE_S
    assert need <= LEG_WORK_LIMIT_S, "the longest of the %d parts takes %.0f s of runs by the file (%.0f s with the spread of %.1f, and the leg around it), and the work of a leg has %d s" % (
        len(parts), longest, need, SPREAD, LEG_WORK_LIMIT_S)


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_the_rows_of_a_system_give_a_leg_of_the_gate_the_time_the_job_of_e2e_yml_has(system):
    """A leg of the gate does what the job of e2e.yml does, downloads first, under the ``timeout_minutes`` of its row: a row left at the time of the work alone cancels the leg in the middle of a test on a runner whose network is slow."""
    workflow = (ROOT / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8")
    job = workflow[workflow.index("\n  e2e-dualstack-%s:" % system):]
    of_the_job = int(re.search(r"\n    timeout-minutes: (\d+)", job).group(1))
    rows = json.loads((ROOT / "ci" / "required-suites.json").read_text(encoding="utf-8"))
    of_the_rows = {row["id"]: row["timeout_minutes"] for row in rows if row["id"].startswith("wrapper.e2e.dualstack.%s." % system)}
    assert of_the_rows and set(of_the_rows.values()) == {of_the_job}, "the job has %d minutes, the rows %r" % (of_the_job, of_the_rows)
