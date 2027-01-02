"""The parts of the dual-stack matrix, on Linux and on Windows, are weighed by the seconds a run takes on that system, not by the visits it makes (``_dualstack_matrix.plan_parts``).

A run of a browser that goes through a proxy whose exit has only IPv6 takes minutes while one with the same number of visits elsewhere takes seconds, so a division that counts visits gave one part more than twice the
time of another. The seconds of every run of the Linux legs of one run of the matrix are in ``tests/gates/dualstack_run_seconds.json``, those of the Windows legs of several runs (the longest of each name) in ``tests/gates/dualstack_run_seconds_windows.json``
(the source and the way they were read are written in each). On Windows the same run is not the same time: in run 50541882455, one of the runs the Windows file comes from, the longest runs are two of ours (``ours-http-525-late`` 98 s and ``ours-udp-every-port-socks5-names-only`` 96 s), while the seven retail references behind a SOCKS5 proxy (``retail-clipx_socks5-*_standard`` and ``retail-clipx_socks5-both-v4-names-only-udp-carries-every-port_standard``) took 4 to 6 s; in the earlier run 50532641522 those seven took 94 to 98 s there (the six that run on Linux too took 6 to 8 s on Linux).

* no part takes more, by the seconds of its system, than the mean of the parts plus the longest single run (a division by whole runs cannot be sure of less), and the division by visits does take more;
* the division keeps every cell once and the diagnoses in one part, the same set of cells as the division by visits;
* a measured run takes its measure on its system, and a run with no measure takes the seconds of the longest run measured on that system.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

import pytest

import _dualstack_matrix as m

pytestmark = pytest.mark.unit

SECONDS = json.loads((Path(__file__).resolve().parent / "gates" / "dualstack_run_seconds.json").read_text(encoding="utf-8"))["seconds"]
SECONDS_WINDOWS = json.loads((Path(__file__).resolve().parent / "gates" / "dualstack_run_seconds_windows.json").read_text(encoding="utf-8"))["seconds"]
SECONDS_OF = {"linux": SECONDS, "windows": SECONDS_WINDOWS}
PARTS = 14         # the parts of the Linux rows of ci/required-suites.json


def parts_of_the_rows(system: str) -> int:
    """The parts the jobs of ``system`` run: its rows ``wrapper.e2e.dualstack.<system>.*`` of ci/required-suites.json, one part each (the step of e2e.yml that sets DUALSTACK_PARTS counts them the same way)."""
    rows = json.loads((Path(__file__).resolve().parent.parent / "ci" / "required-suites.json").read_text(encoding="utf-8"))
    return len([row for row in rows if row["id"].startswith("wrapper.e2e.dualstack.%s." % system)])


PARTS_WINDOWS = parts_of_the_rows("windows")


def name(text: str) -> str:
    return "".join(c if c.isalnum() or c in "-." else "_" for c in text)


def run_names(part: m.PartPlan) -> List[str]:
    """The names, in the files of the report, of the browser runs of a part."""
    names = [name("ours-" + c.id) for c in part.cells] + [name("retail-" + r.id) for r in part.references]
    if part.diagnostics:
        names += [name("retail-" + r.id) for r in m.DIAGNOSTICS] + [name(side + d.id) for d in m.PROXY_DIAGNOSES for side in ("ours-", "retail-")]
    return names


LONGEST = max(SECONDS.values())
LONGEST_OF = {system: max(seconds.values()) for system, seconds in SECONDS_OF.items()}


def measured_seconds(part: m.PartPlan, system: str = "linux") -> float:
    """What the file of ``system`` says the runs of the part took; a run it does not list (a cell or a reference added after the run the file comes from) takes the seconds of the longest measured run, as ``PartPlan.seconds`` counts it
    (the third bullet of this module): counted as 0 it would hide from the quota the runs the division did weigh, and a part that holds none of them would look heavier than it is."""
    return sum(SECONDS_OF[system].get(n, LONGEST_OF[system]) for n in run_names(part))


def quota(everything, system: str = "linux", total: int = PARTS) -> float:
    """The most a part may take: the mean of the parts (everything once, over the number of parts) plus the longest single run."""
    (single,) = m.plan_parts(everything, 1, system)
    return measured_seconds(single, system) / total + max(SECONDS_OF[system].get(n, LONGEST_OF[system]) for n in run_names(single))


def test_no_part_of_the_linux_division_takes_more_than_the_mean_plus_the_longest_run():
    everything = m.cells_catalogue()
    parts = m.plan_parts(everything, PARTS, "linux")
    longest = max(parts, key=measured_seconds)
    assert measured_seconds(longest) <= quota(everything), "part %d of %d takes %.0f s by the seconds of the file, more than %.0f s (the mean of the parts plus the longest run)" % (
        longest.index, PARTS, measured_seconds(longest), quota(everything))


def test_the_division_by_visits_is_over_that_quota_so_the_quota_can_be_red():
    everything = m.cells_catalogue()
    parts = m.plan_parts(everything, PARTS, "linux", weigh=m.weigh_visits)
    assert max(measured_seconds(p) for p in parts) > quota(everything), "the quota does not tell the division by visits from the division by seconds"


def test_no_part_of_the_windows_division_takes_more_than_the_mean_plus_the_longest_run():
    """The seconds are those of the Windows legs of the runs named in ``tests/gates/dualstack_run_seconds_windows.json`` (the longest of each name): there the longest runs are two of ours, 96 s and 98 s, and a division
    that counts visits puts more browser in one part than the quota allows, where the division by seconds keeps every part within it. In the earlier run 50532641522, made before the WebRTC probe of the control was corrected,
    seven retail references behind a SOCKS5 proxy took 94 to 98 s each, and the division by visits put four of them in one part, 950 s of browser, over the 15 minutes of the job."""
    everything = m.cells_catalogue()
    parts = m.plan_parts(everything, PARTS_WINDOWS, "windows")
    longest = max(parts, key=lambda p: measured_seconds(p, "windows"))
    limit = quota(everything, "windows", PARTS_WINDOWS)
    assert measured_seconds(longest, "windows") <= limit, "part %d of %d takes %.0f s by the seconds of the Windows file, more than %.0f s (the mean of the parts plus the longest run)" % (
        longest.index, PARTS_WINDOWS, measured_seconds(longest, "windows"), limit)


def test_the_division_by_visits_is_over_that_quota_on_windows_so_the_quota_can_be_red():
    everything = m.cells_catalogue()
    parts = m.plan_parts(everything, PARTS_WINDOWS, "windows", weigh=m.weigh_visits)
    assert max(measured_seconds(p, "windows") for p in parts) > quota(everything, "windows", PARTS_WINDOWS), "the quota does not tell the division by visits from the division by seconds on Windows"


#: What the Windows job spends besides the browser runs of its part, in seconds: the steps before the matrix (65 s in the job of part 5 of run 50583121783: 04:55:10 to 04:56:15), the lab that the matrix builds (22 s before its first
#: test reads its first line) and the steps after (20 to 30 s).
JOB_AROUND_THE_RUNS_S = 120


#: The most the work of a part may take in a Windows job, in seconds: 15 minutes. The limit of the job is longer (``SLOW_DOWNLOADS_S``), and a longer limit lets no heavier part in.
WINDOWS_PART_LIMIT_SECONDS = 15 * 60
#: How much longer than usual the downloads of a job took on the slowest runner seen, in seconds: run 51101379306, job 157797670865, the packages of the run 461 s instead of 7 and the engine 257 s instead of 6 (the medians of the
#: same steps in the other jobs of that run). GitHub cancelled the job at 15 minutes with its second test in progress: no reading of the product, and a red.
SLOW_DOWNLOADS_S = (461 - 7) + (257 - 6)


def job_text(name: str) -> str:
    """The text of the job ``name`` of .github/workflows/e2e.yml, from its header to the end of the file (the first ``timeout-minutes`` and the first matrix after the header are the job's own)."""
    text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8")
    return text[text.index("\n  %s:" % name):]


def job_limit_seconds(name: str) -> int:
    """The ``timeout-minutes`` of the job ``name`` in .github/workflows/e2e.yml, in seconds: the time its work has to be done in."""
    return 60 * int(re.search(r"\n    timeout-minutes: (\d+)", job_text(name)).group(1))


def test_the_windows_job_runs_as_many_parts_as_its_rows_and_each_part_of_that_division_fits_the_limit_of_the_job():
    """The parts the job runs are the rows ``wrapper.e2e.dualstack.windows.*`` of ci/required-suites.json (``PARTS_WINDOWS``) and the matrix of the job names each of them once; the seconds of the longest part of the division
    in that many parts (a run with no measure at the seconds of the longest measured run, as the division counts it) and what the job does around them are within ``WINDOWS_PART_LIMIT_SECONDS``."""
    text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8")
    job = text[text.index("\n  e2e-dualstack-windows:"):]
    assert json.loads("[" + re.search(r"\n        part: \[([0-9, ]+)\]", job).group(1) + "]") == list(range(1, PARTS_WINDOWS + 1)), "the matrix of the job is the parts of the rows"
    everything = m.cells_catalogue()
    parts = m.plan_parts(everything, PARTS_WINDOWS, "windows")
    assert all(part.cells for part in parts)
    longest = max(part.seconds for part in parts)
    assert longest + JOB_AROUND_THE_RUNS_S <= WINDOWS_PART_LIMIT_SECONDS, "the longest part takes %.0f s of browser by the seconds of the file, and a part has %d s in all" % (longest, WINDOWS_PART_LIMIT_SECONDS)


def test_the_division_the_windows_job_ran_before_is_over_the_limit_of_the_job_so_the_limit_can_be_red(monkeypatch):
    """On a table of seconds written here (every run of the Windows division takes 30 s, whatever it is), four parts of Windows take 990 to 1020 s of browser each: more than a part has with what the job does around it, and six parts
    take about 690 s at most: within it. The table is the input of the test and not the file of the seconds, so the limit can be red whatever that file says."""
    everything = m.cells_catalogue()
    invented = {run: 30.0 for run, _visits in m.plan_parts(everything, 1, "windows")[0].named_runs}
    monkeypatch.setattr(m, "run_seconds", lambda platform="linux": invented)
    monkeypatch.setattr(m, "longest_measured_run", lambda platform="linux": 30.0)
    four = max(part.seconds for part in m.plan_parts(everything, 4, "windows"))
    assert four + JOB_AROUND_THE_RUNS_S > WINDOWS_PART_LIMIT_SECONDS, "the limit of a part does not tell four parts from the parts of the job"
    six = max(part.seconds for part in m.plan_parts(everything, 6, "windows"))
    assert six < four and six + JOB_AROUND_THE_RUNS_S <= WINDOWS_PART_LIMIT_SECONDS


#: The most a pair of parts may take in a Linux job, in seconds: 12 minutes. The longest part of a pair, what the job does around the runs (``JOB_AROUND_THE_RUNS_S``) and nothing else have to fit in it; the limit of the job is
#: longer (``SLOW_DOWNLOADS_S``).
PAIR_LIMIT_SECONDS = 12 * 60
LINUX_JOB = "e2e-dualstack-linux"
#: The files the seven steps made once for the system run (one step each), in the entries of the matrix that are no pair of parts (``extras-a``, ``extras-b``, ``extras-c``).
EXTRAS_FILES = ("tests/test_a_page_loads_behind_a_proxy_that_takes_the_name_when_the_lookup_of_the_name_gets_no_answer_e2e.py",
                "tests/test_a_new_context_behind_a_proxy_finds_its_doh_connection_open_e2e.py",
                "tests/test_closing_a_context_ends_the_doh_lookups_it_holds_e2e.py",
                "tests/test_the_proxy_sees_one_request_without_credentials_for_the_captive_portal_e2e.py",
                "tests/test_a_refused_h3_address_leaves_nothing_of_the_attempt_behind_the_proxy_e2e.py",
                "tests/test_a_refused_preconnect_leaves_no_attempt_alive_behind_the_proxy_e2e.py",
                "tests/test_a_refused_preconnect_to_a_local_address_keeps_its_attempt_e2e.py")
MATRIX_FILE = "tests/test_dualstack_matrix_e2e.py"


def linux_prefixes() -> List[str]:
    """The labs a Linux job runs at once: ``DUALSTACK_PREFIXES`` in the env of the job, one part for each."""
    return re.search(r'\n      DUALSTACK_PREFIXES: "([^"]*)"', job_text(LINUX_JOB)).group(1).split()


def linux_matrix_entries() -> List[str]:
    """The values of ``matrix.pair`` of the Linux job as GitHub makes them: the list ``pair: [..]`` and then each ``include`` entry ``- pair: <value>``."""
    body = job_text(LINUX_JOB)
    body = body[:body.index("\n    steps:")]
    listed = [x.strip() for x in re.search(r"\n        pair: \[([0-9, ]+)\]", body).group(1).split(",")]
    return listed + re.findall(r"\n          - pair: ([\w-]+)", body)


def pairs_of_parts() -> List[str]:
    """The entries of the matrix that run the parts: the numbered pairs."""
    return [entry for entry in linux_matrix_entries() if entry.isdigit()]


def extras_entries() -> List[str]:
    """The entries of the matrix that are no pair of parts: the ones that run the steps made once for the system."""
    return [entry for entry in linux_matrix_entries() if not entry.isdigit()]


def linux_steps() -> List[Dict[str, str]]:
    """The steps of the Linux job: ``name``, ``if`` (empty when none), ``timeout`` (minutes, 0 when none) and the ``text`` of the step."""
    body = job_text(LINUX_JOB)
    body = body[body.index("\n    steps:"):]
    following = re.search(r"\n  [A-Za-z0-9_-]+:[ ]*\n", body)       # the next job of the file
    body = body[:following.start()] if following else body
    found = []
    for chunk in re.split(r"\n      - (?=name:|uses:|run:)", body)[1:]:
        name = re.match(r"name: (.*)", chunk)
        condition = re.search(r"\n        if: (.*)", chunk)
        timeout = re.search(r"\n        timeout-minutes: (\d+)", chunk)
        found.append({"name": name.group(1) if name else "", "if": condition.group(1) if condition else "", "timeout": int(timeout.group(1)) if timeout else 0, "text": chunk})
    return found


def runs_under(condition: str, pair: str) -> bool:
    """Whether a step with this ``if`` runs in the job of the entry ``pair`` when the steps before it are green or red (``success() || failure()`` and ``always()`` are true, an input that is off is false)."""
    if not condition:
        return True
    expression = re.sub(r"matrix\.pair (==|!=) (\w+|'[\w-]+')", lambda found: "%r %s %r" % (pair, found.group(1), found.group(2).strip("'")), condition)
    expression = re.sub(r"\binputs\.[a-z_]+( == '[a-z-]+'| != '[a-z-]+')?", "False", expression)
    expression = re.sub(r"(success|failure|always)\(\)", "True", expression).replace("&&", " and ").replace("||", " or ")
    assert re.fullmatch(r"[A-Za-z_0-9 ()'!=-]+", expression), expression
    return bool(eval(expression, {"__builtins__": {}}, {}))      # noqa: S307  (the expression above, checked to be made of comparisons and True/False)


def test_the_linux_job_runs_as_many_pairs_as_its_rows_and_each_pair_fits_the_limit_of_a_pair():
    """The pairs of the matrix of the job are the rows ``wrapper.e2e.dualstack.linux.*`` of ci/required-suites.json, one pair of parts each (``PARTS`` is the rows times the labs of a job), and the longest of the two parts of every
    pair, by the seconds of the file, and what the job does around the runs are within ``PAIR_LIMIT_SECONDS``: the two parts run at the same time, so the pair takes the longer."""
    rows = parts_of_the_rows("linux")
    assert pairs_of_parts() == [str(i) for i in range(1, rows + 1)], "the pairs of the matrix of the job are the rows of the registry"
    per_job = len(linux_prefixes())
    assert PARTS == rows * per_job, "PARTS is the parts of the rows"
    parts = m.plan_parts(m.cells_catalogue(), rows * per_job, "linux")
    assert all(part.cells for part in parts)
    for pair in range(1, rows + 1):
        mine = [part for part in parts if (pair - 1) * per_job < part.index <= pair * per_job]
        assert len(mine) == per_job
        taken = max(part.seconds for part in mine)
        assert taken + JOB_AROUND_THE_RUNS_S <= PAIR_LIMIT_SECONDS, "pair %d takes %.0f s of browser by the seconds of the file and %d s around it, over %d s" % (pair, taken, JOB_AROUND_THE_RUNS_S, PAIR_LIMIT_SECONDS)


def test_the_division_in_six_pairs_is_over_the_limit_of_a_pair_so_the_limit_can_be_red():
    """With the seconds of the file (the gate run 50691081411: a retail run behind a proxy waits about 36 s for the first startup), twelve parts (six pairs) take about 602 s of browser in the longest pair: with what the job does around them, more than 12 minutes; fourteen parts take about 524 s. Eight parts, the division of the file of the three earlier runs, took 766 s to 1052 s in the gate."""
    everything = m.cells_catalogue()
    per_job = len(linux_prefixes())

    def longest_pair(pairs: int) -> float:
        parts = m.plan_parts(everything, pairs * per_job, "linux")
        return max(max(part.seconds for part in parts if (pair - 1) * per_job < part.index <= pair * per_job) for pair in range(1, pairs + 1))

    assert longest_pair(6) + JOB_AROUND_THE_RUNS_S > PAIR_LIMIT_SECONDS, "the limit of a pair does not tell six pairs from the pairs of the job"
    assert longest_pair(7) < longest_pair(6) and longest_pair(7) + JOB_AROUND_THE_RUNS_S <= PAIR_LIMIT_SECONDS


def test_no_pair_that_runs_the_matrix_runs_the_four_steps_made_once_for_the_system_and_each_runs_in_one_extras_entry():
    """The three files that the job runs once for the system were steps of the pair 1, whose job took its matrix and 450 s of them (70 + 322 s in run 50592152099, 15 + 136 + 66 s in run 50596823482, 423 s of the second
    alone in run 50598983373): more than a pair may take. Each is now a step of one entry of the matrix that is no pair, and no entry that runs the parts runs any of them, and no entry that is no pair runs the parts. The fourth, the requests without credentials for the captive portal (4 tests), is the entry ``extras-c``: it needs the engine the core of the lab seals, so it is no step of the network cells jobs, where the engine is the published one."""
    pairs, extras = pairs_of_parts(), extras_entries()
    steps = linux_steps()
    matrix = [s for s in steps if MATRIX_FILE in s["text"] and "DUALSTACK_PART=" in s["text"]]
    assert len(matrix) == 1, "one step runs the parts of a pair"
    for file in EXTRAS_FILES:
        mine = [s for s in steps if "-m pytest %s " % file in s["text"]]
        assert len(mine) == 1, "one step runs %s" % file
        for pair in pairs:
            assert not runs_under(mine[0]["if"], pair), "the step of %s runs in the job of the pair %s, which runs the parts" % (file, pair)
        where = [entry for entry in extras if runs_under(mine[0]["if"], entry)]
        assert len(where) == 1, "the step of %s runs in %d entries of the matrix that are no pair (%r), not in one" % (file, len(where), where)
    for entry in extras:
        assert not runs_under(matrix[0]["if"], entry), "the step of the parts runs in the entry %r" % entry
    for pair in pairs:
        assert runs_under(matrix[0]["if"], pair), "the step of the parts does not run in the pair %s" % pair


def test_each_extras_entry_of_the_linux_job_stays_in_the_limit_of_a_pair_with_the_limits_of_its_steps():
    """What the job does besides its steps (``JOB_AROUND_THE_RUNS_S``) and the ``timeout-minutes`` of the steps that run in an entry that is no pair (read from the workflow) are within the ``timeout-minutes`` of the job, so a step that
    hangs ends by its own limit and says which one. The limit of a step is a hang detector (at least 10 minutes), not the time of its work: ``PAIR_LIMIT_SECONDS`` bounds the measured work of a pair."""
    extras = extras_entries()
    assert extras, "the matrix of the job has entries that are no pair, for the three steps made once for the system"
    assert PAIR_LIMIT_SECONDS < job_limit_seconds(LINUX_JOB)
    total = 0
    for entry in extras:
        limits = [(s["name"], s["timeout"]) for s in linux_steps() if s["timeout"] and runs_under(s["if"], entry)]
        assert limits, "the entry %r runs no step with a limit of its own" % entry
        total += len(limits)
        assert 60 * sum(minutes for _name, minutes in limits) + JOB_AROUND_THE_RUNS_S <= job_limit_seconds(LINUX_JOB), "the limits of the steps of the entry %r (%r) and %d s around them are over the %d s of the job" % (
            entry, limits, JOB_AROUND_THE_RUNS_S, job_limit_seconds(LINUX_JOB))
    assert total == len(EXTRAS_FILES), "each of the seven steps is in one entry"


def test_a_dualstack_job_has_the_time_of_its_work_and_of_the_slowest_downloads_seen():
    """The limit of a job cuts a job that hangs; it is not the time its work takes. A job downloads the packages, the engine and the retail Firefox before its first test, and on a runner whose network is slow that alone took 718 s
    (``SLOW_DOWNLOADS_S``): with a limit made for the work the job is cancelled in the middle of a test and says nothing of the product. The work keeps the limit it had (``PAIR_LIMIT_SECONDS``, ``WINDOWS_PART_LIMIT_SECONDS``)."""
    for name, work in ((LINUX_JOB, PAIR_LIMIT_SECONDS), ("e2e-dualstack-windows", WINDOWS_PART_LIMIT_SECONDS)):
        assert job_limit_seconds(name) >= work + SLOW_DOWNLOADS_S, "%s has %d s: %d for its work leave %d for downloads that took %d s more than usual on a slow runner" % (
            name, job_limit_seconds(name), work, job_limit_seconds(name) - work, SLOW_DOWNLOADS_S)


def windows_extra_steps() -> Dict[int, List[int]]:
    """The ``timeout-minutes`` of the steps of the Windows job that run for one part only (``matrix.part == N``), by part."""
    body = job_text("e2e-dualstack-windows")
    body = body[body.index("\n    steps:"):body.index("\n  e2e-dualstack-run-seconds-windows:")]
    found: Dict[int, List[int]] = {}
    for chunk in re.split(r"\n      - (?=name:|uses:|run:)", body)[1:]:
        part = re.search(r"\n        if: .*matrix\.part == (\d+)", chunk)
        if part:
            found.setdefault(int(part.group(1)), []).append(int(re.search(r"\n        timeout-minutes: (\d+)", chunk).group(1)))
    return found


def test_each_part_of_the_windows_job_stays_in_the_limit_of_the_job_with_the_limits_of_its_extra_steps():
    """A part of the Windows job runs its matrix and then, for some parts, steps of their own: the seconds of the part by the file, what the job does around them and the ``timeout-minutes`` of those steps are within the
    ``timeout-minutes`` of the job, so a step that hangs ends by its own limit and says which one, not by the limit of the job."""
    extra = windows_extra_steps()
    assert extra, "the Windows job has steps that run for one part"
    parts = m.plan_parts(m.cells_catalogue(), PARTS_WINDOWS, "windows")
    assert set(extra) <= {part.index for part in parts}
    for part in parts:
        taken = part.seconds + JOB_AROUND_THE_RUNS_S + 60 * sum(extra.get(part.index, []))
        assert taken <= job_limit_seconds("e2e-dualstack-windows"), "part %d takes %.0f s with the limits of its steps %r, over the %d s of the job" % (
            part.index, taken, extra.get(part.index, []), job_limit_seconds("e2e-dualstack-windows"))


def check_name(entry: str) -> str:
    """The name of the check of the job of one entry of the matrix: the ``name:`` of the job with ``matrix.pair`` filled in."""
    template = re.search(r"\n    name: (.*)", job_text(LINUX_JOB)).group(1)
    return template.replace("${{ matrix.pair }}", entry)


def test_the_gate_of_the_release_reads_the_check_of_every_entry_of_the_linux_job_and_is_red_when_any_entry_is_not_green():
    """``scripts/e2e_is_green.py`` judges every check of the commit whose name starts with ``e2e``: the job of each entry, a pair of parts or one of the steps made once for the system, is a check of that name, and the
    gate is red when any of them ends in anything but success, as it is for the pair 1 that ran those steps before."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import e2e_is_green as gate

    entries = linux_matrix_entries()
    assert extras_entries() and len(set(check_name(e) for e in entries)) == len(entries), "each entry is a check of its own"
    assert all(check_name(e).startswith("e2e") for e in entries)
    green = [{"name": check_name(e), "status": "completed", "conclusion": "success"} for e in entries]
    assert gate.verdict(green, "e2e")[0] == 0
    for entry in entries:
        for conclusion in ("failure", "cancelled", "timed_out"):
            runs = [dict(run, conclusion=conclusion) if run["name"] == check_name(entry) else run for run in green]
            code, message = gate.verdict(runs, "e2e")
            assert code == gate.REFUSED_RED and check_name(entry) in message, (entry, conclusion, code, message)


def test_no_step_of_the_entries_that_are_no_pair_reads_the_number_of_a_pair_and_the_job_of_the_seconds_runs_after_all_of_them():
    """What counts by the number of the pair (the parts it runs, the row ``wrapper.e2e.dualstack.linux.<pair>`` its junits are held to, the GeoIP records of its parts) runs only in the pairs of parts; the steps of the entries
    that are no pair never read ``$PAIR``, the parts or that row. The job that reads the seconds of the runs needs the whole job, so every entry, and runs whether its legs were green or red."""
    steps = linux_steps()
    reads_the_pair = [s for s in steps if "$PAIR" in s["text"] or "PAIR: ${{ matrix.pair }}" in s["text"] or "DUALSTACK_PART=" in s["text"] or '"wrapper.e2e.dualstack.linux." + pair' in s["text"]]
    assert len(reads_the_pair) == 2, "the steps that count by the number of the pair are found: the parts of the pair and the check of the GeoIP records of its parts"
    for entry in extras_entries():
        for step in reads_the_pair:
            assert not runs_under(step["if"], entry), "the step %r reads the number of the pair and runs in the entry %r" % (step["name"], entry)
        for step in steps:
            outside_the_condition = step["text"].replace(step["if"], "") if step["if"] else step["text"]
            if runs_under(step["if"], entry) and "matrix.pair" in outside_the_condition:
                assert outside_the_condition.count("matrix.pair") == outside_the_condition.count("${{ matrix.pair }}") and "name: dualstack-linux-${{ matrix.pair }}-" in outside_the_condition, (
                    "the step %r, which runs in the entry %r, uses the pair other than as the name of its artifact" % (step["name"], entry))
    job = re.search(r"\n  e2e-dualstack-run-seconds:\n(.*?)\n    runs-on", job_text("e2e-dualstack-run-seconds"), re.S).group(1)
    assert "needs: [core-on-index, e2e-dualstack-linux]" in job and "needs.e2e-dualstack-linux.result != 'skipped'" in job and "always()" in job


def test_the_seven_steps_made_once_for_the_system_count_their_tests_exactly_and_are_red_for_a_failure_an_error_or_a_skip():
    """The numbers are those of the steps as they were in the job of pair 1 (the page behind a proxy that takes the name 2 tests, 4 since 1c2726ed added the two variants whose DoH CONNECT is accepted and mute; a new context behind a proxy 16, closing a context 1) and the one of the captive portal that is new (4: ours and retail, behind an HTTP and an HTTPS proxy): the same files and the same exact
    counts, with no failure, error or skip allowed, so no test of them leaves the verdict and none enters it."""
    expected = {EXTRAS_FILES[0]: 4, EXTRAS_FILES[1]: 16, EXTRAS_FILES[2]: 1, EXTRAS_FILES[3]: 4, EXTRAS_FILES[4]: 3, EXTRAS_FILES[5]: 1, EXTRAS_FILES[6]: 1}
    for file, count in expected.items():
        (step,) = [s for s in linux_steps() if "-m pytest %s " % file in s["text"]]
        assert 'counts == {"tests": %d, "failures": 0, "errors": 0, "skipped": 0}' % count in step["text"], file
        assert "-m e2e" in step["text"] and "--junitxml" in step["text"] and "-p no:rerunfailures" in step["text"], file


def test_the_artifact_of_an_entry_that_is_no_pair_holds_no_run_and_the_seconds_of_the_other_entries_are_read_as_before(tmp_path):
    """The artifacts of the job are ``dualstack-linux-<entry>-<run>-<attempt>``; the zip of an entry that is no pair has the junits of its steps and an empty folder of the report, and ``dualstack_run_seconds`` reads no run
    and no part in it, so the seconds and the parts counted from the zips of the pairs are those they were."""
    import zipfile

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import dualstack_run_seconds as reader

    entry = extras_entries()[0]
    assert "name: dualstack-linux-${{ matrix.pair }}-${{ github.run_id }}-${{ github.run_attempt }}" in job_text(LINUX_JOB)
    assert "dualstack-linux-%s-9-1" % entry == "dualstack-linux-%s-9-1" % entry and ("dualstack-linux-%s-9-1" % entry).startswith(reader.artifact_prefix("linux"))
    extras = tmp_path / ("dualstack-linux-%s-9-1.zip" % entry)
    with zipfile.ZipFile(extras, "w") as archive:
        for name in ("lookup-e2e.xml", "doh-warm-e2e.xml", "doh-close-e2e.xml", "captive-portal-e2e.xml", "doh-warm-report/doh-warm.json"):
            archive.writestr(zipfile.ZipInfo(name, date_time=(2026, 12, 16, 9, 0, 0)), b"x")
    pair = tmp_path / "dualstack-linux-1-9-1.zip"
    with zipfile.ZipFile(pair, "w") as archive:
        for name, second in (("dualstack-report/part-1/runs/ours-a.stderr.txt", 10), ("dualstack-report/part-1/runs/ours-a.out.json", 52)):
            archive.writestr(zipfile.ZipInfo(name, date_time=(2026, 12, 16, 9, 26, second)), b"x")
    assert reader.read_zips([extras]) == ({}, 0)
    assert reader.read_zips([pair]) == reader.read_zips([pair, extras]) == ({"ours-a": 42.0}, 1)


@pytest.mark.parametrize("total", range(1, 13))
def test_the_division_by_seconds_keeps_the_cells_and_the_diagnoses_of_the_division_by_visits(total):
    everything = m.cells_catalogue()
    by_seconds = m.plan_parts(everything, total, "linux")
    by_visits = m.plan_parts(everything, total, "linux", weigh=m.weigh_visits)
    found = [c.id for p in by_seconds for c in p.cells]
    assert len(found) == len(set(found)) and sorted(found) == sorted(c.id for p in by_visits for c in p.cells) == sorted(c.id for c in everything)
    assert [p.diagnostics for p in by_seconds].count(True) == 1 and [p.diagnostics for p in by_visits].count(True) == 1
    for p in by_seconds:
        assert list(p.references) == list(dict.fromkeys(r for c in p.cells for r in m.needed_references(c, m.perimeter(c, "linux")))), "a part runs the references of its own cells and no other"


@pytest.mark.parametrize("total", range(1, 13))
def test_both_systems_are_divided_by_the_seconds_measured_on_that_system(total):
    """Windows was divided by visits: in run 50532641522 seven of its retail references behind a SOCKS5 proxy took 94 to 98 s each (the six that run on Linux too took 6 to 8 s on Linux) and the division by visits put four of them in the part 4, 950 s of browser; in run 50541882455, one of the runs of the file now, the part 4 of the division by visits has 494 s of browser and no part of the division by seconds more than 334 s."""
    everything = m.cells_catalogue()
    assert m.plan_parts(everything, total, "windows") == m.plan_parts(everything, total, "windows", weigh=m.weigh_seconds)
    assert m.plan_parts(everything, total, "linux") == m.plan_parts(everything, total, "linux", weigh=m.weigh_seconds)


def test_the_division_the_windows_job_runs_is_not_the_division_by_visits():
    everything = m.cells_catalogue()
    assert m.plan_parts(everything, PARTS_WINDOWS, "windows") != m.plan_parts(everything, PARTS_WINDOWS, "windows", weigh=m.weigh_visits)


def synthetic(cell_id: str) -> m.Cell:
    return m.Cell(cell_id, "synthetic", "cli46", workload="dual-only", ref_family=m.Reference("cli46", "dual-only"))


def test_a_measured_run_takes_its_measure_and_one_that_is_not_takes_the_longest_measured_run():
    everything = m.cells_catalogue()
    cell = next(c for c in everything if name("ours-" + c.id) in SECONDS)
    assert m.PartPlan(1, (cell,), ()).seconds == SECONDS[name("ours-" + cell.id)]
    longest = max(SECONDS.values())
    assert m.longest_measured_run() == longest > 0
    unknown = synthetic("a-cell-nobody-measured")
    part = m.PartPlan(1, (unknown,), ())
    assert part.seconds == longest, "a cell with no measure costs the most any measured run took: never zero, never its count of visits"
    assert part.seconds != part.cost and part.seconds > 0
    assert m.PartPlan(1, (unknown, cell), ()).seconds == longest + SECONDS[name("ours-" + cell.id)]


def test_a_run_measured_differently_on_the_two_systems_takes_the_seconds_of_the_system_it_is_weighed_for():
    both = [n for n in SECONDS if n in SECONDS_WINDOWS and SECONDS[n] != SECONDS_WINDOWS[n]]
    cell = next(c for c in m.cells_catalogue() if name("ours-" + c.id) in both)
    key = name("ours-" + cell.id)
    assert m.PartPlan(1, (cell,), (), platform="windows").seconds == SECONDS_WINDOWS[key]
    assert m.PartPlan(1, (cell,), (), platform="linux").seconds == SECONDS[key]
    assert m.PartPlan(1, (cell,), ()).seconds == SECONDS[key], "a part with no system is a Linux part"
    reference = next(r for r in m.references_of(m.cells_catalogue()) if name("retail-" + r.id) in both)
    assert m.PartPlan(1, (), (reference,), platform="windows").seconds == SECONDS_WINDOWS[name("retail-" + reference.id)]
    assert m.PartPlan(1, (), (reference,), platform="linux").seconds == SECONDS[name("retail-" + reference.id)]


def test_a_run_with_no_measure_takes_the_longest_run_measured_on_its_own_system():
    unknown = synthetic("a-cell-nobody-measured")
    assert m.longest_measured_run("windows") == LONGEST_OF["windows"] and m.longest_measured_run("linux") == LONGEST_OF["linux"] == m.longest_measured_run()
    assert m.PartPlan(1, (unknown,), (), platform="windows").seconds == LONGEST_OF["windows"]
    assert m.PartPlan(1, (unknown,), (), platform="linux").seconds == LONGEST_OF["linux"]
    assert m.run_seconds("windows") == {n: float(v) for n, v in SECONDS_WINDOWS.items()} and m.run_seconds() == {n: float(v) for n, v in SECONDS.items()}


def test_the_file_of_seconds_of_windows_says_where_the_seconds_come_from():
    data = json.loads((Path(__file__).resolve().parent / "gates" / "dualstack_run_seconds_windows.json").read_text(encoding="utf-8"))
    assert {"source", "run", "runs", "after", "platform", "step_seconds", "seconds"} <= set(data) and data["platform"] == "windows" and data["step_seconds"] == 2
    assert data["after"] == "3afc2ca8c0f4696d2d14a42f83233112884ef948", "the file names, in 40 digits, the commit that corrected the WebRTC probe of the control: every run it comes from contains it (the script that makes the file refuses a run that does not)"
    runs = data["runs"]
    assert {r["run"] for r in runs} == {"50541882455", "50559852258", "50582914656"} and len(runs) == 3, "the longest seconds of each name are taken from these three runs, each once, and from no other"
    assert data["run"] == ", ".join(r["run"] for r in runs) and all(r["run"].isdigit() and r["run"] in data["source"] for r in runs), "every run of the file is in its provenance and in its source"
    assert all(len(r["head"]) == 40 and set(r["head"]) <= set("0123456789abcdef") for r in runs), "every run says the commit it was made on"
    assert all(isinstance(v, (int, float)) and v >= 0 and v % data["step_seconds"] == 0 for v in data["seconds"].values()), "a time read from a zip is a multiple of the step of the zip"


def test_the_file_of_seconds_says_where_the_seconds_come_from():
    data = json.loads((Path(__file__).resolve().parent / "gates" / "dualstack_run_seconds.json").read_text(encoding="utf-8"))
    assert {"source", "run", "runs", "after", "platform", "step_seconds", "seconds"} <= set(data) and data["platform"] == "linux" and data["step_seconds"] == 2
    assert data["after"] == "c8900c32a14cad725a7f8fd3b386aa30ecab8cf7", "the file names, in 40 digits, the commit every run it comes from contains (it contains the one that corrected the WebRTC probe of the control, 3afc2ca8). From that commit until neither side asked for a first update, retail started with -first-startup whenever ours started on a new profile, and a retail run behind a proxy waited about 36 s where it takes 4 to 10 s without: the seconds of the retail runs here are of then, larger than a run takes now, until the next run of the gate measures them again"
    runs = data["runs"]
    assert {r["run"] for r in runs} == {"50691081411"} and len(runs) == 1, "the seconds are those of the gate run 50691081411 of the final 13 (the Linux legs of the dual-stack matrix, wrapper b3dfd717), and of no other"
    assert data["run"] == ", ".join(r["run"] for r in runs) and all(r["run"].isdigit() and r["run"] in data["source"] for r in runs), "every run of the file is in its provenance and in its source"
    assert all(len(r["head"]) == 40 and set(r["head"]) <= set("0123456789abcdef") for r in runs), "every run says the commit it was made on"
    assert all(len(r["wrapper_ref"]) == 40 and set(r["wrapper_ref"]) <= set("0123456789abcdef") for r in runs), "a run of the gate says the commit of the wrapper whose tests it ran, which holds the commit above"
    assert all(isinstance(v, (int, float)) and v >= 0 and v % data["step_seconds"] == 0 for v in data["seconds"].values()), "a time read from a zip is a multiple of the step of the zip"


@pytest.mark.parametrize("platform", ["linux", "windows"])
@pytest.mark.parametrize("total", range(1, 13))
def test_the_parts_together_are_the_whole_list_of_the_cells_that_run_there_each_cell_once(platform, total):
    everything = m.cells_catalogue()
    found = [c.id for p in m.plan_parts(everything, total, platform) for c in p.cells]
    assert len(found) == len(set(found)), "a cell is in two parts"
    assert sorted(found) == sorted(c.id for c in everything if m.perimeter(c, platform).runs), "a cell is lost, or one that does not run there is in a part"


def test_the_limits_of_time_are_the_ones_there_were():
    """The weight of a part changes the division only: the deadline of a run of a browser is still the one it was."""
    import ast

    source = (Path(__file__).resolve().parent / "test_dualstack_matrix_e2e.py").read_text(encoding="utf-8")
    deadlines = [node.value.value for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "CASE_DEADLINE_S" for t in node.targets)]
    assert deadlines == [600.0]
