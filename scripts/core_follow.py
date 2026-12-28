"""A release line follows invisible-core by itself: the pin, the number, a changelog entry, the gate lock and the two fields of the engine pointer
that name the core, nothing else.

No line is pushed: `release/N.x` and `engine/firefox-N` move by a pull request, and these commands write its command.

`propose` runs in core-follow.yml, started by hand from main after a release of the core, in a checkout of the line. When the index has nothing newer of the
line's engine than the pinned core it does nothing. When it has, it takes the run of the core's line (`engine/firefox-N`) that built the very wheel the index
serves, commits the changes (the lock compiled by ci_py_lock.py against the core at its tag) and pushes that one commit under two names:
`engine-follow/core-<version>-<head of the line>`, the head of the pull request into `engine/firefox-N`, where tests.yml proves and signs its tree, and
`follow/core-<version>-<head of the line>`, which `advance` reads and the pull request into the release line carries. GitHub deletes the head of a merged
pull request, so one name would be gone by the time `advance` looks for it.
A line that moved after the engine line took a follow is proposed again: the new commit replaces that follow, and has the tip of the engine line as its
second parent so that the merge keeps its tree. It does so only when the engine line holds nothing else the release line lacks.

`advance` runs from main once that round is green. With the core already pinned by `release/N.x` it says so and is green. Otherwise the follow branch is data
to it: one step ahead of `release/N.x` (a second parent only from the engine line), nothing but what `follow` writes and the lock compiled again, a core proven as above, a tree that a green run of tests.yml on the engine line proved. Then it says how to bring it into `release/N.x`;
that merge starts publish.yml.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_engine_candidate as candidate  # noqa: E402
import ci_py_lock as lock  # noqa: E402
import release_line  # noqa: E402

PYPROJECT = "pyproject.toml"
CHANGELOG = "CHANGELOG.md"
LOCK_IN = "ci/py-lock/gate.in"
LOCK_TXT = "ci/py-lock/gate.txt"
PLAYWRIGHT_PIN = "scripts/playwright_pin.txt"
CORE_PYPROJECT = "https://raw.githubusercontent.com/oss-invisible/core/v{}/pyproject.toml"
POINTER = candidate.POINTER
TOUCHED = [CHANGELOG, POINTER, LOCK_IN, LOCK_TXT, PYPROJECT]
#: The workflow of the core that builds and attests its wheel.
CORE_SIGNER = "oss-invisible/core/.github/workflows/ci.yml"
#: The only name of a follow branch: the core, and the head of the line it was made on.
FOLLOW = re.compile(r"follow/core-([0-9]+)\.([0-9]+)\.([0-9]+)-([0-9a-f]{8})")
PIN = re.compile(r'("invisible[-_]core==)([0-9]+\.[0-9]+\.[0-9]+)(")')
VERSION = re.compile(r'(?m)^(version = ")([0-9]+\.[0-9]+\.[0-9]+)(")')
UNRELEASED = "## [Unreleased]\n"
#: How far back on the release line the state an earlier follow was made on is looked for.
LOOK_BACK = 100


class Refused(Exception):
    """The state needs a person: the step is red."""


def key(version: str) -> tuple:
    return tuple(int(p) for p in version.split("."))


def newest(releases: dict, major: str) -> str | None:
    """The highest X.Y.Z of this engine that has a wheel that is not yanked."""
    found = [v for v, files in releases.items()
             if re.fullmatch(rf"{major}\.[0-9]+\.[0-9]+", v)
             and any(f["filename"].endswith(".whl") and not f.get("yanked") for f in files)]
    return max(found, key=key) if found else None


def pinned(pyproject: str) -> str:
    pins = PIN.findall(pyproject)
    if len(pins) != 1:
        raise Refused(f"{PYPROJECT} has {len(pins)} exact invisible-core pins, one is followed")
    return pins[0][1]


def follow(pyproject: str, changelog: str, core: str, date: str) -> tuple[str, str, str]:
    """(pyproject, changelog, number) after following `core`. Pure."""
    major, part, _ = key(VERSION.search(pyproject).group(2))
    number = f"{major}.{part + 1}.0"
    if UNRELEASED not in changelog:
        raise Refused(f"{CHANGELOG} has no Unreleased section")
    section = f"{UNRELEASED}\n## [{number}] - {date}\n\nRequires invisible-core {core}.\n"
    return (PIN.sub(rf"\g<1>{core}\g<3>", VERSION.sub(rf"\g<1>{number}\g<3>", pyproject, count=1)),
            changelog.replace(UNRELEASED, section, 1), number)


def pointer_after(pointer: str, run_id: int, commit: str) -> str:
    """The pointer of the line with the run of the core's line that built the followed core, and its commit: the two fields that change."""
    data = json.loads(pointer)
    data["core_run"], data["core_commit"] = run_id, commit
    return json.dumps(data, indent=2) + "\n"


