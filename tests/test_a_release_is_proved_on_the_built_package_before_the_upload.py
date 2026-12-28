"""The checks of a release that used to start after the publication run on the built package before the upload.

The package is built once (job `build` of publish.yml). Real sites, the launch matrix and the user's install take those bytes, beside the gate; the upload
waits for them and computes the sha256 again. After the upload one thing is left: the index serves the version with those bytes. The pull request that raises
the number runs the same three checks (release-pr.yml).
"""
import importlib.util
import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ("real-sites", "launch-matrix", "user-install")
FILES = {"real-sites": "real-sites.yml", "launch-matrix": "firefox-launch-matrix.yml", "user-install": "user-install.yml"}
WHEEL = "invisible_playwright-77.9.0-py3-none-any.whl"


def _module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILT = _module("built_wheel")


def _jobs(workflow):
    text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#")).split("\njobs:\n", 1)[1]
    marks = list(re.finditer(r"^  ([\w-]+):\s*$", text, re.M))
    return {m.group(1): text[m.start():(marks[i + 1].start() if i + 1 < len(marks) else len(text))] for i, m in enumerate(marks)}


def _needs(job):
    return {n.strip() for n in re.search(r"^    needs: \[?([\w ,-]+)\]?\s*$", job, re.M).group(1).split(",")}


def _dist(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / WHEEL).write_bytes(b"wheel")
    (dist / "invisible_playwright-77.9.0.tar.gz").write_bytes(b"sdist")
    return dist


def _outputs(tmp_path, monkeypatch, *argv):
    out = tmp_path / "output"
    out.write_text("", encoding="utf-8")
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    code = BUILT.main(list(argv))
    return code, dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())


def test_the_files_of_the_build_pass_the_check_and_the_wheel_is_named(tmp_path, monkeypatch):
    dist = _dist(tmp_path)
    code, out = _outputs(tmp_path, monkeypatch, "describe", str(dist))
    assert code == 0 and sorted(json.loads(out["digests"])) == sorted(p.name for p in dist.iterdir())
    code, out = _outputs(tmp_path, monkeypatch, "check", str(dist), out["digests"])
    assert code == 0 and out["wheel"] == (dist.resolve() / WHEEL).as_posix()


CHANGES = {
    "a byte of the wheel changed": lambda d: (d / WHEEL).write_bytes(b"wheeL"),
    "a file is missing": lambda d: (d / WHEEL).unlink(),
    "a file was added": lambda d: (d / "other-1.0-py3-none-any.whl").write_bytes(b"other"),
}


@pytest.mark.parametrize("what", sorted(CHANGES))
def test_files_that_are_not_those_of_the_build_are_refused(tmp_path, monkeypatch, what):
    dist = _dist(tmp_path)
    _, out = _outputs(tmp_path, monkeypatch, "describe", str(dist))
    CHANGES[what](dist)
    code, checked = _outputs(tmp_path, monkeypatch, "check", str(dist), out["digests"])
    assert code == 1 and "wheel" not in checked


def _clock():
    now = [0]
    return lambda: now[0], lambda seconds: now.__setitem__(0, now[0] + seconds)


def test_the_index_is_waited_for_until_it_serves_the_files_of_the_build():
    built = {WHEEL: "a" * 64}
    answers = [{}, OSError("503"), built]

    def ask():
        answer = answers.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return answer

    clock, sleep = _clock()
    BUILT.wait_for_index(built, ask, clock=clock, sleep=sleep)
    assert not answers


def test_an_index_that_serves_other_bytes_is_refused_at_the_deadline():
    clock, sleep = _clock()
    with pytest.raises(BUILT.Refused, match="sha256"):
        BUILT.wait_for_index({WHEEL: "a" * 64}, lambda: {WHEEL: "b" * 64}, clock=clock, sleep=sleep)


def test_the_line_round_builds_once_and_the_upload_waits_for_every_check_of_the_built_package():
    round_, publish = _jobs("tests.yml"), _jobs("publish.yml")
    assert sum(job.count("python -m build") for job in round_.values()) == 1 and "python -m build" in round_["build"]
    for name in CHECKS:
        assert "uses: ./.github/workflows/" + FILES[name] in round_[name]
        assert "digests: ${{ needs.build.outputs.digests }}" in round_[name]
        assert "gate" not in _needs(round_[name]), "the checks run beside the gate, not after it"
    assert {"build", *CHECKS} <= _needs(round_["gate"]), "the verdict is signed without a check of the built package"
    assert not any("python -m build" in job for job in publish.values()), "publish uploads what the line signed, it builds nothing"
    upload = publish["upload"]
    assert {"verify", "gate"} <= _needs(upload)
    assert "uses: ./.github/actions/built-wheel" in upload and upload.index("built-wheel") < upload.index("gh-action-pypi-publish")
    assert "verify-verdict" in publish["verify"] and "digests: ${{ needs.verify.outputs.digests }}" in publish["user-install"]
    assert "upload" in _needs(publish["on-index"]) and "built_wheel.py on-index invisible-playwright" in publish["on-index"]


