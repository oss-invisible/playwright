"""web-tests.yml runs the suite and the pages of wpt_bank/frequency.tsv in two calls of web-tests-part.yml, and the list of the second
round comes from the suite alone. The judge reads only what ran: a part that the matrix does not name runs no page and says nothing,
and a call the verdict does not check passes with its pages unrun."""
import fnmatch
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
PART = (WORKFLOWS / "web-tests-part.yml").read_text(encoding="utf-8")
WEB = (WORKFLOWS / "web-tests.yml").read_text(encoding="utf-8")
RUNNERS = {"linux": "ubuntu-24.04", "windows": "windows-latest"}
STUDY_PARTS = 20  # the parts per system of a study of pages (--shards of its run)


def judge():
    spec = importlib.util.spec_from_file_location("wpt_bank_judge_of_the_parts", ROOT / "wpt_bank" / "judge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def literals(part, field):
    """The JSON literals of the expression of the matrix field <field>, in the order of the expression."""
    expression = re.search(r"(?m)^        %s: \$\{\{ fromJSON\((.*)\) \}\}$" % field, part).group(1)
    return [json.loads(found) for found in re.findall(r"'(\[.*?\])'", expression)]


# The parts of the suite come from the job `plan` (judge.py --parts): the matrix, its exclusions and the share run.py is given read
# the outputs of that one job, and judge.matrix names every part of each system (test_wpt_bank_judge.py holds its counts).
FROM_PLAN = {
    "the shards of the matrix": r"(?m)^        shard: \$\{\{ fromJSON\(.*\|\| needs\.plan\.outputs\.shards\) \}\}$",
    "the exclusions of the matrix": r"(?m)^        exclude: \$\{\{ fromJSON\(.*\|\| needs\.plan\.outputs\.exclude\) \}\}$",
    "the share of run.py": (r"(?m)^          SHARDS: \$\{\{ .*\|\| fromJSON\(needs\.plan\.outputs\.counts\)"
                            r"\[startsWith\(matrix\.os, 'windows'\) && 'windows' \|\| 'linux'\] \}\}$"),
}


def suite_parts(counts):
    """system -> the parts of the suite that the matrix of web-tests-part.yml names for it, for <counts> jobs per system."""
    shards, excluded = judge().matrix(counts, int)
    return {system: [n for n in shards if {"os": runner, "shard": n} not in excluded] for system, runner in RUNNERS.items()}


def left_out(part):
    """What the matrix of web-tests-part.yml and the shares wpt_bank/run.py is given disagree on."""
    found = []
    frequency, study = literals(part, "shard")
    jobs = int(re.search(r"(?m)^          JOBS: \$\{\{ .*\|\| (\d+) \}\}$", part).group(1))
    wanted = judge().FREQUENCY_JOBS
    if frequency != ["f%d" % n for n in range(wanted)] or jobs != wanted:
        found.append("frequency: the matrix names %d parts and the run shares the passes among %d, judge.FREQUENCY_JOBS is %d" % (len(frequency), jobs, wanted))
    found += ["suite: %s do not come from the job plan" % what for what, pattern in FROM_PLAN.items() if not re.search(pattern, part)]
    if study != list(range(STUDY_PARTS)):
        found.append("study: the matrix names %d parts" % len(study))
    return found


def jobs_of(web):
    """id -> the text of each job of web-tests.yml."""
    blocks = re.split(r"(?m)^  (?=[a-z][a-z-]*:$)", web.split("\njobs:\n", 1)[1])
    return {block.split(":", 1)[0]: block for block in blocks if re.match(r"[a-z]", block)}


def unwaited(web):
    """The jobs that the verdict does not need, or whose result it does not require to be a success."""
    jobs = jobs_of(web)
    verdict = jobs.pop("verdict")
    needs = [name.strip() for name in re.search(r"(?m)^    needs: \[(.*)\]$", verdict).group(1).split(",")]
    required = {job for name, job in re.findall(r"(\w+): \$\{\{ needs\.([a-z-]+)\.result \}\}", verdict) if '[ "$%s" = success ]' % name in verdict}
    return [job for job in jobs if job not in needs or job not in required]


def test_the_matrix_of_each_call_names_every_part_that_the_run_shares():
    assert left_out(PART) == []
    assert suite_parts({"linux": 28, "windows": 36}) == {"linux": list(range(28)), "windows": list(range(36))}
    for old, new, what in (("|| needs.plan.outputs.shards)", "|| inputs.shards)", "the shards of the matrix"),
                           ("|| needs.plan.outputs.exclude)", "|| inputs.exclude)", "the exclusions of the matrix"),
                           ("|| fromJSON(needs.plan.outputs.counts)[startsWith(matrix.os, 'windows') && 'windows' || 'linux'] }}", "|| 28 }}", "the share of run.py")):
        fixed = PART.replace(old, new)
        assert fixed != PART and "suite: %s do not come from the job plan" % what in left_out(fixed)
    share = PART.replace(', "f23", "f24"]', ', "f23"]')
    assert share != PART and any(line.startswith("frequency: the matrix names 24 parts") for line in left_out(share))


def test_the_verdict_waits_for_every_job_and_takes_only_success():
    assert list(jobs_of(WEB)) == ["bank", "frequency", "settle-list", "settle", "verdict"] and unwaited(WEB) == []
    lax = WEB.replace('[ "$FREQUENCY" = success ]', '[ "$FREQUENCY" != cancelled ]')
    assert lax != WEB and unwaited(lax) == ["frequency"]
    deaf = WEB.replace("needs: [bank, frequency, ", "needs: [bank, ")
    assert deaf != WEB and unwaited(deaf) == ["frequency"]


def test_a_run_by_hand_studies_the_pages_it_names_and_nothing_else():
    """web-tests-pages.yml calls web-tests.yml with `pages`; in such a call only the pages run, and nothing gives a verdict."""
    hand = (WORKFLOWS / "web-tests-pages.yml").read_text(encoding="utf-8")
    assert re.search(r"(?m)^on:\n  workflow_dispatch:\n    inputs:\n      pages:$", hand) and "workflow_call" not in hand
    jobs = jobs_of(hand)
    assert list(jobs) == ["core", "study"] and "uses: ./.github/workflows/core-on-index.yml" in jobs["core"]
    for given in ("uses: ./.github/workflows/web-tests.yml\n", "pages: ${{ inputs.pages }}", "core_source: ${{ needs.core.outputs.source }}",
                  "core_artifact: ${{ needs.core.outputs.artifact }}", "core_sha: ${{ needs.core.outputs.core_sha }}"):
        assert given in jobs["study"], given
    called = jobs_of(WEB)
    assert "pages: ${{ inputs.pages }}" in called["bank"]
    for name in ("frequency", "settle-list", "verdict"):
        assert re.search(r"(?m)^    if: .*inputs\.pages == ''$", called[name]), name
    assert re.search(r"(?m)^    needs: settle-list$", called["settle"]) and "needs.settle-list.outputs.pages != ''" in called["settle"]


def _bash():
    if os.name == "nt":  # never the bash.exe of the Windows subsystem for Linux that sits in System32: the one of Git for Windows is on every runner
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), "C:/Program Files"):
            candidate = pathlib.Path(base or "C:/Program Files") / "Git" / "bin" / "bash.exe"
            if candidate.is_file():
                return str(candidate)
    found = shutil.which("bash")
    assert found, "no bash on this machine, and every runner of the rounds has one"
    return found