def only_the_follow(names: list, line: tuple, head: tuple) -> None:
    """Refuse a commit whose pin, number, changelog entry and pointer are not exactly what `follow` and `pointer_after` write.
    `line` and `head` are (pyproject, changelog, pointer); the lock is compared by `only_the_lock`."""
    if sorted(names) != sorted(TOUCHED):
        raise Refused(f"the follow commit touches {TOUCHED}, and touches {names}")
    old, core = pinned(line[0]), pinned(head[0])
    if key(core) <= key(old) or core.split(".")[0] != old.split(".")[0]:
        raise Refused(f"the pin goes from {old} to {core}: only a newer core of the same engine is followed")
    dated = re.search(rf"{re.escape(UNRELEASED)}\n## \[[0-9.]+\] - (\d{{4}}-\d{{2}}-\d{{2}})\n", head[1])
    if dated is None or follow(line[0], line[1], core, dated.group(1))[:2] != tuple(head[:2]):
        raise Refused("the follow commit differs from the pin, the number and the changelog entry")
    try:
        said = json.loads(head[2])
        expected = pointer_after(line[2], said["core_run"], said["core_commit"])
    except (ValueError, KeyError, TypeError) as exc:
        raise Refused(f"{POINTER} of the follow commit is not the pointer of the line ({exc})") from exc
    if head[2] != expected:
        raise Refused(f"the follow commit changes more of {POINTER} than core_run and core_commit")


