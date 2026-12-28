"""A release line and an engine line move by a pull request: no workflow and no script of this repository pushes them.

Every file of `.github/` and `scripts/` is read, and every command that writes a ref of GitHub is one of the few listed here,
each to a branch that is not a line. A new one is red until it is listed, and a line is never listed.

The reading is of words: a shell line is split as a shell splits it, a module of Python is parsed. It does not see a command
that is put together while it runs. The rule of GitHub on the lines is what stops a push; this says which pushes are written.
"""
from __future__ import annotations

import ast
import shlex
import warnings
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]

#: The options of git that stand before the command and take the next word as their value.
WITH_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace")
#: What a shell takes as the end of one command and the start of another.
BETWEEN = set("();<>|&")


def _is_git(word: str) -> bool:
    return word.startswith("${GIT") or word.replace("\\", "/").rsplit("/", 1)[-1] in ("git", "git.exe", "$GIT")


def _moves(words: list[str]) -> bool:
    """Whether one command, given as its words, pushes or merges."""
    for at, word in enumerate(words):
        rest = words[at + 1:]
        if _is_git(word):
            while rest and rest[0].startswith("-"):
                rest = rest[2 if rest[0] in WITH_VALUE else 1:]
            if rest[:1] == ["push"]:
                return True
        elif word == "gh" and ("pr", "merge") in zip(rest, rest[1:]):
            return True
    return False


def _shell(line: str) -> bool:
    """Whether a shell line holds a command that moves a ref. A line that cannot be split and says push is taken as one."""
    # A backtick starts a command; three quotes open a docstring of Python (in a heredoc), they are not quotes of the shell.
    for mark in ("`", '"""', "'''"):
        line = line.replace(mark, " ; ")
    lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        words = list(lexer)
    except ValueError:
        return "push" in line
    command: list[str] = []
    for word in [*words, ";"]:
        if word and set(word) <= BETWEEN:
            if _moves(command):
                return True
            command = []
            continue
        command.append(word)
        # a whole command inside quotes: `bash -c "..."`, `run: "..."`
        if " " in word and word != line and _shell(word):
            return True
    return False


def _door(line: str) -> bool:
    """The two other ways to move a ref: the API of the refs, and a merge asked of the API."""
    after_refs = line.split("git/refs")[1:]
    return "/merges" in line or any(a.startswith("/heads") or (a[:1] in ('"', "'", " ", "\t") and "refs/heads/" in a) for a in after_refs)


def _commands(text: str):
    """(number of its first line, the line) of every command line, a line that ends with a backslash joined to the next."""
    first, parts = 0, []
    for number, line in enumerate(text.splitlines(), 1):
        if not parts:
            if line.lstrip().startswith(("#", "//", "REM ")):
                continue
            first = number
        if line.rstrip().endswith("\\"):
            parts.append(line.rstrip()[:-1])
            continue
        yield first, " ".join(p.strip() for p in [*parts, line])
        parts = []
    if parts:
        yield first, " ".join(p.strip() for p in parts)


def _value(node: ast.AST) -> str:
    """The text of a string, `$X` standing for whatever is only known while it runs."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(_value(part) for part in node.values)
    return "$X"


def _python(source: str) -> set[int]:
    """The numbers of the lines of Python that hold a command that moves a ref: a list, the arguments of a call, a string."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        nodes = list(ast.walk(ast.parse(source)))
    pieces = {id(part) for node in nodes if isinstance(node, ast.JoinedStr) for part in node.values}
    found = set()
    for node in nodes:
        if isinstance(node, (ast.List, ast.Tuple)):
            moves = _moves([_value(element) for element in node.elts])
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", "")
            words = [_value(argument) for argument in node.args]
            moves = _moves(["git", *words] if name.startswith("git") else words)
        elif isinstance(node, (ast.Constant, ast.JoinedStr)) and id(node) not in pieces:
            moves = any(_shell(line) for _, line in _commands(_value(node)))
        else:
            continue
        if moves:
            found.add(node.lineno)
    return found


#: (file, the line): the counters' branch, the wiki (another repository), the ledger branch of a publication, a follow branch.
ALLOWED = {
    (".github/workflows/counters.yml", "git push origin HEAD:badges"),
    (".github/workflows/publish-wiki.yml", "git push origin HEAD:master"),
    (".github/workflows/publish.yml", 'if ! git push -f origin "HEAD:refs/heads/ledger/$VERSION"; then'),
    (".github/workflows/publish.yml", 'if git push origin "HEAD:refs/heads/ledger/$VERSION"; then'),
    ("scripts/core_follow.py", 'git("push", "--quiet", "--atomic", "origin", branch, f"{branch}:refs/heads/{engine_head(branch)}")'),
}


def _python_line(line: str) -> bool:
    """Whether a line of another file is also a line of Python (a heredoc, a `-c`) that moves a ref."""
    try:
        return bool(_python(line.strip()))
    except (SyntaxError, ValueError):
        return False


def _writes(name: str, text: str) -> list[tuple[str, str]]:
    """(name, line) of every line of a file that writes a ref. A module is parsed whole; another file is read line by
    line, as a shell and as Python."""
    module, commands = name.endswith(".py"), list(_commands(text))
    found = {number for number, line in commands if _door(line)}
    if module:
        found |= _python(text)
    else:
        found |= {number for number, line in commands if _shell(line) or _python_line(line)}
    lines, said = text.splitlines(), {} if module else dict(commands)
    return [(name, said.get(n, lines[n - 1]).strip()) for n in sorted(found)]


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
    'git -c x=y push origin HEAD',
    '${GIT} push origin HEAD',
    'true && git push origin HEAD',
    'sha=$(git push origin HEAD)',
    'bash -c "git push origin HEAD:release/80.x"',
    'subprocess.run(["gh", "pr", "merge", str(number), "--merge"], check=True)',
    'sh -c "$cmd push origin HEAD',
    '"""git push origin HEAD',
    r'& "C:\Program Files\Git\bin\git.exe" push origin HEAD',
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
    'sh -c "$cmd origin HEAD',
    'git stash; echo push',
    '"""Does this run admit the list? Only when this push changes it.',
])
def test_the_reading_passes_what_writes_no_ref_of_a_line(line):
    assert _writes("x", line) == []


@pytest.mark.parametrize("name, text, said", [
    ("x", "git -C tree \\\n    push origin HEAD\n", "git -C tree push origin HEAD"),
    ("x.py", 'subprocess.run(["git", "-C", tree,\n    "push", "origin", line], check=True)\n', 'subprocess.run(["git", "-C", tree,'),
], ids=["a shell line continued", "a list of a module on two lines"])
def test_the_reading_sees_a_command_written_on_two_lines(name, text, said):
    assert _writes(name, text) == [(name, said)]
