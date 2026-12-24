"""Every file of an e2e row that e2e.yml runs by the names of its files is named in a step of e2e.yml, or is a declared debt: a file counted in a row and run by no step of the branch round is red here.

The hole (run 50685517722, branch lab77/connect80-https-rr at 5e9ffc6e). The test of an http page in a CONNECT to its origin was added to the row ``wrapper.e2e.doh`` (the list of its files in ``ci/required-suites.json``
and a fragment of ``ci/required-suites.d/``), and every check of the repository was green: ``test_the_e2e_suite_is_accounted_for.py`` takes the files of the rows against the e2e tests the collection finds (a file is in one row, or is a named exclusion with its
reason, a free text), and ``test_every_exact_row_collects_its_minimum.py`` takes the minimum of a row against what a ``--collect-only`` finds in its files. Neither reads ``e2e.yml``. The candidate runs the row whole (the gate takes its files from the row), but the branch round
runs some rows by the NAMES of their files in steps of ``e2e.yml``: the file nobody named there was counted (+1 in the fragment) and never run, and the branch round that was to measure it ended green without it.

What is checked. For every row ``wrapper.e2e.*`` of ``ci/required-suites.json`` that ``e2e.yml`` runs by the names of its files (it names at least one of them in a line that is not a comment, and no step takes the row's files from the row: ``--suite <row>``): every file of the row is named
in a line of ``e2e.yml`` that is not a comment (a comment that names a file runs nothing), or is in ``DEBT`` with its reason. The files a step takes from the row (``scripts/ci_verdict.py args --suite ...``) are run by the row, and the rows that ``e2e.yml`` names no file of are out of
the perimeter: the whole-suite rows, the fake web (run as a row), and the rows the candidate alone runs (the census below). A node entry (``file::test``) is the file.

The census of the debt (this commit, the rows of ``ci/required-suites.json`` against ``e2e.yml``): two rows are run by name and only in part, ``wrapper.e2e.udp`` (6 files that no step of ``e2e.yml`` names) and ``wrapper.e2e.doh`` (11). The 17 files are the debt, each with the reason that the
candidate runs them by their row; the debt only SHORTENS: a file that a step names leaves it (a stale entry is red), and a new file is never added to it in silence (``DEBT_COUNT`` is changed by hand, together with the list). The rows that ``e2e.yml`` names no file of
(``wrapper.e2e.web``, ``.page``, ``.stock_twin.*``, ``.fontconfig``, ``.securitystate``, ``.host_floor``, ``.doh_native``) are the candidate's alone, and a branch round never ran them: a widening of the perimeter to them is a decision of the pm and a census first.

Known-bad inputs, on a workflow and rows written in this file: a row whose second file no step names (red, with the file and the row); the same file only in a comment (red); the same file in ``DEBT`` (green); the same row taken from the row by a step (green); and the real rows against
the real workflow without the step that runs the file of the CONNECT (red with that file). The green case is the state of the repository.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ROOT / "ci" / "required-suites.json"
WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
CONNECT_FILE = "tests/test_an_http_page_in_a_connect_to_the_origin_reads_as_retail_in_the_absolute_form_when_the_origin_has_an_https_record_e2e.py"

_BY_THE_ROW = "the candidate runs it by its row (the gate takes the files of the row from ci/required-suites.json); no step of e2e.yml names it, so the branch round does not run it"
#: file -> why no step of e2e.yml names it. May only SHORTEN: a file that a step names is taken out (a stale entry is red below), and DEBT_COUNT is changed by hand with the list.
DEBT = {
    "tests/test_a_held_ice_port_blinds_the_loopback_checks_e2e.py": _BY_THE_ROW,
    "tests/test_a_page_over_ipv6_gathers_on_a_machine_declared_without_it_e2e.py": _BY_THE_ROW,
    "tests/test_declared_host_network_e2e.py": _BY_THE_ROW,
    "tests/test_preload_newtab_turns_the_privileged_about_process_off_e2e.py": _BY_THE_ROW,
    "tests/test_the_association_is_ready_when_the_peerconnection_is_born_e2e.py": _BY_THE_ROW,
    "tests/test_turn_over_tcp_is_tried_for_real_e2e.py": _BY_THE_ROW,
    "tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py": _BY_THE_ROW,
    "tests/test_a_proxied_request_is_upgraded_by_the_https_record_as_retail_in_trr_mode_3_e2e.py": _BY_THE_ROW,
    "tests/test_a_refused_first_doh_connect_is_retried_e2e.py": _BY_THE_ROW,
    "tests/test_connections_are_split_by_top_level_site_behind_a_proxy_e2e.py": _BY_THE_ROW,
    "tests/test_doh_under_stress_e2e.py": _BY_THE_ROW,
    "tests/test_the_channel_of_a_proxied_request_connects_as_retail_with_happy_eyeballs_in_trr_mode_3_e2e.py": _BY_THE_ROW,
    "tests/test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_as_retail_with_happy_eyeballs_in_trr_mode_3_e2e.py": _BY_THE_ROW,
    "tests/test_the_hosts_file_of_the_host_is_never_read_e2e.py": _BY_THE_ROW,
    "tests/test_the_links_of_a_page_are_resolved_as_on_retail_behind_a_proxy_e2e.py": _BY_THE_ROW,
    "tests/test_the_road_follows_the_exit_against_retail_e2e.py": _BY_THE_ROW,
    "tests/test_the_zone_follows_the_exit_against_retail_e2e.py": _BY_THE_ROW,
    "tests/test_a_change_of_the_persona_file_reaches_a_service_worker_and_a_dedicated_worker_e2e.py": _BY_THE_ROW,
    "tests/test_an_exit_change_and_a_persona_file_change_in_one_session_are_read_by_every_surface_e2e.py": _BY_THE_ROW,
}
#: Changed by hand, together with the list above: a debt is a test the branch round does not run, and it may not be added in silence.
DEBT_COUNT = 19

HOW = ("how to fix: name the file in a step of .github/workflows/e2e.yml (a line of a `run:`, with its step limit, its junit and its count of tests; the network cells jobs take one as a part), "
       "or, if the branch round cannot run it, add it to DEBT of tests/test_every_file_of_a_row_that_e2e_yml_runs_by_name_is_named_in_a_step_there.py with the reason and raise DEBT_COUNT")
RULE = ("rule: a file counted in a row (ci/required-suites.json, its fragment) that e2e.yml runs by the names of its files and no step names is a test the branch round never ran "
        "(run 50685517722: the CONNECT test was counted +1 in wrapper.e2e.doh and no step ran it)")


def code_of(workflow_text: str) -> str:
    """The workflow without its comment lines: a comment that names a file runs nothing."""
    return "\n".join(line for line in workflow_text.splitlines() if not line.lstrip().startswith("#"))


def rows_taken_from_the_row(code: str) -> list:
    """The ``--suite`` values of the steps that take their files from a row; a name with an expression (``wrapper.e2e.suite.linux.${{ matrix.part }}``) is kept up to the expression."""
    return re.findall(r'--suite\s+"?([^\s"]+)"?', code)


def is_named(file: str, code: str) -> bool:
    """The file is a word of the code (not the end of another path: ``tests/test_e2e.py`` is not in ``tests/test_x_e2e.py``)."""
    return re.search(r"(?<![\w/.-])%s(?![\w.-])" % re.escape(file), code) is not None


def files_of(row: dict) -> list:
    return sorted({entry.split("::")[0] for entry in row.get("tests", [])})


def problems(rows: list, workflow_text: str, debt: dict) -> list:
    code = code_of(workflow_text)
    taken = rows_taken_from_the_row(code)
    found = []
    for row in rows:
        ident = row["id"]
        if not ident.startswith("wrapper.e2e."):
            continue
        if any(ident == t or (t.endswith("${{") and ident.startswith(t[:-3])) for t in taken):
            continue
        files = files_of(row)
        named = [f for f in files if is_named(f, code)]
        if not named:
            continue
        for file in files:
            if is_named(file, code) or file in debt:
                continue
            found.append("%s: the row %s counts the file %s, e2e.yml runs the row by the names of its files (%d of %d are named) and no step names it\n    %s\n    %s"
                         % (WORKFLOW.name, ident, file, len(named), len(files), HOW, RULE))
    return found


def _rows() -> list:
    return json.loads(REQUIRED.read_text(encoding="utf-8"))


def test_every_file_of_a_row_that_e2e_yml_runs_by_name_is_named_in_a_step_or_is_a_declared_debt():
    found = problems(_rows(), WORKFLOW.read_text(encoding="utf-8"), DEBT)
    assert not found, "%d file(s) counted and not run by the branch round:\n  %s" % (len(found), "\n  ".join(found))


def test_the_debt_is_what_the_workflow_leaves_unnamed_and_its_count_is_written_by_hand():
    code = code_of(WORKFLOW.read_text(encoding="utf-8"))
    taken = rows_taken_from_the_row(code)
    unnamed = set()
    for row in _rows():
        ident = row["id"]
        if not ident.startswith("wrapper.e2e.") or any(ident == t or (t.endswith("${{") and ident.startswith(t[:-3])) for t in taken):
            continue
        files = files_of(row)
        if any(is_named(f, code) for f in files):
            unnamed.update(f for f in files if not is_named(f, code))
    stale = sorted(set(DEBT) - unnamed)
    assert not stale, "the debt names file(s) that a step now names, or that no row run by name counts: take them out of DEBT (it only shortens): %s" % stale
    assert len(DEBT) == DEBT_COUNT, "DEBT has %d files and DEBT_COUNT says %d: a debt is not added in silence" % (len(DEBT), DEBT_COUNT)
    assert all(DEBT.values()), "every file of the debt has its reason"


ROW = {"id": "wrapper.e2e.doh", "tests": ["tests/a_e2e.py", "tests/b_e2e.py::test_one"]}
RUN_A = "      - name: a\n        run: |\n          python -m pytest tests/a_e2e.py -m e2e\n"


@pytest.mark.parametrize(
    "rows, workflow, debt, expected",
    [
        pytest.param([ROW], RUN_A, {}, ["tests/b_e2e.py"], id="a-second-file-no-step-names-is-red"),
        pytest.param([ROW], RUN_A + "      # tests/b_e2e.py runs somewhere else\n", {}, ["tests/b_e2e.py"], id="a-file-named-only-in-a-comment-is-red"),
        pytest.param([ROW], RUN_A, {"tests/b_e2e.py": "why"}, [], id="a-declared-debt-is-green"),
        pytest.param([ROW], RUN_A + "          python -m pytest tests/b_e2e.py::test_one\n", {}, [], id="a-file-named-by-a-step-is-green"),
        pytest.param([ROW], RUN_A + "          python scripts/ci_verdict.py args --required ci/required-suites.json --suite wrapper.e2e.doh --os linux\n", {}, [], id="a-row-taken-from-the-row-is-green"),
        pytest.param([ROW], "      - name: nothing\n        run: echo\n", {}, [], id="a-row-the-workflow-names-no-file-of-is-out-of-the-perimeter"),
    ],
)
def test_known_bad_and_green_inputs(rows, workflow, debt, expected):
    found = problems(rows, workflow, debt)
    assert [f for f in expected if any(("file %s," % f) in line for line in found)] == expected and len(found) == len(expected), found


def test_the_real_rows_against_the_workflow_without_the_step_of_the_connect_file_name_that_file():
    """The state of the branch at 5e9ffc6e: the file is counted in the row and no step names it."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert CONNECT_FILE in code_of(text), "the step that runs the file of the CONNECT is gone from e2e.yml"
    old = "\n".join(line for line in text.splitlines() if CONNECT_FILE not in line)
    found = problems(_rows(), old, DEBT)
    assert len(found) == 1 and ("file %s," % CONNECT_FILE) in found[0] and "wrapper.e2e.doh" in found[0], found
