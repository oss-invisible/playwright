"""A release line and an engine line move by a pull request: no workflow and no script of this repository pushes them.

Every file of `.github/` and `scripts/` is read, and every command that writes a ref of GitHub is one of the few listed here,
each to a branch that is not a line. A new one is red until it is listed, and a line is never listed.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]

#: `git push` in a shell line, with whatever options stand before `push` and with git held in a variable; the same asked
#: through a list of arguments; and the two other doors, the refs API and a merge. No repetition here can split one text in
#: two ways: the pieces of a word (a plain character or a quoted part) start with different characters, an option starts
#: with `-` and its separate value never does, and a list value ends at its comma.
PUSH = re.compile(
    r"""(?:\bgit|\$\{?GIT)(?:\.exe)?[}"']*"""
    r"""(?:\s+(?:(?:-[cC]|--git-dir|--work-tree|--namespace)\s+(?!-)(?:[^\s"']|"[^"]*"|'[^']*')+"""
    r"""|-(?:[^\s"']|"[^"]*"|'[^']*')*))*\s+push\b"""
    r"""|(?:\bgit\w*\(|["']git["']\s*,)"""
    r"""(?:\s*["']-[^"']*["']\s*,(?:\s*(?!["'](?:-|push["']))[^,\s][^,]*,)?)*\s*["']push["']"""
    r"""|git/refs(?:/heads\b|["'\s].*\brefs/heads/)"""
    r"""|\bgh\s+pr\s+merge\b|/merges\b""")

#: (file, the line): the counters' branch, the wiki (another repository), the ledger branch of a publication, a follow branch.
ALLOWED = {
    (".github/workflows/counters.yml", "git push origin HEAD:badges"),
    (".github/workflows/publish-wiki.yml", "git push origin HEAD:master"),
    (".github/workflows/publish.yml", 'if ! git push -f origin "HEAD:refs/heads/ledger/$VERSION"; then'),
    (".github/workflows/publish.yml", 'if git push origin "HEAD:refs/heads/ledger/$VERSION"; then'),
    ("scripts/core_follow.py", 'git("push", "--quiet", "--atomic", "origin", branch, f"{branch}:refs/heads/{engine_head(branch)}")'),
}


def _writes(name: str, text: str) -> list[tuple[str, str]]:
    return [(name, line.strip()) for line in text.splitlines()
            if not line.lstrip().startswith(("#", "//", "REM ")) and PUSH.search(line)]


def _files() -> list[Path]:
    found = [p for folder in (".github", "scripts") for p in (ROOT / folder).rglob("*")
             if p.is_file() and "__pycache__" not in p.parts]
    assert len(found) > 50, "the tree was not read"
    return found


def test_no_workflow_and_no_script_writes_a_line():
    seen = [w for path in _files()
            for w in _writes(path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8", errors="replace"))]
    other = [w for w in seen if w not in ALLOWED]
    assert not other, "a release/ or engine/ branch moves by a pull request; these write a ref and are not listed: %s" % other
    assert not ALLOWED - set(seen), "a listed push is gone: take it off the list, %s" % sorted(ALLOWED - set(seen))


@pytest.mark.parametrize("line", [
    'git push origin "HEAD:refs/heads/$BRANCH"',
    'if git push origin HEAD:refs/heads/release/80.x; then',
    'git -C tree push origin HEAD',
    'git --no-pager push origin HEAD:release/80.x',
    'git --git-dir=x push origin HEAD',
    'git --git-dir "$DIR" --work-tree . push origin HEAD',
    '$GIT push origin HEAD',
    '"$GIT" push origin HEAD',
    'subprocess.run(["git", "--no-pager", "push", "origin", line], check=True)',
    'python scripts/ci_git_network.py git push origin HEAD',
    'git("push", "--quiet", "origin", f"HEAD:refs/heads/{args.line}")',
    'subprocess.run(["git", "push", "origin", line], check=True)',
    'subprocess.run(["git", "-C", tree, "push", "origin", line], check=True)',
    'gh api -X PATCH "repos/$GITHUB_REPOSITORY/git/refs/heads/$LINE" -f "sha=$SHA"',
    'gh api "repos/$GITHUB_REPOSITORY/git/refs" -f "ref=refs/heads/$LINE" -f "sha=$SHA"',
    'gh pr merge 12 --merge',
    'gh api "repos/$GITHUB_REPOSITORY/merges" -f base=release/80.x -f head=x',
])
def test_the_reading_sees_every_way_to_write_a_line(line):
    assert _writes("x", "  " + line) == [("x", line)]


@pytest.mark.parametrize("line", [
    'git stash push --quiet',
    'git --no-pager stash push --quiet',
    'git -c core.autocrlf=false stash push --quiet',
    'git("stash", "push", "--quiet", "--", *touched)',
    'if event in ("push", "workflow_dispatch"):',
    'if event == "push" and ref == "refs/heads/main":',
    'gh api "repos/$GITHUB_REPOSITORY/git/ref/tags/v$VERSION"',
    '# git push origin HEAD:release/80.x',
])
def test_the_reading_passes_what_writes_no_ref_of_a_line(line):
    assert _writes("x", line) == []
