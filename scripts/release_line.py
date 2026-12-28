"""The two steps of a release of a line that nobody takes by hand: cut the tag, write the ledger.

`decide` runs in release-line.yml after the rounds of a push to `release/N.x` are green. It answers whether that commit
asks for a release, and the workflow then creates the tag and starts publish.yml on it. A commit asks for one when its
version is not in PUBLISHED.json and CHANGELOG.md has its dated section: the release pull request writes both. The
invisible-core it pins must be on the index, so that a release asked before its core is red and not silent. publish.yml
judges the gates as for any tag.

`asks` runs in release-pr.yml: whether the tree of a pull request asks for a release.

`ledger` runs in publish.yml after the upload. It names the branch the ledger entry goes to (the line the tag was cut
from, or the default branch), makes the commit on the head of that branch and refuses a commit that touches anything
but PUBLISHED.json and the date `record` sets in CHANGELOG.md.

`covered` runs in the build job of tests.yml, on the round of a line: the ledger of the line records every version the
index serves. publish.yml refuses the same gap, when the browser of the release is already public.

`released` runs first in publish.yml. It names the commit that is released: HEAD without the commits an earlier publication
wrote on top of it (the ledger entry and the published set), as commits of the line or as the merge of their pull request.
Their trees were never proved, so a run by hand after the upload judges and tags the commit under them.

Each writes `key=value` lines to $GITHUB_OUTPUT when it is set, and print them.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

LEDGER = "PUBLISHED.json"
REGISTRY = "ci/regressions.json"
CHANGELOG = "CHANGELOG.md"
#: How many times `covered` asks the index, and the seconds between two questions.
TRIES = 4
PAUSE = 15
#: What to do when a version already has its tag and did not reach the index.
RAISE = "If its publish.yml run was red, raise the number: a tagged version is never reused."


class Refused(Exception):
    """The state needs a person: the step is red."""


def decide(*, branch: str, sha: str, version: str, published: set, dated: bool, pin_on_index: bool, tag_commit: str | None,
           tag_is_ancestor: bool) -> tuple[bool, str]:
    """(cut, why). Pure: every fact is an argument."""
    major = version.split(".")[0]
    if branch != f"release/{major}.x":
        raise Refused(f"the tree says {version} and the branch is {branch}: a line releases its own number only")
    if version in published:
        return False, f"{version} is in {LEDGER}: nothing to release"
    if not dated:
        return False, f"{CHANGELOG} has no dated section for {version}: no release is asked"
    if tag_commit not in (None, sha):
        if tag_is_ancestor:
            return False, f"the tag v{version} was cut at {tag_commit}, before this commit: its publish.yml run answers for it. {RAISE}"
        raise Refused(f"the tag v{version} is on {tag_commit}, which is not in this line, and {version} is not in {LEDGER}. {RAISE}")
    if not pin_on_index:
        raise Refused(f"{version} is asked and the invisible-core it pins is not on the index: publish the core first")
    return True, f"{version} is not published and its section is dated"


def ledger_branch(*, version: str, default: str, on_default: bool, on_line: bool) -> str:
    """The branch that takes the ledger entry of a version published from a commit."""
    line = f"release/{version.split('.')[0]}.x"
    return line if on_line and not on_default else default


def only_the_record(names: list) -> None:
    """Refuse a commit that is not the ledger entry, with or without the date in the changelog."""
    if LEDGER not in names or set(names) - {LEDGER, CHANGELOG}:
        raise Refused(f"the record commit may touch {LEDGER} and {CHANGELOG} only, and touches {names}")


def git(*args: str, check: bool = True) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if check and done.returncode:
        raise Refused(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout.strip() if done.returncode == 0 else ""


def is_ancestor(commit: str, of: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", commit, of], check=False).returncode == 0


def published_versions(text: str) -> set:
    return {e["version"] for e in json.loads(text)["released"]}


def tree_version() -> str:
    return re.search(r'^version = "([^"]+)"', Path("pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)


def has_dated_section(changelog: str, version: str) -> bool:
    return re.search(rf"^## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}\s*$", changelog, re.M) is not None


def pinned_core() -> str:
    pin = re.search(r"invisible[-_]core==([0-9]+\.[0-9]+\.[0-9]+)", Path("pyproject.toml").read_text(encoding="utf-8"))
    if pin is None:
        raise Refused("pyproject.toml has no exact invisible-core== pin")
    return pin.group(1)


def on_index(package: str, version: str) -> bool:
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{package}/{version}/json", timeout=60):
            return True
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        raise Refused(f"the index answered {exc.code} for {package} {version}") from exc
    except OSError as exc:
        raise Refused(f"the index was not read ({exc})") from exc


def index_versions(package: str) -> set:
    """Every version the index serves for `package`. Only a list of releases is an answer: an index that was not read is
    a refusal, never an empty index."""
    said = ""
    for attempt in range(TRIES):
        if attempt:
            time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(f"https://pypi.org/pypi/{package}/json", timeout=60) as reply:
                releases = json.load(reply).get("releases")
        except (OSError, ValueError) as exc:
            said = str(exc)
            continue
        if releases:
            return set(releases)
        said = "no releases in the answer"
    raise Refused(f"the releases of {package} were not read from the index after {TRIES} tries ({said})")


def cmd_covered(args) -> None:
    package = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]
    missing = sorted(index_versions(package) - published_versions(Path(LEDGER).read_text(encoding="utf-8")))
    if missing:
        raise Refused(f"the index serves {package} {', '.join(missing)} and {LEDGER} does not record it: publish.yml would refuse "
                      "this line after the browser of its release is public. Merge into the line the branch that holds the record "
                      "(release/N.x or main).")
    print(f"{LEDGER} records every version of {package} that the index serves")


def refuse_unnumbered_rows(text: str) -> None:
    """Refuse a release while a row of the register has `#0` where the number of its pull request goes."""
    rows = [row["test"] for row in json.loads(text)
            if any(str(ref).endswith("#0") for ref in (row.get("pr"), (row.get("replaced") or {}).get("pr")))]
    if rows:
        raise Refused(f"{len(rows)} rows of {REGISTRY} have `#0` for the number of their pull request, the first {rows[0]}: "
                      "write the numbers in the release pull request before the release")


def answer(**values: str) -> None:
    text = "".join(f"{k}={v}\n" for k, v in values.items())
    print(text, end="")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(text)


#: The commits publish.yml writes after an upload: the subject each one has and the only files it may touch.
REGISTER_COMMITS = (
    (r"record [0-9]+(\.[0-9]+)+ as published", {LEDGER, CHANGELOG}),
    (r"ci: the published set after [0-9]+(\.[0-9]+)+", {"ci/py-lock/published.txt"}),
)


def is_register_commit(sha: str) -> bool:
    subject = git("log", "-1", "--format=%s", sha)
    allowed = next((files for pattern, files in REGISTER_COMMITS if re.fullmatch(pattern, subject)), None)
    return allowed is not None and set(git("diff", "--name-only", f"{sha}^", sha).splitlines()) <= allowed


def is_register_merge(sha: str) -> bool:
    """The merge of the pull request of a publication: two parents, only register commits on the merged side, and only their files changed."""
    parents = git("rev-list", "--parents", "-n", "1", sha).split()[1:]
    if len(parents) != 2:
        return False
    merged = git("rev-list", f"{parents[0]}..{parents[1]}").split()
    files = set().union(*(files for _, files in REGISTER_COMMITS))
    return (bool(merged) and all(is_register_commit(commit) for commit in merged)
            and set(git("diff", "--name-only", parents[0], sha).splitlines()) <= files)


def released_commit(head: str) -> str:
    """`head` without the register commits, or their merged pull requests, on top of it. A commit with one of their subjects and
    any other file stays."""
    sha = git("rev-parse", head)
    while is_register_commit(sha) or is_register_merge(sha):
        sha = git("rev-parse", f"{sha}^")
    return sha


def cmd_released(args) -> None:
    answer(sha=released_commit("HEAD"))


def cmd_decide(args) -> None:
    version = tree_version()
    tag = f"v{version}"
    commit = git("rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}", check=False) or None
    published = published_versions(Path(LEDGER).read_text(encoding="utf-8"))
    asked = version not in published and has_dated_section(Path(CHANGELOG).read_text(encoding="utf-8"), version)
    cut, why = decide(branch=args.branch, sha=args.sha, version=version, published=published, dated=asked,
                      pin_on_index=asked and on_index("invisible-core", pinned_core()), tag_commit=commit,
                      tag_is_ancestor=bool(commit) and is_ancestor(commit, args.sha))
    if cut:
        refuse_unnumbered_rows(Path(REGISTRY).read_text(encoding="utf-8"))
    print(why)
    answer(tag=tag if cut else "")


def cmd_asks(args) -> None:
    """Does this tree ask for a release? The pull request that raises the number runs the checks of the built package."""
    version = tree_version()
    asked = (version not in published_versions(Path(LEDGER).read_text(encoding="utf-8"))
             and has_dated_section(Path(CHANGELOG).read_text(encoding="utf-8"), version))
    if asked and not on_index("invisible-core", pinned_core()):
        raise Refused(f"{version} is asked and the invisible-core it pins is not on the index: publish the core first")
    print(f"{version}: a release is {'asked' if asked else 'not asked'}")
    answer(asks="yes" if asked else "no", version=version)


def cmd_ledger(args) -> None:
    # the entry the run added, not the last one: the ledger is sorted by number and a line is older than main
    added = sorted(published_versions(Path(LEDGER).read_text(encoding="utf-8")) - published_versions(git("show", f"HEAD:{LEDGER}")))
    if not added:
        print("no ledger change to commit")
        answer(branch="", version="")
        return
    if len(added) != 1:
        raise Refused(f"one publication records one version, and the ledger gained {added}")
    entry = added[0]
    touched = [p for p in (LEDGER, CHANGELOG) if git("status", "--porcelain", "--", p)]
    git("fetch", "--quiet", "origin", args.default)
    line = f"release/{entry.split('.')[0]}.x"
    has_line = bool(git("ls-remote", "--heads", "origin", line))
    if has_line:
        git("fetch", "--quiet", "origin", line)
    branch = ledger_branch(version=entry, default=args.default, on_default=is_ancestor("HEAD", f"origin/{args.default}"),
                           on_line=has_line and is_ancestor("HEAD", f"origin/{line}"))
    if branch != args.default:
        # the line may have moved since the tag: the entry goes on its head
        git("stash", "push", "--quiet", "--", *touched)
        git("checkout", "--quiet", "--detach", f"origin/{branch}")
        git("stash", "pop", "--quiet")
    git("add", "--", *touched)
    only_the_record(git("diff", "--cached", "--name-only").splitlines())
    git("commit", "--quiet", "-m", f"record {entry} as published")
    answer(branch=branch, version=entry)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("decide")
    d.add_argument("--branch", required=True)
    d.add_argument("--sha", required=True)
    sub.add_parser("asks")
    sub.add_parser("released")
    sub.add_parser("covered")
    ledger = sub.add_parser("ledger")
    ledger.add_argument("--default", required=True)
    args = ap.parse_args(argv)
    try:
        {"decide": cmd_decide, "asks": cmd_asks, "released": cmd_released, "ledger": cmd_ledger,
         "covered": cmd_covered}[args.cmd](args)
    except Refused as why:
        print(f"::error::{why}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
