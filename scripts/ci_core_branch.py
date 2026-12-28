"""The core a branch round tries when the version this repository pins is not on the package index.

`core-on-index.yml` answers "is the pinned `invisible_core==N` on the index?". On a branch round (any round but a push to main) a
pin that the index does not have yet is not red: the core is built from the branch of oss-invisible/core that goes with this
one, and the unit suite and the checks that install this package run against that wheel. Two commands, both run by the job
`from-branch` of core-on-index.yml:

    ci_core_branch.py resolve --event NAME --ref-name NAME [--head-ref NAME] [--body-file PATH] [--pin VERSION] [--line-file PATH]
        The core branch and its commit, in this order: the one a pull request declares; the TWIN, the branch of the core with the
        same name as this one (on a push or a manual run `--ref-name`, on a pull request its head branch, `--head-ref`); the
        core LINE of the release, the branch the line file (ci/core-line) names; none of them is red. A pull request declares with
        ONE line, `core-ref: <branch>`. The grammar and the checks are those of the `wrapper-ref:` line of the core's own job
        (scripts/wrapper_on_this_core.py of the core): the line starts with `core-ref:` (nothing before it, lower case),
        ONE space, then the branch and nothing else (a trailing CR is ignored); the branch is made of letters, digits and
        `. _ - /`, does not start with `-`, `.` or `/`, does not end with `/`, `.` or `.lock`, and has no `..` and no `//`.
        A line that starts with `core-ref` and optional blanks and `:` in any case but does not fit is an ERROR, not an
        ignored line; so are two such lines. A declared branch and the line must exist in the core's repository: one that does
        not is red, and the message names it. The branch may also have been merged by a pull request of that repository (merging
        deletes the branch; the commit that was merged is then the last head of that pull request). Where a core line stands in,
        that head is taken only when the base of the pull request is the line AND the line holds the commit: a branch name used
        again would otherwise bring back an old core, and the line is taken instead. The line file has comments (`#`)
        and exactly one branch name; no file is no line. On a release branch of this repository (main, release/<N>.x, engine/firefox-<N>, or a pull
        request or queue run that writes one of them) the line is a release line of the core, release/<N>.x with the number the branch names
        (`release_line_problem`, asked by the unit suite): the line of a work branch serves that work and goes before it lands there.
        The commit is asked once, here, and the job checks out that sha: a branch that moves in the
        middle of the round is not read twice. Writes `branch` and `sha` to $GITHUB_OUTPUT.
        A run of the merge queue (`--event merge_group`) is judged as the pull request its entry tries, by the same rule: its head
        branch and body are not in the event, so they are asked of GitHub's API by the number in the name of the entry's branch,
        `gh-readonly-queue/<base>/pr-<number>-<sha>`. A branch of any other shape, or no answer, is red.

    ci_core_branch.py check-wheel --dir DIR --pin VERSION --branch NAME --sha SHA
        The wheel the build left in DIR: exactly one `invisible_core-*.whl`, pure Python (`py3-none-any`: one wheel serves
        both systems the unit suite runs on), and its version EXACTLY the pin. Another version is red, with the core branch, its
        sha, the version it built and the pin in the message: the branch is not the core this repository is made for.

Nothing here is read by a release: publish.yml asks the index itself and does not call this.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.request

CORE_REPO_URL = "https://github.com/oss-invisible/core"
#: The pull requests of the core whose head branch is one of that repository (never a fork's), closed ones only.
CORE_CLOSED_PULLS_URL = "https://api.github.com/repos/oss-invisible/core/pulls?state=closed&per_page=100&head=oss-invisible:"
#: GitHub's comparison of a commit with a branch: `status` says whether the branch holds the commit.
CORE_COMPARE_URL = "https://api.github.com/repos/oss-invisible/core/compare/"
#: A pull request of THIS repository (a queue run asks for the one its entry tries).
WRAPPER_PULL_URL = "https://api.github.com/repos/oss-invisible/playwright/pulls/"

#: One question to the core's repository is asked up to LS_REMOTE_ATTEMPTS times, each bounded by LS_REMOTE_TIMEOUT_SECONDS; an
#: exit 0 is an answer (an empty one too: the branch does not exist), and a call that gave none is red, never "no such branch".
LS_REMOTE_ATTEMPTS = 3
LS_REMOTE_TIMEOUT_SECONDS = 30

_DECLARATION = re.compile(r"^core-ref[ \t]*:", re.IGNORECASE)
_DECLARATION_OK = re.compile(r"^core-ref: ([A-Za-z0-9._/-]+)$")
_NAME_OK = re.compile(r"[A-Za-z0-9._/-]+")
_SHA40 = re.compile(r"[0-9a-f]{40}")
#: A release branch of this repository other than main: it names the number of the engine. A trial of the engine (`-prova`) is not one.
_RELEASE_BRANCH = re.compile(r"(?:release/(?P<core>[0-9]+)\.x|engine/firefox-(?P<engine>[0-9]+))")
#: The branch a queue entry goes into, in the name of its own branch.
_QUEUE_BASE = re.compile(r"gh-readonly-queue/(?P<base>.+)/pr-[0-9]+-[0-9a-f]{40}")
#: GitHub names the branch of a queue entry after the pull request it tries.
_QUEUE_REF = re.compile(r"gh-readonly-queue/.+/pr-(?P<number>[0-9]+)-[0-9a-f]{40}")
_WHEEL = re.compile(r"^(?P<name>[A-Za-z0-9_.]+)-(?P<version>[^-]+)-(?P<tag>[^-]+-[^-]+-[^-]+)\.whl$")


class CoreBranchError(Exception):
    """The core branch of this round cannot be chosen, found or used."""


def declared_core_refs(body: str) -> list[str]:
    """The lines of ``body`` that try to declare a core ref (right or wrong), CR cut."""
    return [line.rstrip("\r") for line in (body or "").split("\n") if _DECLARATION.match(line)]


def _branch_name_problem(name: str) -> str | None:
    if not name or not _NAME_OK.fullmatch(name):
        return "it is made of letters, digits and . _ - / and nothing else"
    if name[0] in "-./" or name[-1] in "/." or name.endswith(".lock") or ".." in name or "//" in name:
        return "it is not a valid branch name (no leading `-`, `.` or `/`, no trailing `/` or `.` or `.lock`, no `..`, no `//`)"
    return None


def _ls_remote_heads(branch: str) -> str:
    """What `git ls-remote --heads` of the core's repository says about ``branch``."""
    cmd = ["git", "ls-remote", "--heads", CORE_REPO_URL, f"refs/heads/{branch}"]
    failed = []
    for attempt in range(1, LS_REMOTE_ATTEMPTS + 1):
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=LS_REMOTE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            failed.append(f"attempt {attempt}: did not answer within {LS_REMOTE_TIMEOUT_SECONDS} s")
            continue
        if done.returncode == 0:
            return done.stdout
        failed.append(f"attempt {attempt}: git ls-remote exit {done.returncode}: {done.stderr.strip()}")
    raise CoreBranchError(f"blocked: cannot ask {CORE_REPO_URL} for its branches (refs/heads/{branch}): no answer in "
                          f"{LS_REMOTE_ATTEMPTS} attempts ({'; '.join(failed)}). The core of this round is not known, and no job "
                          "runs on a guess")