def test_the_pull_request_that_raises_the_number_runs_the_same_checks_and_has_one_verdict():
    jobs = _jobs("release-pr.yml")
    for name in CHECKS:
        assert "uses: ./.github/workflows/" + FILES[name] in jobs[name]
        assert "digests: ${{ needs.build.outputs.digests }}" in jobs[name]
    assert {"plan", "build", *CHECKS} == _needs(jobs["verdict"])
    assert "    if: always()\n" in jobs["verdict"] and 'test "$CHECKS" = "success success success success"' in jobs["verdict"]


@pytest.mark.parametrize("name", CHECKS)
def test_a_called_check_takes_the_built_package_under_a_group_of_its_own(name):
    text = (ROOT / ".github" / "workflows" / FILES[name]).read_text(encoding="utf-8")
    assert re.search(r"^  workflow_call:\n    inputs:\n      digests:", text, re.M)
    assert "uses: ./.github/actions/built-wheel" in text
    group = re.search(r"^  group: (.*)$", text, re.M).group(1)
    assert group.startswith(name + "-"), "a group of its own: called, github.workflow is the caller's name, so the check's own name comes first"
    if name == "user-install":
        # tests.yml and release-pr.yml both call it on one pull request: each caller has a group of its own, or the second cancels the first.
        callers = [(ROOT / ".github" / "workflows" / w).read_text(encoding="utf-8") for w in ("tests.yml", "release-pr.yml")]
        assert all("uses: ./.github/workflows/user-install.yml" in c for c in callers)
        assert len({re.search(r"^name: (.*)$", c, re.M).group(1) for c in callers}) == 2, "github.workflow does not tell the two callers apart"
        assert "format('built-{0}-', github.workflow)" in group
    else:
        assert "github.workflow" not in group
    assert not re.search(r"^  workflow_run:", text, re.M), "nothing is left to start after the publication"


ASKS = {
    "a version to publish": ('{"released": []}', "## [77.9.0] - 2026-12-23\n", "yes"),
    "a version already published": ('{"released": [{"version": "77.9.0"}]}', "## [77.9.0] - 2026-12-23\n", "no"),
    "a version with no dated section": ('{"released": []}', "## [Unreleased]\n", "no"),
}


def _tree(tmp_path, monkeypatch, ledger, changelog, core_served):
    line = _module("release_line")
    (tmp_path / "pyproject.toml").write_text('version = "77.9.0"\ndependencies = ["invisible-core==77.1.0"]\n', encoding="utf-8")
    (tmp_path / line.LEDGER).write_text(ledger, encoding="utf-8")
    (tmp_path / line.CHANGELOG).write_text(changelog, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(line, "on_index", lambda package, version: core_served)
    out = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    return line, out


@pytest.mark.parametrize("what", sorted(ASKS))
def test_a_tree_asks_for_a_release_by_its_version_and_its_dated_section(tmp_path, monkeypatch, what):
    ledger, changelog, asks = ASKS[what]
    line, out = _tree(tmp_path, monkeypatch, ledger, changelog, True)
    line.main(["asks"])
    assert "asks=%s\n" % asks in out.read_text(encoding="utf-8")


def test_a_release_asked_on_a_core_that_is_not_on_the_index_is_refused(tmp_path, monkeypatch):
    line, out = _tree(tmp_path, monkeypatch, '{"released": []}', "## [77.9.0] - 2026-12-23\n", False)
    assert line.main(["asks"]) == 1
    assert not out.exists() or "asks=" not in out.read_text(encoding="utf-8")
    assert "raise the number: a tagged version is never reused" in line.RAISE


def test_the_upgrade_before_the_upload_goes_from_the_index_to_the_built_wheel():
    from test_upgrade_e2e import _upgrade_plan

    previous, latest, requirement = _upgrade_plan(["77.7.0", "77.8.0"], "dist/" + WHEEL, None)
    assert (previous, latest) == ("77.8.0", "77.9.0") and requirement == (Path("dist") / WHEEL).resolve().as_posix()
