"""The e2e of the context rows that ask for the resolver trap run as root in a leg of their own, `e2e (linux, resolver trap)`, and nowhere else (no browser here).

They were the last step of part 3 of the Linux e2e: 5 min 19 s (341 s the median) after a run of 16 minutes, so part 3 took 18 to 24 minutes against 16 to 18 of the other
parts, and it was the part that went past 38 minutes in 10 of 20 rounds of the branch (the measure of the 20 rounds of the branch). The same step is now the leg 4 of the
matrix of the job `e2e-linux` (`part: [1, 2, 3, 4]`), which has no row and does not run a part: the two steps that run a part (the files of the row and the run under xvfb)
are `if: matrix.part != 4`, and the step of the trap tests is `if: matrix.part == 4 && (success() || failure())`. The leg is a leg of the same matrix, and not a job of its own, so that
everything that walks the jobs (`JOBS`, `legs`, the GeoIP database, the security state, the mirror, the A/B oracle) stays true without being touched, and the preparation of the leg
(the core, the engine, the packages, the database) is the one of every leg, not a copy. Same tests, same systems, same verdict: only the where and the when change.

This test holds, reading the workflow as text:

  * the matrix is `[1, 2, 3, 4]`, and exactly ONE step with a `TRAP_NODES` is held to the leg 4 (the other is the root step of part 1, held to part 1), none to the parts 2 and 3;
  * the nodes of that step and its `TRAP_TESTS` are, by name, those of the step of part 3 of ced76fdc (the commit this leg was cut from): part 3 + the leg 4 = the part 3 of before, and its
    limit of 12 minutes, its sudo recipe and its judge are the ones of the root steps;
  * the files of the part and the run of the part do not run in the leg 4 and run in the parts 1 to 3 (`if: matrix.part != 4`), and the step of the trap is the only step of the job
    that is held to the leg;
  * the check `e2e (linux, xvfb)` needs the whole matrix and is green only when every leg is (`success` of `needs.e2e-linux.result`: a red, cancelled or skipped leg makes it red);
  * the leg is not named by the part number alone: the name of the job says `resolver trap` for the leg 4.

Known-bad inputs: the step of the trap taken out; the step back in `matrix.part == 3`; a node taken out of `TRAP_NODES` (or one put in); the leg 4 taken out of the matrix; the two steps of
the part left running in the leg 4; the check that does not need the matrix.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from test_the_root_e2e_run_in_the_root_step_and_nowhere_else import PARTS_JOB, ROW_ARGS, TRAP_LEG, _matrix_parts, _steps, step_if, step_part  # noqa: E402
from test_the_e2e_that_ask_for_the_resolver_trap_are_run_again_as_root import trap_steps  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
#: The nodes of the step of part 3 of ced76fdc (`git show ced76fdc:.github/workflows/e2e.yml`), sorted as the workflow writes them, and its `TRAP_TESTS`: 9 nodes, 51 tests once parametrized.
PART_3_OF_CED76FDC = (
    "tests/test_a_turn_name_over_tcp_goes_through_the_proxy_of_the_context_e2e.py::test_a_turn_server_named_over_tcp_is_resolved_by_the_doh_through_the_proxy_of_the_context",
    "tests/test_nothing_leaves_but_the_proxy_e2e.py::test_a_kind_of_page_work_leaves_only_through_the_proxy_of_its_context",
    "tests/test_nothing_of_a_context_leaves_but_through_its_proxy_e2e.py::test_a_beacon_sent_as_a_context_closes_resolves_through_its_proxy",
    "tests/test_nothing_of_a_context_leaves_but_through_its_proxy_e2e.py::test_a_peerconnection_of_a_torn_down_window_leaves_only_through_the_proxy",
    "tests/test_nothing_of_a_context_leaves_but_through_its_proxy_e2e.py::test_a_probe_of_a_context_leaves_only_through_its_proxy",
    "tests/test_nothing_of_a_context_leaves_but_through_its_proxy_e2e.py::test_the_native_sink_hears_a_native_lookup",
    "tests/test_nothing_of_a_context_leaves_but_through_its_proxy_e2e.py::test_the_ocsp_request_of_a_trusted_page_leaves_only_through_the_proxy",
    "tests/test_nothing_of_a_context_leaves_but_through_its_proxy_e2e.py::test_the_same_peerconnection_of_an_attached_iframe_leaves_only_through_the_proxy",
    "tests/test_nothing_of_a_context_leaves_but_through_its_proxy_e2e.py::test_two_contexts_each_resolve_their_turn_name_through_their_own_proxy",
)
PART_3_TRAP_TESTS = 51
TRAP_STEP_NAME = "The e2e of the context rows that ask for the resolver trap, as root, with the trap required"
LEG_IF = "matrix.part == %s && (success() || failure())" % TRAP_LEG
CHECK_NAME = "e2e (linux, xvfb)"


def _job(text: str, name: str) -> str:
    """The text of one job of e2e.yml, from its key to the next job's."""
    found = re.search(r"^  %s:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)" % re.escape(name), text, re.M | re.S)
    return found.group(1) if found else ""