def _ask_api(url: str, unanswered: str) -> str:
    """The body GitHub's API gives for ``url``; no answer in LS_REMOTE_ATTEMPTS attempts is red, with ``unanswered``."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ci-core-branch"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    request = urllib.request.Request(url, headers=headers)
    failed = []
    for attempt in range(1, LS_REMOTE_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=LS_REMOTE_TIMEOUT_SECONDS) as answer:
                return answer.read().decode("utf-8")
        except (urllib.error.URLError, OSError) as exc:
            failed.append(f"attempt {attempt}: {exc}")
    raise CoreBranchError(f"blocked: {unanswered}: no answer in {LS_REMOTE_ATTEMPTS} attempts ({'; '.join(failed)})")


def _closed_pulls(branch: str) -> str:
    """What GitHub says about the closed pull requests of the core whose head is ``branch``."""
    return _ask_api(CORE_CLOSED_PULLS_URL + branch, f"`{branch}` is not a branch of the core, and its merged pull requests cannot be asked")


def _pull(number: int) -> str:
    """What GitHub says about the pull request ``number`` of this repository."""
    return _ask_api(WRAPPER_PULL_URL + str(number), f"pull request #{number}, the one this queue entry tries, cannot be asked")


def queued_pull_request(ref_name: str, ask=None) -> tuple[str, str]:
    """(head branch, body) of the pull request the queue entry of the branch ``ref_name`` tries. Raises ``CoreBranchError``."""
    found = _QUEUE_REF.fullmatch(ref_name or "")
    if not found:
        raise CoreBranchError(f"the branch of this queue run, {ref_name!r}, is not `gh-readonly-queue/<base>/pr-<number>-<sha>`: the "
                              "pull request it tries is not known")
    number = int(found.group("number"))
    text = (ask or _pull)(number)
    try:
        answer = json.loads(text)
        head, body = answer["head"]["ref"], answer["body"] or ""
    except (ValueError, TypeError, KeyError) as exc:
        raise CoreBranchError(f"the answer about pull request #{number} cannot be read: {exc!r}") from None
    if not isinstance(head, str) or not isinstance(body, str):
        raise CoreBranchError(f"the answer about pull request #{number} has no head branch and body of text")
    return head, body


def _in_line(sha: str, line: str) -> bool:
    """Whether the branch ``line`` of the core holds the commit ``sha``: compared with it, the line is ahead or identical."""
    text = _ask_api(f"{CORE_COMPARE_URL}{sha}...{line}?per_page=1", f"whether `{line}` of the core holds {sha} cannot be asked")
    try:
        status = json.loads(text)["status"]
    except (ValueError, TypeError, KeyError) as exc:
        raise CoreBranchError(f"the comparison of {sha} with `{line}` of the core cannot be read: {exc!r}") from None
    return status in ("ahead", "identical")


def _merged_head(text: str) -> tuple[int, str, str] | None:
    """(number, head sha, base branch) of the pull request merged last among those of ``text``, or None: a closed one that was not merged
    is not the core anyone meant."""
    try:
        merged = [(p["merged_at"], p["number"], p["head"]["sha"], p["base"]["ref"]) for p in json.loads(text) if p.get("merged_at")]
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise CoreBranchError(f"the answer about the pull requests of the core cannot be read: {exc!r}") from None
    if not merged:
        return None
    _, number, sha, base = max(merged)
    if not _SHA40.fullmatch(str(sha)):
        raise CoreBranchError(f"the head {sha!r} of pull request #{number} of the core is not 40 lower-case hex characters")
    return number, sha, base


def _listed(text: str, branch: str) -> bool:
    return any(row.partition("\t")[2].strip() == f"refs/heads/{branch}" for row in (text or "").splitlines())


def _head_sha(text: str, branch: str, pin: str | None) -> str:
    """The commit of ``branch`` in the output ``text`` of `git ls-remote --heads`: the line whose ref is EXACTLY
    `refs/heads/<branch>`, once, with a sha of 40 lower-case hex characters."""
    shas = []
    for row in (text or "").splitlines():
        sha, _, ref = row.partition("\t")
        if row.strip() and ref.strip() == f"refs/heads/{branch}":
            shas.append(sha.strip())
    if not shas:
        needs = f"invisible_core=={pin} is not on the index, so" if pin else "so"
        raise CoreBranchError(f"the core has no branch `{branch}` (looked for refs/heads/{branch} in {CORE_REPO_URL}), "
                              f"{needs} this round has no core to run against. Push that branch of the core, declare "
                              "another with one line of the pull request's body, `core-ref: <branch>`, or name the core line of the "
                              "release in ci/core-line")
    if len(shas) > 1:
        raise CoreBranchError(f"{CORE_REPO_URL} answered {len(shas)} lines for refs/heads/{branch}, one is expected: " + " | ".join(shas))
    if not _SHA40.fullmatch(shas[0]):
        raise CoreBranchError(f"the commit {shas[0]!r} that {CORE_REPO_URL} gives for refs/heads/{branch} is not 40 lower-case hex characters")
    return shas[0]


def choose_core_branch(event: str, ref_name: str, head_ref: str | None = None, body: str | None = None) -> tuple[str, str]:
    """(branch, why): the branch of the core this round builds. Raises ``CoreBranchError``."""
    if event == "pull_request":
        lines = declared_core_refs(body or "")
        if len(lines) > 1:
            raise CoreBranchError(f"the body of the pull request has {len(lines)} `core-ref:` lines, one is allowed: "
                                  + " | ".join(repr(x) for x in lines))
        if lines:
            m = _DECLARATION_OK.match(lines[0])
            if not m:
                raise CoreBranchError(f"malformed line {lines[0]!r}: it is `core-ref: <branch>`, one space, the branch made of "
                                      "letters, digits and . _ - / and nothing else")
            problem = _branch_name_problem(m.group(1))
            if problem:
                raise CoreBranchError(f"malformed line {lines[0]!r}: {problem}")
            return m.group(1), f"declared by the pull request (`core-ref: {m.group(1)}`)"
        problem = _branch_name_problem(head_ref or "")
        if problem:
            raise CoreBranchError(f"the head branch of the pull request, {head_ref!r}, cannot name a core branch: {problem}")
        return head_ref, "the branch of the same name as the head branch of the pull request"
    if event in ("push", "workflow_dispatch"):
        if ref_name == "main":
            raise CoreBranchError("a push to main is not a branch round: the core this repository pins must be on the index there")
        problem = _branch_name_problem(ref_name)
        if problem:
            raise CoreBranchError(f"the branch {ref_name!r} cannot name a core branch: {problem}")
        return ref_name, "the branch of the same name as this one"
    raise CoreBranchError(f"event `{event}` is not one the core of a branch round is chosen for here (a push, a manual run, a pull request; "
                          "`resolve` turns a queue run into its pull request)")


def read_core_line(path) -> str | None:
    """The branch the line file names, None when there is no file. A file that does not hold exactly one branch name is red."""
    path = pathlib.Path(path)
    if not path.is_file():
        return None
    names = [x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip() and not x.strip().startswith("#")]
    if len(names) != 1:
        raise CoreBranchError(f"the core line file {path.as_posix()} holds {len(names)} lines that are not comments, one is expected: {names}")
    problem = _branch_name_problem(names[0])
    if problem or names[0] == "main":
        raise CoreBranchError(f"the core line file {path.as_posix()} names {names[0]!r}: " + (problem or "a line is not main"))
    return names[0]


def release_line_problem(line: str | None, repository: str, ref_name: str, base_ref: str) -> str | None:
    """Why ``line``, the branch the line file names, cannot stand on the branch this round writes, or None. The round is named by the
    repository, the ref and the base of its run, all given by the caller: the branch is the base of a pull request, the base in the name
    of a queue entry, else the ref itself. Nothing is said of another repository (the core runs this suite on a tree of this one, on a
    branch of its own)."""
    if line is None or repository != "oss-invisible/playwright":
        return None
    queued = _QUEUE_BASE.fullmatch(ref_name)
    target = base_ref or (queued.group("base") if queued else ref_name)
    release = _RELEASE_BRANCH.fullmatch(target)
    if target != "main" and not release:
        return None
    number = release.group("core") or release.group("engine") if release else None
    if re.fullmatch(rf"release/{number or '[0-9]+'}\.x", line):
        return None
    wanted = f"release/{number}.x" if number else "release/<N>.x"
    return (f"ci/core-line names `{line}` and this round writes `{target}`, a release branch: the line there is {wanted} "
            f"(a release line of the core, release/<N>.x). The line of a work branch goes before it lands")


def resolve(event: str, ref_name: str, head_ref: str | None, body: str | None, pin: str | None, ls_remote=None,
            closed_pulls=None, line_file=None, in_line=None, pull=None) -> tuple[str, str, str]:
    """(branch, sha, why). ``pull(number)`` returns the text of GitHub's answer about a pull request of this repository (a
    queue run only), ``ls_remote(branch)`` returns the text of `git ls-remote --heads`, ``closed_pulls(branch)`` the
    answer of GitHub about the closed pull requests with that head, ``in_line(sha, line)`` whether the core line holds a
    commit (all injected by the tests; no question about pull requests without the second). A branch that is gone because it
    was merged is taken before the core line, and where the line stands in only if it was merged into the line, which holds it."""
    ask = ls_remote or _ls_remote_heads
    if event == "merge_group":
        head_ref, body = queued_pull_request(ref_name, pull)
        event = "pull_request"
    branch, why = choose_core_branch(event, ref_name, head_ref, body)
    text = ask(branch)
    there = _listed(text, branch)
    declared = event == "pull_request" and declared_core_refs(body or "")
    line = None if declared or there or line_file is None else read_core_line(line_file)
    if closed_pulls and not there:
        found = _merged_head(closed_pulls(branch))
        if found:
            number, sha, base = found
            if line is None or (base == line and (in_line or _in_line)(sha, line)):
                return branch, sha, f"{why}; the branch is gone, this is the head of pull request #{number} of the core, merged"
    if line:
        branch, why = line, f"the core line of the release (the core has no branch `{branch}`)"
        text = ask(branch)
    return branch, _head_sha(text, branch, pin), why


def check_wheel(directory, pin: str, branch: str, sha: str) -> str:
    """The path of the one wheel of ``directory`` when it is pure Python and of exactly the pin. Raises ``CoreBranchError``."""
    wheels = sorted(pathlib.Path(directory).glob("invisible_core-*.whl"))
    if len(wheels) != 1:
        raise CoreBranchError(f"the build of the core branch `{branch}` ({sha}) left {len(wheels)} wheel(s) named invisible_core-*.whl "
                              f"in {directory}, one is expected: {[w.name for w in wheels]}")
    m = _WHEEL.match(wheels[0].name)
    if not m:
        raise CoreBranchError(f"the wheel {wheels[0].name!r} of the core branch `{branch}` ({sha}) has no name this check can read")
    if m.group("tag") != "py3-none-any":
        raise CoreBranchError(f"the wheel {wheels[0].name!r} of the core branch `{branch}` ({sha}) is not pure Python (tag "
                              f"{m.group('tag')}): this build is made on one system and the suite installs it on two, so a wheel for "
                              "each system must be built")
    if pin and m.group("version") != pin:
        raise CoreBranchError(f"the core branch `{branch}` at {sha} builds invisible_core {m.group('version')}, and this repository pins "
                              f"invisible_core=={pin}, which is not on the index. The pin must name the version of the core branch it "
                              "goes with (python scripts/sync_core_pin.py), or the branch must build the pinned version")
    return str(wheels[0])


def _out(path_var: str, text: str) -> None:
    path = os.environ.get(path_var)
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def _fail(message: str) -> int:
    print(f"::error title=core of the branch::{message}")
    _out("GITHUB_STEP_SUMMARY", f"### CI stopped: the core of this branch round cannot be used\n\n{message}\n")
    return 1


def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("resolve")
    one.add_argument("--event", required=True)
    one.add_argument("--ref-name", required=True)
    one.add_argument("--head-ref", default="")
    one.add_argument("--body-file")
    one.add_argument("--pin")
    one.add_argument("--line-file")
    two = sub.add_parser("check-wheel")
    two.add_argument("--dir", required=True)
    two.add_argument("--pin")  # none for a commit of the core asked by hand: its version is whatever that commit builds
    two.add_argument("--branch", required=True)
    two.add_argument("--sha", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "resolve":
            body = pathlib.Path(args.body_file).read_text(encoding="utf-8") if args.body_file else ""
            branch, sha, why = resolve(args.event, args.ref_name, args.head_ref, body, args.pin, closed_pulls=_closed_pulls,
                                       line_file=args.line_file)
            print(f"core branch `{branch}` at {sha}: {why}")
            _out("GITHUB_OUTPUT", f"branch={branch}\nsha={sha}")
            _out("GITHUB_STEP_SUMMARY", f"invisible_core=={args.pin} is not on the index: this round builds the core branch `{branch}` "
                                        f"({sha}), {why}.\n")
        else:
            wheel = check_wheel(args.dir, args.pin, args.branch, args.sha)
            print(f"{pathlib.Path(wheel).name}: the core branch `{args.branch}` at {args.sha} builds exactly the pin {args.pin}")
    except CoreBranchError as exc:
        return _fail(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
