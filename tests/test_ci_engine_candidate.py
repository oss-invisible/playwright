"""scripts/ci_engine_candidate.py: the engine a round of a LINE runs the e2e on is the engine of a candidate of the series, taken from the artifacts of its run.

The pointer `ci/engine-candidate.json` is there if and only if the core of the round comes from a branch (`source=branch`). The script is run here with `gh` replaced by a
fake of the API of GitHub (`_gh`, the one door the script has to it), so what is read is what a run of the series answers:

* `resolve`: a round of main (`index`) with no pointer is `mode=published`; a round of main that finds the pointer is red; a round of a line (`branch`) with no pointer is red;
  a good pointer is `mode=candidate`; a run that is gone, an artifact that expired, an artifact missing for the system, a sha256 that differs, a token the API refuses,
  and a core of the engine that the core of the round does not contain are each red, and each message says where, what and how, and names the rule;
* `download`: the zip is checked against the sha256 of the pointer BEFORE anything is unpacked; the browser of the archive is the last line printed;
* `set`: writes the pointer from a run (the plan of the run, its two artifacts, their digests) and refuses what does not hold.
"""
import hashlib
import importlib.util
import io
import json
import re
import socket
import subprocess
import sys
import tarfile
import threading
import zipfile
from pathlib import Path

import pytest
import yaml
from _module_time import own_time

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "ci_engine_candidate.py"

RUN = 50649970819
SERIES = "699ef7e529c8d5cd05e32454e41288efbdc923df"
ENGINE_CORE = "b477ad63b29b8a16b2892022737750453ae720df"
ROUND_CORE = "1234567890abcdef1234567890abcdef12345678"
SYSTEMS = {"linux": "linux-x86_64", "windows": "win-x86_64"}
IDS = {"linux-x86_64": 17377253236, "win-x86_64": 17377963866}
PLAN_ID = 17375154802
DIGESTS = {"linux-x86_64": "b0c070a7217cc0ee1ae6aa4b886e4d8d9d31edc34582471d4e6e567acb1edcf7", "win-x86_64": "37798cad4b9cbb273b2dc68b9fe6066bd30ecf879b3ef51ce679622d0f59db9f"}


CORE_RUN = 4242


