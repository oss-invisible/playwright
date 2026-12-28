"""A release line follows invisible-core by itself: what `scripts/core_follow.py` writes and what it refuses."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("core_follow", ROOT / "scripts" / "core_follow.py")
cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cf)

PYPROJECT = '[project]\nversion = "77.12.0"\ndependencies = [\n    "invisible_core==77.91.0",\n]\n'
CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n### Added\n- a thing\n\n## [77.12.0] - 2026-12-22\n"
POINTER = json.dumps({"line": "engine/firefox-77", "run_id": 1, "series_sha": "a" * 40, "core_sha": "b" * 40, "seal_tag": "firefox-77",
                      "systems": {}, "core_run": 10, "core_commit": "c" * 40}, indent=2) + "\n"
LINE = (PYPROJECT, CHANGELOG, POINTER)
HEAD = (*cf.follow(PYPROJECT, CHANGELOG, "77.92.0", "2026-12-24")[:2], cf.pointer_after(POINTER, 11, "d" * 40))
NAMES = ["CHANGELOG.md", "ci/engine-candidate.json", "ci/py-lock/gate.in", "ci/py-lock/gate.txt", "pyproject.toml"]
WHEEL = [{"filename": "x.whl", "yanked": False}]


def test_the_follow_writes_the_pin_the_next_number_and_a_dated_entry():
    pyproject, changelog, number = cf.follow(PYPROJECT, CHANGELOG, "77.92.0", "2026-12-24")
    assert number == "77.13.0"
    assert pyproject == PYPROJECT.replace("77.12.0", "77.13.0").replace("77.91.0", "77.92.0")
    assert changelog == CHANGELOG.replace(
        "## [Unreleased]\n", "## [Unreleased]\n\n## [77.13.0] - 2026-12-24\n\nRequires invisible-core 77.92.0.\n")


def test_the_newest_core_is_of_the_same_engine_and_installable():
    releases = {"77.9.0": WHEEL, "77.92.0": WHEEL, "77.93.0": [{"filename": "x.whl", "yanked": True}],
                "77.94.0": [{"filename": "x.tar.gz"}], "78.1.0": WHEEL, "77.95.0rc1": WHEEL, "77.96.0": []}
    assert cf.newest(releases, "77") == "77.92.0"
    assert cf.newest(releases, "79") is None


def test_the_commit_that_is_the_follow_passes():
    cf.only_the_follow(NAMES, LINE, HEAD)


def test_the_pointer_changes_only_the_run_and_the_commit_of_the_core():
    before, after = json.loads(POINTER), json.loads(HEAD[2])
    assert {k for k in before if before[k] != after[k]} == {"core_run", "core_commit"} and list(before) == list(after)
    assert HEAD[2] == POINTER.replace('"core_run": 10', '"core_run": 11').replace("c" * 40, "d" * 40)


@pytest.mark.parametrize("names, head", [
    (NAMES + ["src/x.py"], HEAD),
    (["CHANGELOG.md", "pyproject.toml"], HEAD),
    (NAMES, (HEAD[0] + "# one more line\n", HEAD[1], HEAD[2])),
    (NAMES, (HEAD[0], HEAD[1] + "- one more line\n", HEAD[2])),
    (NAMES, (HEAD[0].replace("77.13.0", "77.20.0"), HEAD[1], HEAD[2])),
    (NAMES, (HEAD[0].replace("77.92.0", "78.1.0"), HEAD[1], HEAD[2])),
    (NAMES, (HEAD[0].replace("77.92.0", "77.90.0"), HEAD[1], HEAD[2])),
    (NAMES, (HEAD[0], HEAD[1], HEAD[2].replace('"run_id": 1,', '"run_id": 2,'))),
    (NAMES, (HEAD[0], HEAD[1], HEAD[2].replace("engine/firefox-77", "e77/candidate"))),
    (NAMES, (HEAD[0], HEAD[1], json.dumps(json.loads(HEAD[2]), indent=4) + "\n")),
    (NAMES, (HEAD[0], HEAD[1], HEAD[2].replace('"core_run": 11,', ""))),
    (NAMES, (HEAD[0], HEAD[1], "not a pointer\n")),
])
def test_any_other_line_stops_it(names, head):
    with pytest.raises(cf.Refused):
        cf.only_the_follow(names, LINE, head)


@pytest.mark.parametrize("head", [("in\n# more\n", "txt\n"), ("in\n", "txt\nrequests==0.0.1\n")])
def test_a_lock_that_is_not_the_compiled_one_stops_it(head):
    cf.only_the_lock(("in\n", "txt\n"), ("in\n", "txt\n"))
    with pytest.raises(cf.Refused):
        cf.only_the_lock(head, ("in\n", "txt\n"))


# -- the core behind the pointer -------------------------------------------------------------------------------------------------------------

CORE, ENGINE, COMMIT = "77.92.0", "engine/firefox-77", "d" * 40
WHEEL_NAME = f"invisible_core-{CORE}-py3-none-any.whl"


class Core:
    """What GitHub and the index say about the run of the core that the pointer names: `_gh` is the one door ci_engine_candidate.py has to it."""

    def __init__(self, monkeypatch, run=None, wheel=WHEEL_NAME, served=None, attestation=True):
        body = io.BytesIO()
        with zipfile.ZipFile(body, "w") as archive:
            archive.writestr(wheel, b"the wheel")
        self.zip = body.getvalue()
        repo = cf.candidate.CORE_REPO
        self.run = {"id": 11, "head_sha": COMMIT, "conclusion": "success", "event": "push", "head_branch": ENGINE,
                    "head_repository": {"full_name": repo}, **(run or {})}
        self.answers = {
            f"repos/{repo}/actions/runs/11": json.dumps(self.run),
            f"repos/{repo}/actions/runs/11/artifacts?name=package-dist&per_page=100": json.dumps({"artifacts": [{
                "id": 7, "name": "package-dist", "expired": False, "digest": "sha256:" + hashlib.sha256(self.zip).hexdigest()}]}),
            f"repos/{repo}/actions/artifacts/7/zip": self.zip,
        }
        self.files = [{"filename": WHEEL_NAME, "yanked": False, "digests": {"sha256": hashlib.sha256(served or b"the wheel").hexdigest()}}]
        self.attested, self.asked = [], []
        monkeypatch.setattr(cf.candidate, "_gh", self.gh)

        def attested(path, commit):
            self.attested.append((Path(path).name, commit))
            if not attestation:
                raise cf.Refused("no attestation")
        monkeypatch.setattr(cf, "attested", attested)

    def gh(self, path, dest=None):
        self.asked.append(path)
        if path not in self.answers:
            raise cf.candidate.GhError(404, "gh: Not Found (HTTP 404)")
        if dest is None:
            return self.answers[path]
        Path(dest).write_bytes(self.answers[path])
        return None


def test_the_core_of_the_green_run_of_its_line_that_the_index_serves_is_taken(monkeypatch):
    core = Core(monkeypatch)
    cf.proven_core(HEAD[2], CORE, core.files)
    assert core.attested == [(WHEEL_NAME, COMMIT)]


@pytest.mark.parametrize("world, why", [
    (dict(run={"conclusion": "failure"}), "not a green push"),
    (dict(run={"event": "pull_request"}), "not a green push"),
    (dict(run={"head_branch": "engine/firefox-78"}), "not a green push"),
    (dict(run={"head_repository": {"full_name": "somebody/core"}}), "not a green push"),
    (dict(run={"head_sha": "e" * 40}), "of the core is at"),
    (dict(wheel="invisible_core-77.93.0-py3-none-any.whl"), "not invisible-core 77.92.0"),
    (dict(served=b"other bytes"), "does not serve the bytes"),
    (dict(attestation=False), "no attestation"),
])
def test_a_core_that_is_not_proved_is_refused(monkeypatch, world, why):
    core = Core(monkeypatch, **world)
    with pytest.raises(cf.Refused, match=why):
        cf.proven_core(HEAD[2], CORE, core.files)


@pytest.mark.parametrize("files", [[], [{"filename": WHEEL_NAME, "yanked": True, "digests": {"sha256": hashlib.sha256(b"the wheel").hexdigest()}}]])
def test_a_wheel_the_index_does_not_serve_is_refused(monkeypatch, files):
    Core(monkeypatch)
    with pytest.raises(cf.Refused, match="does not serve the bytes"):
        cf.proven_core(HEAD[2], CORE, files)


def test_a_pointer_of_another_engine_is_refused_before_github_is_asked(monkeypatch):
    core = Core(monkeypatch)
    with pytest.raises(cf.Refused, match="is of the line"):
        cf.proven_core(HEAD[2], "78.1.0", core.files)
    assert core.asked == []


def test_an_attestation_of_another_workflow_or_commit_is_refused(monkeypatch):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=1, stdout="", stderr="no attestation found")
    monkeypatch.setattr(cf, "subprocess", SimpleNamespace(run=run))
    with pytest.raises(cf.Refused, match="no attestation"):
        cf.attested("w.whl", COMMIT)
    assert calls == [["gh", "attestation", "verify", "w.whl", "--repo", "oss-invisible/core",
                      "--signer-workflow", "oss-invisible/core/.github/workflows/ci.yml", "--source-digest", COMMIT]]


def test_the_run_of_the_cores_line_that_built_the_served_wheel_is_taken(monkeypatch):
    core = Core(monkeypatch)
    listing = f"repos/oss-invisible/core/actions/workflows/ci.yml/runs?branch={ENGINE}&event=push&status=success&per_page=30"
    core.answers[listing] = json.dumps({"workflow_runs": [{"id": 12, "head_sha": "f" * 40}, {"id": 11, "head_sha": COMMIT}]})
    assert cf.core_run_for(POINTER, CORE, core.files) == (11, COMMIT)
    assert core.asked[0] == listing
    core.answers[listing] = json.dumps({"workflow_runs": [{"id": 12, "head_sha": "f" * 40}]})
    with pytest.raises(cf.Refused, match=f"no run of the core on {ENGINE}"):
        cf.core_run_for(POINTER, CORE, core.files)


def test_the_signed_run_is_looked_for_as_publish_yml_looks_for_it(monkeypatch):
    core = Core(monkeypatch)
    asked = re.search(r'gh api "repos/\$GITHUB_REPOSITORY/(actions/workflows/tests\.yml/runs\?[^"]+)"',
                      (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")).group(1)
    core.answers["repos/o/r/" + asked.replace("engine/$ENGINE_TAG", ENGINE)] = json.dumps(
        {"workflow_runs": [{"id": 5, "head_sha": "1" * 40}, {"id": 6, "head_sha": "2" * 40}]})
    for sha, tree in (("1" * 40, "other"), ("2" * 40, "the tree")):
        core.answers[f"repos/o/r/git/commits/{sha}"] = json.dumps({"tree": {"sha": tree}})
    assert cf.signed_run("o/r", ENGINE, "the tree") == 6
    assert cf.signed_run("o/r", ENGINE, "a third tree") is None


# -- the two commands, on real repositories -------------------------------------------------------------------------------------------------

def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=core-follow-test", "-c", "commit.gpgsign=false", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def _write(repo: Path, files: dict, subject: str) -> str:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "--quiet", "-m", subject)
    return _git(repo, "rev-parse", "HEAD")


class Road:
    """origin with release/77.x and engine/firefox-77 on one commit, and the clones the two jobs work in."""

    def __init__(self, tmp_path, monkeypatch, line_files=None):
        self.tmp, self.monkeypatch = tmp_path, monkeypatch
        self.seed, self.origin = tmp_path / "seed", tmp_path / "origin.git"
        self.seed.mkdir()
        _git(self.seed, "init", "--quiet", "-b", "main")
        self.base = _write(self.seed, {"pyproject.toml": PYPROJECT, "CHANGELOG.md": CHANGELOG, "ci/engine-candidate.json": POINTER,
                                       "ci/py-lock/gate.in": "in\n", "ci/py-lock/gate.txt": "txt\n", "ci/regressions.json": "[]\n",
                                       "scripts/playwright_pin.txt": "1.0.0\n", **(line_files or {})}, "the line")
        for name in ("release/77.x", ENGINE):
            _git(self.seed, "branch", name)
        subprocess.run(["git", "clone", "--quiet", "--bare", str(self.seed), str(self.origin)], check=True, capture_output=True)
        _git(self.seed, "remote", "add", "origin", self.origin.as_uri())
        self.summary = tmp_path / "summary.md"
        monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(self.summary))
        monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL})
        monkeypatch.setattr(cf, "core_run_for", lambda pointer, core, files: (11, COMMIT))
        monkeypatch.setattr(cf, "compiled_lock", lambda pyproject, core, pin, line_in: (f"in {core}\n", f"txt {core}\n"))
        monkeypatch.setattr(cf, "proven_core", lambda pointer, core, files: None)
        monkeypatch.setattr(cf, "signed_run", lambda repo, engine, tree: 5)
        self.follow = f"follow/core-{CORE}-{self.base[:8]}"

    def clone(self, name: str, at: str) -> Path:
        work = self.tmp / name
        # autocrlf is fixed before the checkout: set afterwards, a checkout made with CRLF reads as changed in every file.
        subprocess.run(["git", "clone", "--quiet", "-c", "core.autocrlf=false", self.origin.as_uri(), str(work)], check=True, capture_output=True)
        for key, value in (("user.name", "t"), ("user.email", "core-follow-test"), ("commit.gpgsign", "false")):
            _git(work, "config", key, value)
        _git(work, "checkout", "--quiet", "--detach", at)
        return work

    def run(self, work: Path, *argv: str) -> int:
        self.monkeypatch.chdir(work)
        return cf.main(list(argv))

    def at(self, branch: str) -> str:
        return _git(self.origin, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")

    def heads(self) -> dict:
        return dict(line.split(" ")[::-1] for line in _git(self.origin, "for-each-ref", "--format=%(objectname) %(refname:short)", "refs/heads").splitlines())

    def command(self, base: str, head: str) -> str:
        return f'gh pr create -R o/r --base {base} --head {head} --title "release 77.13.0: requires invisible-core {CORE}" --body ""'


def test_propose_pushes_one_commit_under_two_names_and_no_line(tmp_path, monkeypatch):
    road = Road(tmp_path, monkeypatch)
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 0
    heads = road.heads()
    proposed = heads[road.follow]
    assert heads == {"main": road.base, "release/77.x": road.base, ENGINE: road.base, road.follow: proposed, "engine-" + road.follow: proposed}
    assert _git(road.origin, "rev-parse", proposed + "^") == road.base
    assert sorted(_git(road.origin, "diff", "--name-only", road.base, proposed).splitlines()) == NAMES
    pointer = json.loads(_git(road.origin, "show", proposed + ":ci/engine-candidate.json"))
    assert (pointer["core_run"], pointer["core_commit"]) == (11, COMMIT)
    said = road.summary.read_text(encoding="utf-8")
    assert road.command(ENGINE, "engine-" + road.follow) in said
    assert f"gh workflow run core-follow.yml -R o/r -f branch={road.follow}" in said
    # Started again: the branch is there, so the commands are said again and nothing is pushed.
    road.summary.unlink()
    assert road.run(road.clone("again", "origin/release/77.x"), "propose") == 0
    assert road.heads() == heads and road.command(ENGINE, "engine-" + road.follow) in road.summary.read_text(encoding="utf-8")


def test_advance_finds_the_commit_after_github_deleted_the_merged_head(tmp_path, monkeypatch, capsys):
    road = Road(tmp_path, monkeypatch)
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 0
    proposed = road.at(road.follow)
    # The pull request into the engine line is merged, and `delete_branch_on_merge` deletes its head.
    merge = road.clone("merge", f"origin/{ENGINE}")
    _git(merge, "merge", "--quiet", "--no-ff", "-m", "Merge pull request #1", f"origin/engine-{road.follow}")
    _git(merge, "push", "--quiet", "origin", f"HEAD:refs/heads/{ENGINE}")
    _git(merge, "push", "--quiet", "origin", "--delete", "engine-" + road.follow)
    assert "engine-" + road.follow not in road.heads()
    road.summary.unlink()
    before = road.heads()
    assert road.run(road.clone("main-checkout", "origin/main"), "advance", "--branch", road.follow) == 0, capsys.readouterr().out
    assert road.heads() == before, "advance pushes nothing"
    assert road.command("release/77.x", road.follow) in road.summary.read_text(encoding="utf-8")
    assert f"{road.follow} is at {proposed}" in capsys.readouterr().out


def _merged(road: Road, into: str, head: str, kind: str, name: str) -> None:
    """The pull request of `head` into `into`, merged the way `kind` says, and its head deleted as `delete_branch_on_merge` does."""
    work = road.clone(name, f"origin/{into}")
    if kind == "merge":
        _git(work, "merge", "--quiet", "--no-ff", "-m", f"Merge {head}", f"origin/{head}")
    else:
        _git(work, "merge", "--quiet", "--squash", f"origin/{head}")
        _git(work, "commit", "--quiet", "-m", f"squash of {head}")
    _git(work, "push", "--quiet", "origin", f"HEAD:refs/heads/{into}")
    _git(work, "push", "--quiet", "origin", "--delete", head)


def _on(road: Road, branch: str, files: dict, subject: str, name: str) -> str:
    """One more commit on a branch of origin."""
    work = road.clone(name, f"origin/{branch}")
    sha = _write(work, files, subject)
    _git(work, "push", "--quiet", "origin", f"HEAD:refs/heads/{branch}")
    return sha


@pytest.mark.parametrize("kind", ["merge", "squash"])
def test_propose_replaces_a_follow_the_engine_line_took_and_the_release_line_did_not(tmp_path, monkeypatch, capsys, kind):
    road = Road(tmp_path, monkeypatch)
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 0
    _merged(road, ENGINE, "engine-" + road.follow, kind, "into-engine")
    # The release line moves (a publication records itself), and a newer core comes out before the follow reached it.
    moved = _on(road, "release/77.x", {"PUBLISHED.json": "{}\n"}, "record 77.12.0 as published", "record")
    newer = "77.93.0"
    monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL, newer: WHEEL})
    engine = road.at(ENGINE)
    assert road.run(road.clone("again", "origin/release/77.x"), "propose") == 0, capsys.readouterr().out
    name = f"follow/core-{newer}-{moved[:8]}"
    head = road.at(name)
    assert road.at("engine-" + name) == head and road.at(ENGINE) == engine and road.at("release/77.x") == moved
    assert _git(road.origin, "rev-parse", head + "^@").split() == [moved, engine]
    assert sorted(_git(road.origin, "diff", "--name-only", moved, head).splitlines()) == NAMES
    _merged(road, ENGINE, "engine-" + name, kind, "into-engine-again")
    assert _git(road.origin, "rev-parse", ENGINE + "^{tree}") == _git(road.origin, "rev-parse", head + "^{tree}")
    road.summary.unlink()
    assert road.run(road.clone("main-checkout", "origin/main"), "advance", "--branch", name) == 0, capsys.readouterr().out
    assert f"--base release/77.x --head {name} " in road.summary.read_text(encoding="utf-8")


@pytest.mark.parametrize("newer", [False, True], ids=["same-core", "newer-core"])
@pytest.mark.parametrize("kind", ["merge", "squash"])
def test_propose_replaces_a_follow_after_an_earlier_one_went_through_both_lines(tmp_path, monkeypatch, capsys, kind, newer):
    road = Road(tmp_path, monkeypatch)
    second, last = "77.93.0", "77.95.0" if newer else "77.93.0"
    runs = {CORE: (11, COMMIT), "77.93.0": (12, "e" * 40), "77.95.0": (13, "f" * 40)}
    monkeypatch.setattr(cf, "core_run_for", lambda pointer, core, files: runs[core])
    # A first follow goes through the two lines.
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 0
    _merged(road, ENGINE, "engine-" + road.follow, kind, "into-engine")
    _merged(road, "release/77.x", road.follow, kind, "into-release")
    # The next one reaches the engine line only, and the release line moves.
    monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL, second: WHEEL})
    taken = f"follow/core-{second}-{road.at('release/77.x')[:8]}"
    assert road.run(road.clone("second", "origin/release/77.x"), "propose") == 0, capsys.readouterr().out
    _merged(road, ENGINE, "engine-" + taken, kind, "into-engine-again")
    moved = _on(road, "release/77.x", {"PUBLISHED.json": "{}\n"}, "record 77.13.0 as published", "record")
    monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL, second: WHEEL, last: WHEEL})
    engine = road.at(ENGINE)
    capsys.readouterr()
    assert road.run(road.clone("third", "origin/release/77.x"), "propose") == 0, capsys.readouterr().out
    name = f"follow/core-{last}-{moved[:8]}"
    head = road.at(name)
    assert road.at("engine-" + name) == head and road.at(ENGINE) == engine and road.at("release/77.x") == moved
    # The engine line is a second parent only when a merge would not keep the tree without it.
    assert _git(road.origin, "rev-parse", head + "^@").split() in ([moved], [moved, engine])
    assert sorted(_git(road.origin, "diff", "--name-only", moved, head).splitlines()) == NAMES
    _merged(road, ENGINE, "engine-" + name, kind, "into-engine-last")
    assert _git(road.origin, "rev-parse", ENGINE + "^{tree}") == _git(road.origin, "rev-parse", head + "^{tree}")
    road.summary.unlink()
    assert road.run(road.clone("main-checkout", "origin/main"), "advance", "--branch", name) == 0, capsys.readouterr().out
    assert f"--base release/77.x --head {name} " in road.summary.read_text(encoding="utf-8")


def test_propose_takes_an_engine_line_whose_tree_the_release_line_had(tmp_path, monkeypatch, capsys):
    # One change brought to the two lines by two commits, and the release line changed the file again: a merge of the two lines
    # conflicts, and the engine line holds nothing of its own.
    road = Road(tmp_path, monkeypatch)
    engine = _on(road, ENGINE, {"src/a.py": "1\n"}, "a fix, squashed into the engine line", "fix-engine")
    _on(road, "release/77.x", {"src/a.py": "1\n"}, "a fix, squashed into the release line", "fix-release")
    moved = _on(road, "release/77.x", {"src/a.py": "2\n"}, "and changed again", "fix-again")
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 0, capsys.readouterr().out
    assert _git(road.origin, "rev-parse", road.at(f"follow/core-{CORE}-{moved[:8]}") + "^@").split() == [moved, engine]


@pytest.mark.parametrize("left", ["a file of the product", "a dependency in its pyproject.toml", "a newer core than the index offers",
                                  "a line of its lock"])
def test_propose_does_not_replace_what_is_more_than_an_earlier_follow(tmp_path, monkeypatch, capsys, left):
    road = Road(tmp_path, monkeypatch)
    newer = "77.93.0"
    if left == "a newer core than the index offers":
        monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL, newer: WHEEL})
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 0
    first = f"follow/core-{newer if left.startswith('a newer') else CORE}-{road.base[:8]}"
    _merged(road, ENGINE, "engine-" + first, "merge", "into-engine")
    _on(road, "release/77.x", {"PUBLISHED.json": "{}\n"}, "record 77.12.0 as published", "record")
    if left == "a file of the product":
        _on(road, ENGINE, {"src/a.py": "x\n"}, "a change the release line lacks", "product")
        monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL, newer: WHEEL})
    elif left == "a dependency in its pyproject.toml":
        # A file the follow writes too: only its content says that the engine line changed more than a follow does.
        text = _git(road.origin, "show", ENGINE + ":pyproject.toml").replace("\n]", '\n    "extra==1.0",\n]') + "\n"
        _on(road, ENGINE, {"pyproject.toml": text}, "a dependency the release line lacks", "product")
        monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL, newer: WHEEL})
    elif left == "a line of its lock":
        # The lock of the follow is what its pyproject.toml compiles to: a line more is a change the release line lacks.
        _on(road, ENGINE, {"ci/py-lock/gate.txt": f"txt {CORE}\nextra==1.0\n"}, "a lock the release line lacks", "product")
        monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL, newer: WHEEL})
    else:
        monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL})
    before = road.heads()
    assert road.run(road.clone("again", "origin/release/77.x"), "propose") == 1
    said = capsys.readouterr().out
    assert "does not keep its tree" in said
    # The refusal says how far back an earlier follow is looked for: further back than that, it reads as a change of the engine line.
    assert "(an earlier follow is looked for in the last 100 states of release/77.x)" in said
    assert road.heads() == before


def test_advance_says_green_once_the_release_line_has_the_follow(tmp_path, monkeypatch, capsys):
    road = Road(tmp_path, monkeypatch)
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 0
    _merged(road, "release/77.x", road.follow, "merge", "into-release")
    assert road.follow not in road.heads()
    road.summary.unlink()
    before = road.heads()
    assert road.run(road.clone("main-checkout", "origin/main"), "advance", "--branch", road.follow) == 0, capsys.readouterr().out
    said = road.summary.read_text(encoding="utf-8")
    assert f"release/77.x pins invisible-core {CORE}" in said and "gh pr create" not in said
    assert road.heads() == before


def test_advance_is_not_green_on_a_branch_that_is_there_while_the_release_line_pins_an_older_core(tmp_path, monkeypatch, capsys):
    # The release line took an earlier follow of the same engine; the newer one is proposed and no round proved it yet.
    road = Road(tmp_path, monkeypatch)
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 0
    _merged(road, "release/77.x", road.follow, "merge", "into-release")
    newer = "77.93.0"
    monkeypatch.setattr(cf, "index_releases", lambda: {CORE: WHEEL, newer: WHEEL})
    monkeypatch.setattr(cf, "core_run_for", lambda pointer, core, files: (12, "d" * 40))  # another core is another run and commit
    assert road.run(road.clone("again", "origin/release/77.x"), "propose") == 0, capsys.readouterr().out
    name = f"follow/core-{newer}-{road.at('release/77.x')[:8]}"
    assert road.at(name)
    monkeypatch.setattr(cf, "signed_run", lambda repo, engine, tree: None)
    road.summary.unlink()
    capsys.readouterr()
    assert road.run(road.clone("main-checkout", "origin/main"), "advance", "--branch", name) == 1
    out = capsys.readouterr().out
    assert f"no green run of tests.yml on {ENGINE} proved the tree of {name}" in out and "nothing left" not in out
    assert not road.summary.exists()


def test_advance_is_red_on_a_branch_that_is_not_there_and_whose_core_the_line_lacks(tmp_path, monkeypatch, capsys):
    road = Road(tmp_path, monkeypatch)
    assert road.run(road.clone("main-checkout", "origin/main"), "advance", "--branch", road.follow) == 1
    assert f"there is no branch {road.follow}" in capsys.readouterr().out
    assert not road.summary.exists()


def test_advance_refuses_a_second_parent_that_is_not_on_the_engine_line(tmp_path, monkeypatch, capsys):
    road = Road(tmp_path, monkeypatch)
    hand = road.clone("hand", "origin/release/77.x")
    _git(hand, "checkout", "--quiet", "-b", "aside", road.base)
    aside = _write(hand, {"src/a.py": "x\n"}, "a commit of no line")
    name = _proposed(road, hand, {})
    joined = _git(hand, "commit-tree", "HEAD^{tree}", "-p", road.base, "-p", aside, "-m", "release 77.13.0")
    _git(hand, "push", "--quiet", "--force", "origin", f"{joined}:refs/heads/{name}")
    assert road.run(road.clone("main-checkout", "origin/main"), "advance", "--branch", name) == 1
    assert f"is not on {ENGINE}" in capsys.readouterr().out
    assert not road.summary.exists()


@pytest.mark.parametrize("line, why", [
    ({"ci/engine-candidate.json": None}, "has no ci/engine-candidate.json"),
    ({"engine": {"only-on-the-engine-line": "x\n"}}, "does not keep its tree"),
])
def test_propose_pushes_nothing_it_could_not_bring_to_the_release_line(tmp_path, monkeypatch, capsys, line, why):
    road = Road(tmp_path, monkeypatch)
    if "engine" in line:
        _git(road.seed, "checkout", "--quiet", ENGINE)
        _write(road.seed, line["engine"], "a change the release line lacks")
        _git(road.seed, "push", "--quiet", "origin", ENGINE)
    else:
        _git(road.seed, "checkout", "--quiet", "release/77.x")
        _git(road.seed, "rm", "--quiet", "ci/engine-candidate.json")
        _git(road.seed, "commit", "--quiet", "-m", "no pointer")
        _git(road.seed, "push", "--quiet", "origin", "release/77.x")
    before = road.heads()
    assert road.run(road.clone("line", "origin/release/77.x"), "propose") == 1
    assert why in capsys.readouterr().out
    assert road.heads() == before


def _proposed(road: Road, work: Path, files: dict, on: str | None = None) -> str:
    """A follow branch written by hand: the follow of the line, with `files` over it."""
    base = on or road.base
    new_pyproject, new_changelog, _ = cf.follow(PYPROJECT, CHANGELOG, CORE, "2026-12-24")
    name = f"follow/core-{CORE}-{base[:8]}"
    _git(work, "checkout", "--quiet", "-B", "by-hand", base)
    _write(work, {"pyproject.toml": new_pyproject, "CHANGELOG.md": new_changelog, "ci/engine-candidate.json": HEAD[2],
                  "ci/py-lock/gate.in": f"in {CORE}\n", "ci/py-lock/gate.txt": f"txt {CORE}\n", **files}, "release 77.13.0")
    _git(work, "push", "--quiet", "origin", f"HEAD:refs/heads/{name}")
    return name


@pytest.mark.parametrize("files, why", [
    ({"src/code.py": "x\n"}, "the follow commit touches"),
    ({"ci/engine-candidate.json": HEAD[2].replace('"run_id": 1,', '"run_id": 2,')}, "more of ci/engine-candidate.json"),
    ({"ci/py-lock/gate.txt": "something else\n"}, "differ from the lock"),
])
def test_advance_refuses_a_branch_that_is_more_than_the_follow(tmp_path, monkeypatch, capsys, files, why):
    road = Road(tmp_path, monkeypatch)
    name = _proposed(road, road.clone("hand", "origin/release/77.x"), files)
    assert road.run(road.clone("main-checkout", "origin/main"), "advance", "--branch", name) == 1
    assert why in capsys.readouterr().out
    assert not road.summary.exists()


def test_advance_refuses_a_line_that_moved_an_unnumbered_row_and_an_unproved_tree(tmp_path, monkeypatch, capsys):
    row = json.dumps([{"test": "tests/test_x.py::test_y", "pr": "oss-invisible/playwright#0"}]) + "\n"
    road = Road(tmp_path, monkeypatch, line_files={"ci/regressions.json": row})
    hand = road.clone("hand", "origin/release/77.x")
    name = _proposed(road, hand, {})
    main = road.clone("main-checkout", "origin/main")
    assert road.run(main, "advance", "--branch", name) == 1
    assert "`#0` for the number" in capsys.readouterr().out

    _git(hand, "checkout", "--quiet", "--detach", road.base)
    numbered = _write(hand, {"ci/regressions.json": "[]\n"}, "the numbers")
    _git(hand, "push", "--quiet", "origin", f"HEAD:refs/heads/release/77.x")
    assert road.run(main, "advance", "--branch", name) == 1
    assert "not one step ahead" in capsys.readouterr().out

    name = _proposed(road, hand, {}, on=numbered)
    monkeypatch.setattr(cf, "signed_run", lambda repo, engine, tree: None)
    assert road.run(main, "advance", "--branch", name) == 1
    out = capsys.readouterr().out
    assert "no green run of tests.yml" in out and road.command(ENGINE, "engine-" + name) in out
    assert not road.summary.exists()


@pytest.mark.parametrize("branch", ["main", "follow/core-77.92.0", "follow/core-77.92.0-12345678/x", "engine-follow/core-77.92.0-12345678",
                                    "follow/core-77.92.0-1234567g", "follow/core-77.92.0-12345678 main"])
def test_advance_takes_only_the_name_propose_writes(tmp_path, monkeypatch, capsys, branch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cf, "git", lambda *args: pytest.fail(f"git {args} ran on a name that was not checked"))
    assert cf.main(["advance", "--branch", branch]) == 1
    assert "is not a branch `propose` writes" in capsys.readouterr().out


# -- the workflow ----------------------------------------------------------------------------------------------------------------------------

def _workflow() -> str:
    return (ROOT / ".github" / "workflows" / "core-follow.yml").read_text(encoding="utf-8").replace("\r\n", "\n")


def test_the_workflow_proposes_or_advances_and_moves_no_line():
    jobs = _workflow().split("\njobs:\n", 1)[1]
    assert re.findall(r"(?m)^  ([a-z-]+):$", jobs) == ["propose", "advance"]
    propose, advance = jobs.split("\n  advance:\n")
    for job, condition, contents in ((propose, "== ''", "write"), (advance, "!= ''", "read")):
        head, steps = job.split("\n    steps:\n", 1)
        assert f"    if: github.ref_name == github.event.repository.default_branch && inputs.branch {condition}\n" in head
        assert re.findall(r"(?m)^      ([a-z-]+): (read|write)$", head) == [("contents", contents), ("actions", "read"), ("attestations", "read")]
        for never in ("git push", "git tag", "gh release", "gh workflow run", "gh pr", "release_line.py", "BRANCH\" ${{"):
            assert never not in steps, never
    assert 'cd "$RUNNER_TEMP/line"\n          python "$GITHUB_WORKSPACE/scripts/core_follow.py" propose' in propose, \
        "the script of the default branch, in a checkout of the line"
    assert "BRANCH: ${{ inputs.branch }}" in advance and 'run: python scripts/core_follow.py advance --branch "$BRANCH"' in advance


def test_it_waits_for_the_core_it_was_told_to_expect():
    text = _workflow()
    triggers = text.split("\njobs:\n", 1)[0]
    assert "\n      expect:\n" in triggers and "\n      branch:\n" in triggers
    assert "schedule:" not in triggers and "cron:" not in triggers, "nothing runs on a date: a person dispatches it, or the publication of a core once it does"
    propose = text.split("\n  propose:\n", 1)[1].split("\n  advance:\n", 1)[0]
    assert propose.index('ci_index_wait.py "invisible-core==$EXPECT"') < propose.index('core_follow.py" propose')