def problems(text: str) -> list:
    """-> why the workflow does not run the resolver-trap e2e in a leg of their own (empty if it does)."""
    out = []
    job = _job(text, PARTS_JOB)
    steps = _steps(job)
    if _matrix_parts(text) != ["1", "2", "3", TRAP_LEG]:
        out.append("the matrix of %s is %s, expected 1, 2, 3 and the leg %s of the resolver trap" % (PARTS_JOB, _matrix_parts(text), TRAP_LEG))
    if "matrix.part == %s && 'resolver trap'" % TRAP_LEG not in job:
        out.append("the job %s does not name its leg %s `resolver trap`" % (PARTS_JOB, TRAP_LEG))
    held = trap_steps(job)
    if sorted(s["part"] for s in held) != ["1", TRAP_LEG]:
        out.append("the steps with a TRAP_NODES are held to %s, expected part 1 and the leg %s" % (sorted(s["part"] for s in held), TRAP_LEG))
    leg = [s for s in held if s["part"] == TRAP_LEG]
    if len(leg) == 1:
        leg = leg[0]
        if leg["name"] != TRAP_STEP_NAME:
            out.append("the step of the leg %s is called %r, expected %r" % (TRAP_LEG, leg["name"], TRAP_STEP_NAME))
        if step_if(leg["body"]) != LEG_IF:
            out.append("the step of the leg %s has `if: %s`, expected `if: %s` (it runs after a red step too)" % (TRAP_LEG, step_if(leg["body"]), LEG_IF))
        if tuple(leg["nodes"]) != PART_3_OF_CED76FDC:
            out.append("the nodes of the leg %s are not the %d of the step of part 3 of ced76fdc: missing %s, more %s" % (
                TRAP_LEG, len(PART_3_OF_CED76FDC), sorted(set(PART_3_OF_CED76FDC) - set(leg["nodes"])), sorted(set(leg["nodes"]) - set(PART_3_OF_CED76FDC))))
        if leg["count"] != PART_3_TRAP_TESTS:
            out.append("TRAP_TESTS of the leg %s is %s, the step of part 3 of ced76fdc asked for %d" % (TRAP_LEG, leg["count"], PART_3_TRAP_TESTS))
        if "timeout-minutes: 12" not in leg["body"]:
            out.append("the step of the leg %s has not the limit of 12 minutes of the step of part 3 of ced76fdc" % TRAP_LEG)
    else:
        out.append("%d steps with a TRAP_NODES are held to the leg %s, expected one" % (len(leg), TRAP_LEG))
    # the two steps of a part do not run in the leg, and run in the parts
    runner = [b for _n, b in steps if "scripts/run_e2e.py" in b and "xvfb-run" in b]
    files = [b for _n, b in steps if ROW_ARGS in b]
    if len(runner) != 1 or len(files) != 1:
        out.append("the steps of a part are not one each: the run %d, the files %d" % (len(runner), len(files)))
    else:
        for label, body in (("the run of the part", runner[0]), ("the files of the part", files[0])):
            if step_if(body) != "matrix.part != %s" % TRAP_LEG:
                out.append("%s is not `if: matrix.part != %s`: it would run in the leg of the resolver trap, or not in a part" % (label, TRAP_LEG))
    # the step of the trap is the only step of the job held to the leg
    for name, body in steps:
        if name != TRAP_STEP_NAME and step_part(body) == TRAP_LEG:
            out.append("step %r is held to the leg %s: that leg runs only the step of the trap" % (name, TRAP_LEG))
    # the check of the Linux e2e reads the whole matrix
    check = _job(text, "e2e")
    if 'name: %s' % CHECK_NAME not in check or not re.search(r"needs: \[core-on-index, e2e-linux\]", check):
        out.append("the job `%s` does not need `core-on-index` and the whole matrix e2e-linux" % CHECK_NAME)
    if "PARTS: ${{ needs.e2e-linux.result }}" not in check or 'if [ "$PARTS" != "success" ]; then' not in check or "exit 1" not in check:
        out.append("the job `%s` is not red unless the result of the whole matrix is `success`" % CHECK_NAME)
    return out


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _step(text: str, name: str) -> str:
    return next(body for step, body in _steps(_job(text, PARTS_JOB)) if step == name)