@pytest.mark.parametrize(("given", "read"), [
    ("/dom/a.html", ["/dom/a.html"]),
    ("/dom/a.html  /dom/b.any.html?x=1 2 /css/c.https.html ", ["/dom/a.html", "/dom/b.any.html?x=1 2", "/css/c.https.html"]),
    ("/dom/a.html\n/dom/b.html", ["/dom/a.html", "/dom/b.html"]),
    ("wpt_bank/probe.txt", None),
])
def test_the_pages_of_a_part_are_addresses_typed_by_hand_or_a_file(tmp_path, given, read):
    """Runs the line of the step itself: addresses become the file run.py reads, a file name stays."""
    line = next(line.strip() for line in PART.splitlines() if line.strip().startswith('if [[ "$PAGES" == /* ]]'))
    done = subprocess.run([_bash(), "-c", line + '\ncat "$PAGES"'], cwd=ROOT, capture_output=True, text=True, check=True,
                          env={**os.environ, "PAGES": given, "RUNNER_TEMP": tmp_path.as_posix()})
    assert judge().pages_of(done.stdout) == (read or judge().pages_of((ROOT / given).read_text(encoding="utf-8")))


def test_the_list_of_the_second_round_reads_the_parts_of_the_suite_alone():
    """It does not wait for the frequency parts, so it must not read those that happen to have ended."""
    listing = jobs_of(WEB)["settle-list"]
    pattern = re.search(r"(?m)^          pattern: (\S+)$", listing).group(1)
    assert re.search(r"(?m)^    needs: bank$", listing)
    suite = ["wpt-%s-%d" % (system, n) for system, parts in suite_parts({"linux": 3, "windows": 12}).items() for n in parts]
    assert suite and all(fnmatch.fnmatchcase(name, pattern) for name in suite), pattern
    assert [name for system in RUNNERS for name in ("wpt-%s-%s" % (system, part) for part in literals(PART, "shard")[0]) if fnmatch.fnmatchcase(name, pattern)] == []
