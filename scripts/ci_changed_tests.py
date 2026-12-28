"""The test files this change touches, printed one per line, for the job that runs them first (`changed-tests` in .github/workflows/tests.yml).

That job is an early answer, not the verdict: the same files run again in the suites they belong to, so nothing here can turn a red round green. A file that is
all e2e is collected empty by the unit selection (pyproject's addopts); its answer comes from the e2e round.

What the change is compared with:
  * a pull request, or a run of the merge queue: the base commit of the event (`--base`), HEAD being the merge commit;
  * a push of a branch: the nearest of origin/main and origin/release/*, the one that leaves the fewest commits of HEAD outside it (on a tie, the
    one with the fewest commits of its own). The branch itself is left
    out (a push of release/x would otherwise be compared with itself and find nothing).

    python scripts/ci_changed_tests.py [--base SHA] [--branch NAME]
"""
import argparse
import fnmatch
import subprocess
import sys
from pathlib import Path, PurePosixPath


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def nearest_line(root, branch):
    """(line, merge-base) of the line HEAD was cut from: among origin/main and origin/release/*, the one that leaves the fewest commits of HEAD outside it,
    and on a tie the one that has the fewest commits of its own beyond that point (a line that is an ancestor of main beats main for its own branches)."""
    refs = _git(root, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/main", "refs/remotes/origin/release").split()
    candidates = []
    for ref in refs:
        if ref == f"origin/{branch}":
            continue
        base = _git(root, "merge-base", ref, "HEAD")
        outside = int(_git(root, "rev-list", "--count", f"{base}..HEAD"))
        beyond = int(_git(root, "rev-list", "--count", f"{base}..{ref}"))
        candidates.append((outside, beyond, ref, base))
    if not candidates:
        raise SystemExit("FAIL no origin/main and no origin/release/* to compare with: the checkout needs the branches (fetch-depth: 0)")
    _outside, _beyond, ref, base = min(candidates)
    return ref.removeprefix("origin/"), base


def nearest_base(root, branch):
    """The merge-base of HEAD with the line it was cut from."""
    return nearest_line(root, branch)[1]


def changed_tests(root, base):
    """The test_*.py of tests/ and tests/unit/ that differ between `base` and HEAD and are still there (added, changed or renamed)."""
    out = _git(root, "diff", "--name-only", "--diff-filter=AMR", base, "HEAD", "--", "tests")
    paths = [PurePosixPath(p) for p in out.splitlines()]
    return sorted(str(p) for p in paths if str(p.parent) in ("tests", "tests/unit") and fnmatch.fnmatch(p.name, "test_*.py"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="", help="the base commit of a pull request or of a queue entry")
    parser.add_argument("--branch", default="", help="the branch being pushed")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    base = args.base or nearest_base(root, args.branch)
    print(f"compared with {base}", file=sys.stderr)
    for path in changed_tests(root, base):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