def test_the_workflow_runs_the_resolver_trap_e2e_in_a_leg_of_their_own():
    assert problems(_text()) == []


def test_the_leg_runs_the_nodes_of_part_3_of_ced76fdc_by_name():
    """Part 3 + the leg 4 = the part 3 of before: the nine nodes (51 tests) are the ones the step of part 3 ran, not one more and not one less."""
    assert len(PART_3_OF_CED76FDC) == 9 and PART_3_TRAP_TESTS == 51 and list(PART_3_OF_CED76FDC) == sorted(set(PART_3_OF_CED76FDC))
    leg = [s for s in trap_steps(_job(_text(), PARTS_JOB)) if s["part"] == TRAP_LEG]
    assert len(leg) == 1 and tuple(leg[0]["nodes"]) == PART_3_OF_CED76FDC and leg[0]["count"] == PART_3_TRAP_TESTS


def test_no_step_with_trap_nodes_is_left_in_the_parts_2_and_3():
    held = [s["part"] for s in trap_steps(_job(_text(), PARTS_JOB))]
    assert sorted(held) == ["1", TRAP_LEG] and "3" not in held and "2" not in held


def test_the_two_steps_of_a_part_do_not_run_in_the_leg_and_the_preparation_does():
    job = _job(_text(), PARTS_JOB)
    steps = _steps(job)
    runner = next(body for _n, body in steps if "scripts/run_e2e.py" in body and "xvfb-run" in body)
    files = next(body for _n, body in steps if ROW_ARGS in body)
    assert step_if(runner) == step_if(files) == "matrix.part != %s" % TRAP_LEG
    # the files step comes right before the run, as the test of the root step holds
    names = [n for n, _b in steps]
    assert names.index(next(n for n, b in steps if b is files)) + 1 == names.index(next(n for n, b in steps if b is runner))
    # the preparation (core, engine, packages, GeoIP, security state) is held to no part: it runs in every leg, the leg of the trap included
    first_part_step = next(i for i, (n, b) in enumerate(steps) if b is files)
    for name, body in steps[:first_part_step]:
        assert "matrix.part" not in step_if(body), name


def test_the_name_of_the_job_says_resolver_trap_for_the_leg_4_and_the_part_for_the_others():
    job = _job(_text(), PARTS_JOB)
    assert "    name: e2e (linux, ${{ matrix.part == 4 && 'resolver trap' || format('part {0}', matrix.part) }})\n" in job
    assert TRAP_LEG == "4"