def attested(wheel: str, commit: str) -> None:
    """Refuse a wheel that the core's workflow did not build from this commit."""
    done = subprocess.run(["gh", "attestation", "verify", wheel, "--repo", candidate.CORE_REPO, "--signer-workflow", CORE_SIGNER, "--source-digest", commit],
                          capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode:
        raise Refused(f"the wheel of the core has no attestation of {CORE_SIGNER} at {commit}: {done.stderr.strip()}")


def api(path: str) -> dict:
    """The answer of GitHub to `path`, asked through the one door of ci_engine_candidate.py."""
    try:
        return json.loads(candidate._ask(path))
    except (candidate.GhError, TypeError, ValueError) as exc:
        raise Refused(f"GitHub did not answer {path} ({exc})") from exc


def engine_line(core: str) -> str:
    return f"engine/firefox-{core.split('.')[0]}"


def engine_head(branch: str) -> str:
    """The second name of the follow commit: the head of the pull request into the engine line, deleted when it is merged."""
    return f"engine-{branch}"


def proven_core(pointer: str, core: str, files: list) -> None:
    """Refuse a pointer unless its run of the core is green on the core's line of this engine and built this version, byte for byte the wheel the
    index serves (`files`, the index's list of that version), with the attestation of its commit."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "pointer.json"
        path.write_text(pointer, encoding="utf-8", newline="\n")
        try:
            said = candidate.read_pointer(path, "scripts/core_follow.py")
            engine = engine_line(core)
            if said["line"] != engine:
                raise Refused(f"{POINTER} is of the line {said['line']} and invisible-core {core} is of {engine}")
            run = api(f"repos/{candidate.CORE_REPO}/actions/runs/{said['core_run']}")
            asked = {"conclusion": "success", "event": "push", "head_branch": engine}
            found = {k: run.get(k) for k in asked}
            if found != asked or (run.get("head_repository") or {}).get("full_name") != candidate.CORE_REPO:
                raise Refused(f"the run {said['core_run']} of the core is not a green push of {engine}: {found}")
            candidate.cmd_core_wheel(argparse.Namespace(pointer=str(path), dest=folder))
        except candidate.Red as why:
            raise Refused(str(why)) from why
        wheels = sorted(Path(folder).glob("invisible_core-*.whl"))
        if len(wheels) != 1 or not wheels[0].name.startswith(f"invisible_core-{core}-"):
            raise Refused(f"the run {said['core_run']} of the core built {[w.name for w in wheels]}, not invisible-core {core}")
        served = [f["digests"]["sha256"] for f in files if f["filename"] == wheels[0].name and not f.get("yanked")]
        if served != [hashlib.sha256(wheels[0].read_bytes()).hexdigest()]:
            raise Refused(f"the index does not serve the bytes of {wheels[0].name} that the run {said['core_run']} of the core built")
        attested(str(wheels[0]), said["core_commit"])


def core_run_for(pointer: str, core: str, files: list) -> tuple[int, str]:
    """(run, commit) of the newest green run of the core's line that built the wheel the index serves for `core`."""
    engine = engine_line(core)
    runs = api(f"repos/{candidate.CORE_REPO}/actions/workflows/ci.yml/runs?branch={engine}&event=push&status=success&per_page=30")
    refused = []
    for run in runs.get("workflow_runs", []):
        try:
            proven_core(pointer_after(pointer, run["id"], run["head_sha"]), core, files)
        except Refused as why:
            refused.append(f"run {run['id']}: {why}")
            continue
        return run["id"], run["head_sha"]
    raise Refused(f"no run of the core on {engine} is the source of the invisible-core {core} the index serves. "
                  + ("; ".join(refused[:3]) or "It has no green run."))


def signed_run(repo: str, engine: str, tree: str) -> int | None:
    """The green run of tests.yml on the engine line that proved this tree, as publish.yml looks for it, or None."""
    runs = api(f"repos/{repo}/actions/workflows/tests.yml/runs?branch={engine}&event=push&status=success&per_page=30")
    for run in runs.get("workflow_runs", []):
        if api(f"repos/{repo}/git/commits/{run['head_sha']}")["tree"]["sha"] == tree:
            return run["id"]
    return None


def compiled_lock(pyproject: str, core: str, playwright_pin: str, line_in: str) -> tuple[str, str]:
    """(gate.in, gate.txt) of this pyproject on the core at its tag, resolved with the date of the line's lock."""
    try:
        with urllib.request.urlopen(CORE_PYPROJECT.format(core), timeout=60) as reply:
            core_pyproject = reply.read().decode("utf-8")
    except (OSError, ValueError) as exc:
        raise Refused(f"the pyproject.toml of the core at v{core} was not read ({exc})") from exc
    date = lock.read_in(line_in)["meta"]["exclude-newer"]
    in_text = lock.make_in(pyproject, core_pyproject, playwright_pin, date)
    try:
        return in_text, lock.compile_lock(in_text)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise Refused(f"the lock was not compiled ({getattr(exc, 'stderr', None) or exc})") from exc


def only_the_lock(head: tuple, compiled: tuple) -> None:
    if tuple(head) != tuple(compiled):
        raise Refused(f"{LOCK_IN} and {LOCK_TXT} of the follow commit differ from the lock compiled from its pyproject.toml")


def locks(commit: str, line: str) -> tuple[tuple[str, str], tuple[str, str]]:
    """(held, compiled): the lock of a follow commit, and the one of its pyproject.toml compiled with the Playwright pin and the lock date of
    `line`, the state of the release line it was made on. The hashes of the compiled one are those the index gives."""
    pyproject = git("show", f"{commit}:{PYPROJECT}")
    return ((git("show", f"{commit}:{LOCK_IN}"), git("show", f"{commit}:{LOCK_TXT}")),
            compiled_lock(pyproject, pinned(pyproject), git("show", f"{line}:{PLAYWRIGHT_PIN}"), git("show", f"{line}:{LOCK_IN}")))


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode:
        raise Refused(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def followed(commit: str) -> tuple:
    """(pyproject, changelog, pointer) of a commit, as `only_the_follow` reads them."""
    return tuple(git("show", f"{commit}:{path}") for path in (PYPROJECT, CHANGELOG, POINTER))


def is_ancestor(commit: str, of: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", commit, of], capture_output=True, check=False).returncode == 0


def only_an_earlier_follow(tip: str, core: str) -> bool:
    """Whether the tip of the engine line holds nothing of its own: it differs from a state of the release line, the one the commit at HEAD is on
    or an earlier one, only by the follow of a core no newer than `core`, its lock included. That follow never reached the release line and
    this one takes its place."""
    for state in git("rev-list", "--first-parent", f"--max-count={LOOK_BACK}", "HEAD^").split():
        names = git("diff", "--name-only", state, tip).split()
        if sorted(names) != sorted(TOUCHED):
            continue
        theirs = followed(tip)
        try:
            only_the_follow(names, followed(state), theirs)
        except Refused:
            continue
        if key(pinned(theirs[0])) > key(core):
            return False
        held, compiled = locks(tip, state)  # outside the try: a lock that cannot be compiled stops the command and says why
        if held == compiled:
            return True
    return False


def searched(line: str) -> str:
    """What a refusal of `only_an_earlier_follow` adds: the rule reads a bounded part of the release line."""
    return f"(an earlier follow is looked for in the last {LOOK_BACK} states of {line})"


def onto_the_engine_line(engine: str, core: str) -> str | None:
    """None when the follow commit at HEAD, merged into the engine line, keeps its tree. Otherwise the tip of that line, which the commit then
    has as its second parent, so that the merge keeps it: only when the line holds nothing the follow does not replace, that is a tree the
    release line had, or an earlier follow that never reached it. Anything else is refused."""
    git("fetch", "--quiet", "origin", engine)
    tip = git("rev-parse", f"origin/{engine}").strip()
    merged = subprocess.run(["git", "merge-tree", "--write-tree", tip, "HEAD"], capture_output=True, text=True, encoding="utf-8", check=False)
    if not merged.returncode and merged.stdout.split()[0] == git("rev-parse", "HEAD^{tree}").strip():
        return None
    if git("rev-parse", f"{tip}^{{tree}}").strip() not in git("log", "--format=%T", "HEAD").split() and not only_an_earlier_follow(tip, core):
        release = f"release/{core.split('.')[0]}.x"
        raise Refused(f"merged into {engine} the follow commit does not keep its tree: {engine} holds changes the release line lacks "
                      f"{searched(release)}. Bring them into the release line first.")
    return tip


def repository() -> str:
    return os.environ.get("GITHUB_REPOSITORY") or "oss-invisible/playwright"


def pull_request(base: str, branch: str, number: str, core: str) -> str:
    return f'gh pr create -R {repository()} --base {base} --head {branch} --title "release {number}: requires invisible-core {core}" --body ""'


def say(*lines: str) -> None:
    """Print, and write in the summary of the job."""
    text = "\n".join(lines) + "\n"
    print(text, end="")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)


def say_propose(branch: str, number: str, core: str) -> None:
    engine = engine_line(core)
    say(f"{branch} is proposed. Open and merge the pull request into {engine}:", "",
        f"    {pull_request(engine, engine_head(branch), number, core)}", "",
        "and when tests.yml of that push is green:", "",
        f"    gh workflow run core-follow.yml -R {repository()} -f branch={branch}")


def index_releases() -> dict:
    try:
        with urllib.request.urlopen("https://pypi.org/pypi/invisible-core/json", timeout=60) as reply:
            return json.load(reply)["releases"]
    except (OSError, ValueError) as exc:
        raise Refused(f"the index was not read ({exc})") from exc


def cmd_propose(args) -> None:
    pyproject, changelog = read(PYPROJECT), read(CHANGELOG)
    pin = pinned(pyproject)
    releases = index_releases()
    core = newest(releases, pin.split(".")[0])
    if core is None or key(core) <= key(pin):
        print(f"invisible-core {pin} is pinned and the index has nothing newer of its engine")
        return
    branch = f"follow/core-{core}-{git('rev-parse', '--short=8', 'HEAD').strip()}"
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    new_pyproject, new_changelog, number = follow(pyproject, changelog, core, today)
    if git("ls-remote", "--heads", "origin", branch).strip():
        return say_propose(branch, number, core)
    if not Path(POINTER).is_file():
        raise Refused(f"the line has no {POINTER}: without it publish.yml takes the core from the index and the line was never proved on it")
    pointer = read(POINTER)
    run, commit = core_run_for(pointer, core, releases[core])
    in_text, txt = compiled_lock(new_pyproject, core, read(PLAYWRIGHT_PIN), read(LOCK_IN))
    for path, text in ((PYPROJECT, new_pyproject), (CHANGELOG, new_changelog), (POINTER, pointer_after(pointer, run, commit)),
                       (LOCK_IN, in_text), (LOCK_TXT, txt)):
        Path(path).write_text(text, encoding="utf-8", newline="\n")
    git("checkout", "--quiet", "-b", branch)
    subject = f"release {number}: requires invisible-core {core}"
    git("commit", "--quiet", "-m", subject, "--", *TOUCHED)
    second = onto_the_engine_line(engine_line(core), core)
    if second:
        git("update-ref", "HEAD", git("commit-tree", "HEAD^{tree}", "-p", "HEAD^", "-p", second, "-m", subject).strip())
    git("push", "--quiet", "--atomic", "origin", branch, f"{branch}:refs/heads/{engine_head(branch)}")
    say_propose(branch, number, core)


def cmd_advance(args) -> None:
    named = FOLLOW.fullmatch(args.branch)
    if named is None:
        raise Refused(f"{args.branch!r} is not a branch `propose` writes: follow/core-<X.Y.Z>-<8 hexadecimal digits>")
    core, major = ".".join(named.group(1, 2, 3)), named.group(1)
    line, engine = f"release/{major}.x", engine_line(core)
    git("fetch", "--quiet", "origin", line, engine)
    base = git("rev-parse", f"origin/{line}").strip()
    pin = pinned(git("show", f"{base}:{PYPROJECT}"))
    if pin.split(".")[0] == major and key(pin) >= key(core):
        return say(f"{line} pins invisible-core {pin}: {args.branch} has nothing left to bring to it")
    if not git("ls-remote", "--heads", "origin", f"refs/heads/{args.branch}").strip():
        raise Refused(f"there is no branch {args.branch} and {line} pins invisible-core {pin}: propose again")
    git("fetch", "--quiet", "origin", args.branch)
    head = git("rev-parse", f"origin/{args.branch}").strip()
    print(f"{args.branch} is at {head}, {line} is at {base}")
    parents = git("rev-parse", f"{head}^@").split()
    if parents[:1] != [base] or len(parents) > 2 or not base.startswith(named.group(4)):
        raise Refused(f"the commit is not one step ahead of {line}: the line moved, propose again")
    if len(parents) == 2 and not is_ancestor(parents[1], f"origin/{engine}"):
        raise Refused(f"the second parent of the follow commit, {parents[1]}, is not on {engine}")

    proposed = followed(head)
    only_the_follow(git("diff", "--name-only", base, head).split(), followed(base), proposed)
    if pinned(proposed[0]) != core:
        raise Refused(f"{args.branch} names invisible-core {core} and pins {pinned(proposed[0])}")
    only_the_lock(*locks(head, base))
    release_line.refuse_unnumbered_rows(git("show", f"{head}:ci/regressions.json"))
    proven_core(proposed[2], core, index_releases().get(core, []))
    number = VERSION.search(proposed[0]).group(2)
    run = signed_run(repository(), engine, git("rev-parse", f"{head}^{{tree}}").strip())
    if run is None:
        into_engine = pull_request(engine, engine_head(args.branch), number, core)
        raise Refused(f"no green run of tests.yml on {engine} proved the tree of {args.branch}. Open and merge `{into_engine}`, "
                      "wait for the round of that push, then run this again")
    say(f"tests.yml run {run} on {engine} proved the tree of {head}. Open and merge the pull request into {line}; the merge starts publish.yml:", "",
        f"    {pull_request(line, args.branch, number, core)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("propose")
    advance = sub.add_parser("advance")
    advance.add_argument("--branch", required=True)
    args = ap.parse_args(argv)
    try:
        (cmd_propose if args.cmd == "propose" else cmd_advance)(args)
    except (Refused, release_line.Refused) as why:
        print(f"::error::{why}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