def _module():
    assert SCRIPT.is_file(), "scripts/ci_engine_candidate.py is missing: nothing says which engine a round of a line runs on"
    spec = importlib.util.spec_from_file_location("ci_engine_candidate_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Github:
    """The API of GitHub as the script asks it: `answers[path]` is a str (JSON), bytes (a zip, for a download), an exception to raise, or a list of those, one per call."""

    def __init__(self, module):
        self.module = module
        self.answers = {}
        self.calls = []

    def __call__(self, path, dest=None):
        self.calls.append(path)
        answer = self.answers.get(path)
        if isinstance(answer, list):
            answer = answer.pop(0)
        if answer is None:
            raise self.module.GhError(404, "gh: Not Found (HTTP 404)")
        if isinstance(answer, Exception):
            raise answer
        if dest is None:
            assert isinstance(answer, str), "a text answer was asked for %s" % path
            return answer
        Path(dest).write_bytes(answer)
        return None

    def run(self):
        return "repos/%s/actions/runs/%d" % (self.module.SERIES_REPO, RUN)

    def listing(self, name):
        return "repos/%s/actions/runs/%d/artifacts?name=%s&per_page=100" % (self.module.SERIES_REPO, RUN, name)

    def zip(self, artifact_id):
        return "repos/%s/actions/artifacts/%d/zip" % (self.module.SERIES_REPO, artifact_id)

    def compare(self, base, head):
        return "repos/%s/compare/%s...%s" % (self.module.CORE_REPO, base, head)

    def artifact(self, name, artifact_id, digest, run_id=RUN, head=SERIES, expired=False):
        self.answers[self.listing(name)] = json.dumps({"total_count": 1, "artifacts": [{
            "id": artifact_id, "name": name, "expired": expired, "expires_at": "2026-12-27T17:08:26Z", "digest": digest,
            "workflow_run": {"id": run_id, "head_sha": head}}]})


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A line with a good pointer, a run that has everything the pointer names, and a core that contains the core of the engine."""
    module = _module()
    github = Github(module)
    monkeypatch.setattr(module, "_gh", github)
    own_time(monkeypatch, module, sleep=lambda seconds: None)
    pointer = tmp_path / "ci" / "engine-candidate.json"
    pointer.parent.mkdir()
    pointer.write_text(json.dumps({
        "line": "e77/candidate-2", "run_id": RUN, "series_sha": SERIES, "core_sha": ENGINE_CORE, "seal_tag": "firefox-77-candidate", "core_run": CORE_RUN, "core_commit": ROUND_CORE,
        "systems": {s: {"artifact": "asset-" + s, "sha256": DIGESTS[s]} for s in sorted(DIGESTS)}}, indent=2) + "\n", encoding="utf-8")
    github.answers[github.run()] = json.dumps({"id": RUN, "head_sha": SERIES, "head_branch": "latitude/e77-final7"})
    for system in DIGESTS:
        github.artifact("asset-" + system, IDS[system], "sha256:" + DIGESTS[system])
    github.answers[github.compare(ENGINE_CORE, ROUND_CORE)] = json.dumps({"status": "ahead"})
    github.module = module
    github.pointer = pointer
    github.tmp = tmp_path
    return github


def resolve(world, capsys, system="linux", source="branch", core_sha=ROUND_CORE, out=None):
    argv = ["resolve", "--os", system, "--core-source", source, "--core-sha", core_sha, "--pointer", str(world.pointer),
            "--line-file", str(world.tmp / "ci" / "core-line"), "--seal", str(world.tmp / "seal.json")]
    if out is not None:
        argv += ["--out", str(out)]
    code = world.module.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def assert_red(code, err, where, what, how):
    """A refusal says where (the file and the step), what, how to correct it, and which rule."""
    assert code == 1, "expected a red run, got exit %r with %r" % (code, err)
    fails = [line for line in err.splitlines() if line.startswith("FAIL ")]
    assert len(fails) == 1, "one FAIL line is expected: %s" % err
    err = fails[0]
    assert where in err, "the message does not say where (%r): %s" % (where, err)
    assert what in err, "the message does not say what (%r): %s" % (what, err)
    assert "How to correct it: " in err and how in err.split("How to correct it: ", 1)[1], "the message does not say how (%r): %s" % (how, err)
    assert "Rule: a round of a line runs the e2e on the engine of its candidate" in err, "the message does not name the rule: %s" % err


# ------------------------------------------------------------------------------------------------------------------------------- resolve: the green cases

@pytest.mark.parametrize("system", ["linux", "windows"])
def test_a_round_of_a_line_with_a_good_pointer_runs_on_the_candidate(world, capsys, system):
    out = world.tmp / "plan.json"
    code, stdout, err = resolve(world, capsys, system=system, out=out)
    assert code == 0, err
    assert stdout.splitlines() == ["mode=candidate", "seal_tag=firefox-77-candidate", "run_id=%d" % RUN, "series_sha=" + SERIES]
    plan = json.loads(out.read_text(encoding="utf-8"))
    leg = SYSTEMS[system]
    assert plan["artifact"] == "asset-" + leg and plan["artifact_id"] == IDS[leg] and plan["sha256"] == DIGESTS[leg] and plan["seal_tag"] == "firefox-77-candidate"
    assert world.compare(ENGINE_CORE, ROUND_CORE) in world.calls, "the core of the engine is compared with the core of the round"


def test_a_round_of_main_without_a_pointer_runs_on_the_published_engine(world, capsys):
    world.pointer.unlink()
    code, stdout, err = resolve(world, capsys, source="index", core_sha="")
    assert code == 0, err
    assert stdout == "mode=published\n"
    assert world.calls == [], "a round on the published engine asks GitHub for nothing"


@pytest.mark.parametrize("status", ["identical", "ahead"])
def test_a_core_of_the_round_that_contains_the_core_of_the_engine_is_green(world, capsys, status):
    world.answers[world.compare(ENGINE_CORE, ROUND_CORE)] = json.dumps({"status": status})
    code, stdout, err = resolve(world, capsys)
    assert code == 0 and stdout.startswith("mode=candidate\n"), err


# --------------------------------------------------------------------------------------------------------------------------------- resolve: the red cases

def test_a_round_of_main_that_finds_the_pointer_is_red(world, capsys):
    code, stdout, err = resolve(world, capsys, source="index", core_sha="")
    assert stdout == ""
    assert_red(code, err, "ci/engine-candidate.json", "a round of main or of a branch off the line must not carry ci/engine-candidate.json",
               "remove ci/engine-candidate.json from this branch (after the release the line is over)")


def test_a_round_of_a_line_without_a_pointer_is_red(world, capsys):
    world.pointer.unlink()
    code, stdout, err = resolve(world, capsys)
    assert stdout == ""
    assert_red(code, err, "ci/engine-candidate.json", "this branch round has no ci/engine-candidate.json",
               "run `python scripts/ci_engine_candidate.py set --run-id N --line NAME --core-sha SHA40 --core-run N --core-commit SHA40`")


def line_and_seal(world, line, engine=77):
    (world.tmp / "ci" / "core-line").write_text("# the core line\n" + line + "\n", encoding="utf-8")
    (world.tmp / "seal.json").write_text(json.dumps({"tag": "firefox-%d" % engine}), encoding="utf-8")


def test_a_line_of_the_published_engine_without_a_pointer_runs_on_the_published_engine(world, capsys):
    world.pointer.unlink()
    line_and_seal(world, "release/77.x")
    code, stdout, err = resolve(world, capsys)
    assert code == 0, err
    assert stdout == "mode=published\n"
    assert world.calls == [], "a round on the published engine asks GitHub for nothing"


@pytest.mark.parametrize("line", ["release/78.x", "e77/candidate-2", "release/77.x.old"], ids=["the next engine", "a candidate line", "another name"])
def test_a_line_that_is_not_of_the_published_engine_still_needs_the_pointer(world, capsys, line):
    world.pointer.unlink()
    line_and_seal(world, line)
    code, stdout, err = resolve(world, capsys)
    assert stdout == ""
    assert_red(code, err, "ci/engine-candidate.json", "this branch round has no ci/engine-candidate.json",
               "run `python scripts/ci_engine_candidate.py set --run-id N --line NAME --core-sha SHA40 --core-run N --core-commit SHA40`")


def test_a_run_that_is_gone_is_red(world, capsys):
    del world.answers[world.run()]
    code, stdout, err = resolve(world, capsys)
    assert_red(code, err, "ci/engine-candidate.json", "the run %d of the series is not found any more" % RUN, "pick a newer candidate and set it again")


def test_an_artifact_that_expired_is_red_with_its_date(world, capsys):
    world.artifact("asset-linux-x86_64", IDS["linux-x86_64"], "sha256:" + DIGESTS["linux-x86_64"], expired=True)
    code, stdout, err = resolve(world, capsys)
    assert_red(code, err, "ci/engine-candidate.json", "the run %d expired on 2026-12-27T17:08:26Z" % RUN, "pick a newer candidate and set it again")


def test_an_artifact_missing_in_the_run_for_that_system_is_red(world, capsys):
    del world.answers[world.listing("asset-win-x86_64")]
    world.answers[world.listing("asset-win-x86_64")] = json.dumps({"total_count": 0, "artifacts": []})
    code, stdout, err = resolve(world, capsys, system="windows")
    assert_red(code, err, "ci/engine-candidate.json", "the run %d of the series has no artifact named asset-win-x86_64" % RUN, "pick a candidate whose build legs finished")
    code, stdout, err = resolve(world, capsys, system="linux")
    assert code == 0, "the other system is not affected: %s" % err


def test_a_pointer_without_the_artifact_of_that_system_is_red(world, capsys):
    data = json.loads(world.pointer.read_text(encoding="utf-8"))
    del data["systems"]["win-x86_64"]
    world.pointer.write_text(json.dumps(data), encoding="utf-8")
    code, stdout, err = resolve(world, capsys, system="windows")
    assert_red(code, err, "ci/engine-candidate.json", "the pointer holds no artifact for win-x86_64", "write it again with `python scripts/ci_engine_candidate.py set ...`")


def test_a_digest_that_differs_from_the_pointer_is_red(world, capsys):
    world.artifact("asset-linux-x86_64", IDS["linux-x86_64"], "sha256:" + "0" * 64)
    code, stdout, err = resolve(world, capsys)
    assert_red(code, err, "ci/engine-candidate.json", "has the sha256 " + "0" * 64 + ", the pointer says " + DIGESTS["linux-x86_64"], "pick the candidate again and set it again")


@pytest.mark.parametrize("status", [401, 403], ids=["401", "403"])
def test_a_token_the_api_refuses_is_red_with_the_permission_to_give(world, capsys, status):
    world.answers[world.run()] = world.module.GhError(status, "gh: Resource not accessible by integration (HTTP %d)" % status)
    code, stdout, err = resolve(world, capsys)
    assert_red(code, err, "ci/engine-candidate.json", "GitHub refused the token of this repository (HTTP %d)" % status, "the token of this repository cannot read the artifacts of the series")
    assert "permissions: actions: read" in err


@pytest.mark.parametrize("status", ["behind", "diverged"])
def test_a_core_of_the_round_that_does_not_contain_the_core_of_the_engine_is_red(world, capsys, status):
    world.answers[world.compare(ENGINE_CORE, ROUND_CORE)] = json.dumps({"status": status})
    code, stdout, err = resolve(world, capsys)
    assert_red(code, err, "ci/engine-candidate.json", "is not an ancestor of the core of this round (%s): the comparison says %r" % (ROUND_CORE, status),
               "the core branch of this round must contain that commit")


def test_a_round_that_has_no_core_commit_is_red(world, capsys):
    code, stdout, err = resolve(world, capsys, core_sha="")
    assert_red(code, err, "ci/engine-candidate.json", "the core of this round is ''", "core-sha: ${{ needs.core-on-index.outputs.core_sha }}")


def test_a_pointer_that_is_not_what_set_writes_is_red(world, capsys):
    data = json.loads(world.pointer.read_text(encoding="utf-8"))
    data["core_sha"] = "b477ad6"
    world.pointer.write_text(json.dumps(data), encoding="utf-8")
    code, stdout, err = resolve(world, capsys)
    assert_red(code, err, "ci/engine-candidate.json", "core_sha is 'b477ad6', a sha of 40 hexadecimal digits is expected", "write it again with `python scripts/ci_engine_candidate.py set ...`")


def test_a_dropped_connection_is_tried_again_and_any_other_error_is_not(world, capsys):
    world.answers[world.run()] = [world.module.GhError(None, "read tcp: connection reset by peer"), world.module.GhError(502, "HTTP 502"), json.dumps({"head_sha": SERIES})]
    code, stdout, err = resolve(world, capsys)
    assert code == 0, err
    assert world.calls.count(world.run()) == 3
    world.calls.clear()
    world.answers[world.run()] = [world.module.GhError(403, "HTTP 403"), json.dumps({"head_sha": SERIES})]
    code, stdout, err = resolve(world, capsys)
    assert code == 1 and world.calls.count(world.run()) == 1, "a refusal is the end, no second try"
    world.calls.clear()
    world.answers[world.run()] = [world.module.GhError(None, "connection reset by peer")] * 3
    code, stdout, err = resolve(world, capsys)
    assert code == 1 and world.calls.count(world.run()) == 3, "three drops are the end"


# ---------------------------------------------------------------------------------------------------------------------------------------------- download

def _engine_zip(system):
    """The zip of an artifact `asset-<system>`: one archive of the engine, as the series uploads it."""
    inner = io.BytesIO()
    if system == "win-x86_64":
        name = "firefox-77-candidate-stealth-win-x86_64.zip"
        with zipfile.ZipFile(inner, "w") as archive:
            archive.writestr("firefox.exe", b"MZ windows browser")
            archive.writestr("application.ini", b"[App]\nVersion=159.0\n")
    else:
        name = "firefox-77-candidate-stealth-linux-x86_64.tar.gz"
        with tarfile.open(fileobj=inner, mode="w:gz") as archive:
            for member, body in (("firefox", b"\x7fELF linux browser"), ("application.ini", b"[App]\nVersion=159.0\n")):
                info = tarfile.TarInfo(member)
                info.size = len(body)
                info.mode = 0o755 if member == "firefox" else 0o644
                archive.addfile(info, io.BytesIO(body))
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as archive:
        archive.writestr(name, inner.getvalue())
    return outer.getvalue()


def _plan(world, system, zipped):
    leg = SYSTEMS[system]
    plan = world.tmp / "plan.json"
    plan.write_text(json.dumps({"mode": "candidate", "system": leg, "artifact_id": IDS[leg], "artifact": "asset-" + leg, "sha256": hashlib.sha256(zipped).hexdigest(),
                                "seal_tag": "firefox-77-candidate", "run_id": RUN, "series_sha": SERIES, "line": "e77/candidate-2"}), encoding="utf-8")
    world.answers[world.zip(IDS[leg])] = zipped
    return plan


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_the_download_checks_the_sha256_then_unpacks_and_prints_the_browser(world, capsys, system):
    zipped = _engine_zip(SYSTEMS[system])
    plan = _plan(world, system, zipped)
    dest = world.tmp / "engine"
    code = world.module.main(["download", "--plan", str(plan), "--dest", str(dest)])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    browser = captured.out.splitlines()[-1]
    assert browser == (dest / "ff" / ("firefox.exe" if system == "windows" else "firefox")).resolve().as_posix()
    assert "\\" not in browser and Path(browser).is_file()
    assert (dest / "ff" / "application.ini").is_file(), "the whole archive is unpacked next to the browser"
    assert not (dest / "asset.zip").exists(), "the zip is not kept"


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_a_zip_whose_sha256_differs_is_red_before_anything_is_unpacked(world, capsys, system):
    zipped = _engine_zip(SYSTEMS[system])
    plan = _plan(world, system, zipped)
    data = json.loads(plan.read_text(encoding="utf-8"))
    data["sha256"] = "f" * 64
    plan.write_text(json.dumps(data), encoding="utf-8")
    dest = world.tmp / "engine"
    code = world.module.main(["download", "--plan", str(plan), "--dest", str(dest)])
    captured = capsys.readouterr()
    assert_red(code, captured.err, "scripts/ci_engine_candidate.py download", "has the sha256 %s, the pointer says %s; nothing was unpacked" % (hashlib.sha256(zipped).hexdigest(), "f" * 64),
               "set the pointer again from the candidate")
    assert captured.out == ""
    assert not (dest / "art").exists() and not (dest / "ff").exists(), "nothing is unpacked before the sha256 is checked"


def test_an_artifact_with_two_archives_is_red(world, capsys):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as archive:
        archive.writestr("firefox.exe", b"MZ")
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as archive:
        archive.writestr("firefox-77-candidate-stealth-win-x86_64.zip", inner.getvalue())
        archive.writestr("firefox-76-stealth-win-x86_64.zip", inner.getvalue())
    plan = _plan(world, "windows", outer.getvalue())
    code = world.module.main(["download", "--plan", str(plan), "--dest", str(world.tmp / "engine")])
    assert_red(code, capsys.readouterr().err, "scripts/ci_engine_candidate.py download", "holds 2 archives named firefox-*-stealth-win-x86_64.*, one is expected", "pick another")


# -------------------------------------------------------------------------------------------------------------------------------------------------- set

def _plan_zip(**changes):
    plan = {"kind": "candidate", "run_id": RUN, "series_commit": SERIES, "seal_tag": "firefox-77-candidate", "core_ref": ENGINE_CORE}
    plan.update(changes)
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as archive:
        archive.writestr("release-plan.json", json.dumps(plan))
    return outer.getvalue()


@pytest.fixture
def run_of_the_series(world):
    """What the API says of the run 50649970819 of the series: its plan and its two artifacts."""
    world.pointer.unlink()
    world.artifact("release-plan", PLAN_ID, "sha256:" + "1" * 64)
    world.answers[world.zip(PLAN_ID)] = _plan_zip()
    return world


def set_pointer(world, capsys, core_sha=ENGINE_CORE, run_id=RUN):
    code = world.module.main(["set", "--run-id", str(run_id), "--line", "e77/candidate-2", "--core-sha", core_sha, "--pointer", str(world.pointer),
                              "--core-run", str(CORE_RUN), "--core-commit", ROUND_CORE])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_set_writes_the_pointer_of_the_run(run_of_the_series, capsys):
    world = run_of_the_series
    code, out, err = set_pointer(world, capsys)
    assert code == 0, err
    written = json.loads(world.pointer.read_text(encoding="utf-8"))
    assert written == {"line": "e77/candidate-2", "run_id": RUN, "series_sha": SERIES, "core_sha": ENGINE_CORE, "seal_tag": "firefox-77-candidate",
                       "core_run": CORE_RUN, "core_commit": ROUND_CORE,
                       "systems": {"linux-x86_64": {"artifact": "asset-linux-x86_64", "sha256": DIGESTS["linux-x86_64"]},
                                   "win-x86_64": {"artifact": "asset-win-x86_64", "sha256": DIGESTS["win-x86_64"]}}}
    assert not [c for c in world.calls if c == world.zip(IDS["linux-x86_64"]) or c == world.zip(IDS["win-x86_64"])], "`set` downloads no engine"
    code = world.module.main(["resolve", "--os", "linux", "--core-source", "branch", "--core-sha", ROUND_CORE, "--pointer", str(world.pointer)])
    assert code == 0, "what `set` writes is what `resolve` accepts: %s" % capsys.readouterr().err


def test_set_refuses_a_run_whose_plan_is_of_another_commit(run_of_the_series, capsys):
    world = run_of_the_series
    world.answers[world.zip(PLAN_ID)] = _plan_zip(series_commit="0" * 40)
    code, out, err = set_pointer(world, capsys)
    assert_red(code, err, "scripts/ci_engine_candidate.py set", "is not the head commit of the run (%s)" % SERIES, "pick another run")
    assert not world.pointer.exists(), "a refusal writes nothing"


def test_set_refuses_a_run_that_is_not_a_candidate(run_of_the_series, capsys):
    world = run_of_the_series
    world.answers[world.zip(PLAN_ID)] = _plan_zip(kind="release")
    code, out, err = set_pointer(world, capsys)
    assert_red(code, err, "scripts/ci_engine_candidate.py set", "the run %d is a 'release' run, not a candidate" % RUN, "pick a candidate run")


def test_set_refuses_an_artifact_that_expired_or_has_no_digest(run_of_the_series, capsys):
    world = run_of_the_series
    world.artifact("asset-win-x86_64", IDS["win-x86_64"], "sha256:" + DIGESTS["win-x86_64"], expired=True)
    code, out, err = set_pointer(world, capsys)
    assert_red(code, err, "scripts/ci_engine_candidate.py set", "the run %d expired on 2026-12-27T17:08:26Z" % RUN, "pick a newer candidate and set it again")
    world.artifact("asset-win-x86_64", IDS["win-x86_64"], None)
    code, out, err = set_pointer(world, capsys)
    assert_red(code, err, "scripts/ci_engine_candidate.py set", "has no sha256 digest in the API", "pick a newer candidate")


def test_set_refuses_an_artifact_of_another_run_and_a_short_core_sha(run_of_the_series, capsys):
    world = run_of_the_series
    world.artifact("asset-linux-x86_64", IDS["linux-x86_64"], "sha256:" + DIGESTS["linux-x86_64"], run_id=1)
    code, out, err = set_pointer(world, capsys)
    assert_red(code, err, "scripts/ci_engine_candidate.py set", "is of the run 1 at", "pick the run again")
    code, out, err = set_pointer(world, capsys, core_sha="b477ad6")
    assert_red(code, err, "scripts/ci_engine_candidate.py set", "--core-sha is 'b477ad6', a sha of 40 hexadecimal digits is expected", "give the full commit of the core")


# -------------------------------------------------------------------------------------------------------------------------------- the wheel of the core

def _core_run(world, head=ROUND_CORE, digest=None):
    wheel = io.BytesIO()
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("invisible_core-79.93.0-py3-none-any.whl", b"the wheel")
        archive.writestr("invisible_core-79.93.0.tar.gz", b"the sdist")
    body = wheel.getvalue()
    repo = world.module.CORE_REPO
    world.answers["repos/%s/actions/runs/%d" % (repo, CORE_RUN)] = json.dumps({"id": CORE_RUN, "head_sha": head})
    world.answers["repos/%s/actions/runs/%d/artifacts?name=package-dist&per_page=100" % (repo, CORE_RUN)] = json.dumps({"total_count": 1, "artifacts": [{
        "id": 7, "name": "package-dist", "expired": False, "expires_at": "2026-12-27T17:08:26Z",
        "digest": digest or "sha256:" + hashlib.sha256(body).hexdigest(), "workflow_run": {"id": CORE_RUN, "head_sha": head}}]})
    world.answers["repos/%s/actions/artifacts/7/zip" % repo] = body


def core_wheel(world, capsys):
    code = world.module.main(["core-wheel", "--dest", str(world.tmp / "core-wheel"), "--pointer", str(world.pointer)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_the_wheel_of_the_cores_line_run_is_the_core_of_the_round(world, capsys):
    _core_run(world)
    code, out, err = core_wheel(world, capsys)
    assert code == 0, err
    assert "sha=%s" % ROUND_CORE in out.splitlines()
    assert [p.name for p in (world.tmp / "core-wheel").iterdir()] == ["invisible_core-79.93.0-py3-none-any.whl"]


@pytest.mark.parametrize("changes, what", [({"head": "0" * 40}, "the run %d of the core is at" % CORE_RUN),
                                           ({"digest": "sha256:" + "0" * 64}, "GitHub says")])
def test_a_core_wheel_that_is_not_the_one_of_the_pointer_is_refused(world, capsys, changes, what):
    _core_run(world, **changes)
    code, out, err = core_wheel(world, capsys)
    assert code == 1
    assert what in err, err
    assert "wheel=" not in out


def test_a_commit_of_the_core_asked_by_hand_without_a_pointer_runs_on_the_published_engine(world, capsys, monkeypatch):
    """The full round of a commit of the core is started by hand on main, which has no pointer: without CORE_REF that branch round is refused."""
    world.pointer.unlink()
    monkeypatch.setenv("CORE_REF", ROUND_CORE)
    code, stdout, err = resolve(world, capsys)
    assert code == 0, err
    assert stdout == "mode=published\n"
    assert world.calls == [], "a round on the published engine asks GitHub for nothing"


# ---------------------------------------------------------------------------------------------------------------------------------------------- a download that stops


def _fake_gh(tmp_path, monkeypatch, body):
    """`gh` is the Python program `body`, a real process that writes to its standard output: the module starts it through `subprocess.Popen`."""
    program = tmp_path / "gh.py"
    program.write_text(body, encoding="utf-8")
    real = subprocess.Popen

    def popen(command, *args, **kwargs):
        if command[0] == "gh":
            command = [sys.executable, str(program), *command[1:]]
        return real(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", popen)


@pytest.mark.timeout(300)
def test_a_download_that_stops_growing_is_closed_with_its_children_and_is_a_dropped_connection(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "STALL_SECONDS", 10, raising=False)
    server = socket.create_server(("127.0.0.1", 0))
    heard = []

    def listen():
        # The child of gh holds one end of this connection for as long as it lives: the read ends only when it is closed. A child left alive gets
        # to the end of its own sleep and says so, so it is seen in what was heard. That sleep ends inside the time limit of this test: code that
        # waits for the child ends in a failed test, not in a killed test process (on Windows pytest-timeout ends the process, with no report).
        connection, _ = server.accept()
        with connection:
            try:
                while chunk := connection.recv(16):
                    heard.append(chunk)
            except ConnectionResetError:
                pass
        heard.append(b" closed")

    reader = threading.Thread(target=listen, daemon=True)
    reader.start()
    child = "import socket,time\nheld = socket.create_connection(('127.0.0.1', %d))\nheld.sendall(b'up')\ntime.sleep(150)\nheld.sendall(b' slept')\n" % server.getsockname()[1]
    _fake_gh(tmp_path, monkeypatch, "import subprocess,sys,time\nsys.stdout.write('PK')\nsys.stdout.flush()\nsubprocess.Popen([sys.executable, '-c', %r])\ntime.sleep(120)\n" % child)
    with server:
        with pytest.raises(module.GhError) as failure:
            module._gh("repos/x/y/actions/artifacts/1/zip", str(tmp_path / "out.zip"))
        assert failure.value.status is None and module.NETWORK.search(failure.value.text), failure.value.text
        assert "the download stalled" in failure.value.text, failure.value.text
        reader.join()
    assert b"".join(heard) == b"up closed", heard


def test_a_slow_download_that_keeps_growing_is_not_closed(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "STALL_SECONDS", 10, raising=False)
    _fake_gh(tmp_path, monkeypatch, "import sys,time\nfor _ in range(24):\n    sys.stdout.write('x')\n    sys.stdout.flush()\n    time.sleep(0.5)\n")
    out = tmp_path / "out.zip"
    assert module._gh("repos/x/y/actions/artifacts/1/zip", str(out)) is None
    assert out.read_bytes() == b"x" * 24


#: writes one byte every half second for half a minute: it never stops growing, and it is far below any speed an archive can be downloaded at
TRICKLE = "import sys,time\nfor _ in range(60):\n    sys.stdout.write('x')\n    sys.stdout.flush()\n    time.sleep(0.5)\n"


def test_a_download_too_slow_to_end_in_its_time_is_closed_and_is_a_dropped_connection(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "SLOW_AFTER_SECONDS", 3, raising=False)
    monkeypatch.setattr(module, "MIN_BYTES_PER_SECOND", 1000, raising=False)
    _fake_gh(tmp_path, monkeypatch, TRICKLE)
    with pytest.raises(module.GhError) as failure:
        module._gh("repos/x/y/actions/artifacts/1/zip", str(tmp_path / "out.zip"))
    assert failure.value.status is None and module.NETWORK.search(failure.value.text), failure.value.text
    assert "too slow" in failure.value.text, failure.value.text


def test_a_download_above_the_lowest_speed_is_not_closed(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "SLOW_AFTER_SECONDS", 5, raising=False)
    monkeypatch.setattr(module, "MIN_BYTES_PER_SECOND", 100, raising=False)
    _fake_gh(tmp_path, monkeypatch, "import sys,time\nsys.stdout.write('x' * 100000)\nfor _ in range(14):\n    sys.stdout.flush()\n    time.sleep(0.5)\n    sys.stdout.write('x')\n")
    out = tmp_path / "out.zip"
    assert module._gh("repos/x/y/actions/artifacts/1/zip", str(out)) is None
    assert out.stat().st_size == 100014


def _jobs_that_download() -> tuple[dict, dict]:
    """The limit in seconds of every job of this repository that downloads the engine of a candidate, and of every job that downloads the
    wheel of the core. A limit written as an expression counts with the smallest of its numbers."""
    engine, wheel = {}, {}
    for path in (ROOT / ".github" / "workflows").glob("*.yml"):
        for job, body in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].items():
            steps = body.get("steps", [])
            seconds = 60 * min(int(number) for number in re.findall(r"\d+", str(body.get("timeout-minutes", 360))))
            name = "%s:%s" % (path.name, job)
            if any(step.get("uses", "") == "./.github/actions/engine" for step in steps):
                engine[name] = seconds
            if any("ci_engine_candidate.py" in step.get("run", "") and "core-wheel" in step.get("run", "") for step in steps):
                wheel[name] = seconds
    return engine, wheel


def test_every_try_of_a_download_fits_in_half_of_the_narrowest_job_that_asks_for_it():
    # A try that is still running when GitHub ends the job is never tried again. All the tries and the waits between them may take half of the
    # limit of the narrowest job; the other half is for the work the job is there for.
    module = _module()
    engine, wheel = _jobs_that_download()
    assert {"e2e-cells.yml:linux", "e2e-cells.yml:windows"} <= set(engine) and {"tests.yml:build", "publish.yml:verify"} <= set(wheel), (engine, wheel)
    waits = sum(module.WAIT_SECONDS * 2 ** again for again in range(module.TRIES - 1))
    narrowest = min(engine, key=engine.get)
    assert module.TRIES * module.DOWNLOAD_TIMEOUT_SECONDS + waits <= engine[narrowest] / 2, (narrowest, engine[narrowest])
    # The wheel of the core is far below 60 MB: a try of it that still runs after SLOW_AFTER_SECONDS is below the lowest speed, and is closed.
    narrowest = min(wheel, key=wheel.get)
    assert module.TRIES * max(module.STALL_SECONDS, module.SLOW_AFTER_SECONDS) + waits <= wheel[narrowest] / 2, (narrowest, wheel[narrowest])