def test_the_check_of_the_linux_e2e_needs_the_whole_matrix_and_is_red_unless_it_is_success():
    check = _job(_text(), "e2e")
    assert "name: e2e (linux, xvfb)" in check and "needs: [core-on-index, e2e-linux]" in check
    assert "PARTS: ${{ needs.e2e-linux.result }}" in check and 'if [ "$PARTS" != "success" ]; then' in check and "exit 1" in check
    # a leg that is red, cancelled or skipped makes the result of the matrix something else than `success`: the check reads that result and nothing else
    assert "needs.e2e-linux.result" in check and "needs.core-on-index.result" not in check and "continue-on-error" not in check


def test_a_workflow_without_the_step_of_the_trap_is_refused():
    text = _text()
    body = _step(text, TRAP_STEP_NAME)
    found = problems(text.replace(body, "", 1))
    assert any("expected one" in p or "held to" in p for p in found), found


def test_the_step_of_the_trap_back_in_part_3_is_refused():
    text = _text()
    body = _step(text, TRAP_STEP_NAME)
    found = problems(text.replace(body, body.replace("if: " + LEG_IF, "if: matrix.part == 3 && (success() || failure())", 1), 1))
    assert any("expected part 1 and the leg 4" in p for p in found), found


def test_a_step_of_the_trap_that_does_not_run_after_a_red_step_is_refused():
    text = _text()
    body = _step(text, TRAP_STEP_NAME)
    found = problems(text.replace(body, body.replace("if: " + LEG_IF, "if: matrix.part == 4", 1), 1))
    assert any("runs after a red step too" in p for p in found), found


def test_a_node_taken_out_of_the_trap_nodes_or_put_in_is_refused():
    text = _text()
    body = _step(text, TRAP_STEP_NAME)
    node = PART_3_OF_CED76FDC[4]
    assert "            %s\n" % node in body
    found = problems(text.replace(body, body.replace("            %s\n" % node, "", 1), 1))
    assert any("missing" in p and node in p for p in found), found
    extra = "tests/test_resolver_race_e2e.py::test_the_first_navigation_of_a_fresh_context_never_asks_the_system_resolver"
    found = problems(text.replace(body, body.replace("          TRAP_TESTS:", "            %s\n          TRAP_TESTS:" % extra, 1), 1))
    assert any("more" in p and extra in p for p in found), found
    found = problems(text.replace(body, body.replace('TRAP_TESTS: "51"', 'TRAP_TESTS: "50"', 1), 1))
    assert any("TRAP_TESTS of the leg" in p for p in found), found


def test_the_leg_4_taken_out_of_the_matrix_is_refused():
    text = _text().replace("        part: [1, 2, 3, 4]\n", "        part: [1, 2, 3]\n", 1)
    assert any("the matrix of e2e-linux" in p for p in problems(text)), problems(text)


def test_the_two_steps_of_a_part_left_running_in_the_leg_are_refused():
    text = _text()
    job = _job(text, PARTS_JOB)
    for name, body in _steps(job):
        if name.startswith("The files of this part") or name.startswith("Run this part of the e2e"):
            bare = body.replace("        if: matrix.part != 4\n", "", 1)
            assert bare != body
            assert any("would run in the leg of the resolver trap" in p for p in problems(text.replace(body, bare, 1))), name


def test_a_check_that_does_not_need_the_matrix_is_refused():
    text = _text()
    check = _job(text, "e2e")
    found = problems(text.replace(check, check.replace("needs: [core-on-index, e2e-linux]", "needs: [core-on-index]", 1), 1))
    assert any("does not need" in p for p in found), found
    found = problems(text.replace(check, check.replace('if [ "$PARTS" != "success" ]; then', 'if [ "$PARTS" = "failure" ]; then', 1), 1))
    assert any("not red unless" in p for p in found), found
