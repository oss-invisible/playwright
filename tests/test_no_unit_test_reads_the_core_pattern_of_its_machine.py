"""No test under tests/ lets `core_dirs` or `kernel_core_pattern` read the core pattern of the machine that runs it (scripts/ci_crash_evidence.py).

What is held: a test that calls `core_dirs` without a pattern (or with `pattern=None`) makes the script read `/proc/sys/kernel/core_pattern`, and a test that calls
`kernel_core_pattern` reads it directly. The answer is the kernel of the runner: on a runner whose pattern is an absolute path the folder of that path comes back and
an assertion of `[]` is red; on another runner it is green. A unit test reads the inputs it gives, never the machine that runs it.
The only allowed form is a call inside a test function that, on an earlier line, gives the kernel's answer with `monkeypatch.setattr(<module>, "kernel_core_pattern",
lambda: <value>)` (or the string form `monkeypatch.setattr("<module>.kernel_core_pattern", ...)`); a call that passes `pattern=` explicitly never reads the kernel.

The check is static (`ast` over every `tests/test_*.py`), so it needs no kernel and gives the same verdict on every machine. Known bad inputs, each red: `core_dirs({})`,
`pattern=None`, a positional `None` as the second argument, `core_dirs(**kw)` (cannot be decided, counts as a read), `kernel_core_pattern()`, a module-level call, a call
that comes before the `monkeypatch.setattr` line of its function, a `setattr` of another name. Known good inputs, each green: an explicit `pattern=`, a positional pattern,
the object form and the string form of the monkeypatch, a nested function inside a test that monkeypatches first.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
KERNEL_READER = "kernel_core_pattern"
WHAT_CORE_DIRS = "core_dirs called without a pattern reads /proc/sys/kernel/core_pattern of the machine that runs the test"
WHAT_KERNEL = "kernel_core_pattern called reads the machine"
HOW = ("give the kernel's answer with monkeypatch.setattr(<module>, \"kernel_core_pattern\", lambda: <value>) earlier in the same test, "
       "or pass pattern= explicitly")
RULE = "a unit test reads the inputs it gives, never the machine that runs it"


def _callee_name(call: ast.Call):
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _is_none(node) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


def _core_dirs_reads_the_kernel(call: ast.Call) -> bool:
    if any(kw.arg is None for kw in call.keywords):
        return True  # `**kw` may or may not carry a pattern: undecidable, counts as a read
    for kw in call.keywords:
        if kw.arg == "pattern":
            return _is_none(kw.value)
    if len(call.args) < 2:
        return True
    return _is_none(call.args[1])


def _is_monkeypatch_of_the_kernel_reader(call: ast.Call) -> bool:
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == "setattr" and isinstance(func.value, ast.Name) and func.value.id == "monkeypatch"):
        return False
    if len(call.args) >= 2 and isinstance(call.args[1], ast.Constant) and call.args[1].value == KERNEL_READER:
        return True
    return bool(call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)
                and call.args[0].value.endswith("." + KERNEL_READER))


def _parents(tree: ast.AST) -> dict:
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    return parents


def _is_given_earlier(call: ast.Call, parents: dict) -> bool:
    node = parents.get(call)
    while node is not None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Call) and inner.lineno < call.lineno and _is_monkeypatch_of_the_kernel_reader(inner):
                    return True
        node = parents.get(node)
    return False


def reads_of_the_kernel(source: str) -> list:
    """The `(line, what)` of every call in `source` that reads the core pattern of the machine and is not given the kernel's answer earlier in its function."""
    tree = ast.parse(source)
    parents = _parents(tree)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _callee_name(node)
        if name == "core_dirs" and _core_dirs_reads_the_kernel(node):
            what = WHAT_CORE_DIRS
        elif name == KERNEL_READER:
            what = WHAT_KERNEL
        else:
            continue
        if not _is_given_earlier(node, parents):
            found.append((node.lineno, what))
    return sorted(found)


def calls_named(source: str, name: str) -> int:
    return sum(1 for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call) and _callee_name(node) == name)


def test_no_unit_test_lets_the_core_pattern_of_its_machine_decide_its_verdict():
    offenders, unreadable = [], []
    for path in sorted(TESTS.glob("test_*.py")):
        try:
            source = path.read_text(encoding="utf-8")
            found = reads_of_the_kernel(source)
        except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as err:
            unreadable.append(f"tests/{path.name}: {type(err).__name__}")
            continue
        offenders += [f"tests/{path.name}:{line}: {what}. Fix: {HOW}. Rule: {RULE}." for line, what in found]
    assert not unreadable, f"files the search could not read or parse, so it is incomplete: {unreadable}"
    host = TESTS / "test_ab_host.py"
    assert calls_named(host.read_text(encoding="utf-8"), "core_dirs") >= 1, "the search finds no call of core_dirs in tests/test_ab_host.py, so it searches for nothing"
    assert not offenders, "\n".join(offenders)


BAD = {
    "core_dirs without a pattern": ("def test_x():\n    crash.core_dirs({})\n", 1),
    "core_dirs with pattern=None": ("def test_x():\n    crash.core_dirs({}, pattern=None)\n", 1),
    "core_dirs with a positional None": ("def test_x():\n    crash.core_dirs({}, None)\n", 1),
    "core_dirs with **kwargs": ("def test_x(kw):\n    crash.core_dirs({}, **kw)\n", 1),
    "kernel_core_pattern called": ("def test_x():\n    crash.kernel_core_pattern()\n", 1),
    "module-level call": ("crash.core_dirs({})\n", 1),
    "call before the monkeypatch line": (
        "def test_x(monkeypatch):\n    crash.core_dirs({})\n    monkeypatch.setattr(crash, \"kernel_core_pattern\", lambda: None)\n", 1),
    "monkeypatch of another name": (
        "def test_x(monkeypatch):\n    monkeypatch.setattr(crash, \"something_else\", lambda: None)\n    crash.core_dirs({})\n", 1),
}
GOOD = {
    "explicit pattern keyword": ("def test_x():\n    crash.core_dirs({}, pattern=\"/x/core\")\n", 0),
    "positional pattern": ("def test_x():\n    crash.core_dirs({}, \"|pipe\")\n", 0),
    "monkeypatched, object form": (
        "def test_x(monkeypatch):\n    monkeypatch.setattr(crash, \"kernel_core_pattern\", lambda: None)\n    crash.core_dirs({})\n", 0),
    "monkeypatched, string form": (
        "def test_x(monkeypatch):\n    monkeypatch.setattr(\"ci_crash_evidence.kernel_core_pattern\", lambda: None)\n    crash.core_dirs({}, pattern=None)\n", 0),
    "nested function of a test that monkeypatches first": (
        "def test_x(monkeypatch):\n    monkeypatch.setattr(crash, \"kernel_core_pattern\", lambda: None)\n\n    def inner():\n        return crash.core_dirs({})\n\n    inner()\n", 0),
}


@pytest.mark.parametrize("source, expected", list(BAD.values()) + list(GOOD.values()), ids=list(BAD) + list(GOOD))
def test_the_scanner_names_the_reads_of_the_kernel_it_is_given_and_none_of_the_others(source, expected):
    found = reads_of_the_kernel(source)
    assert len(found) == expected, f"expected {expected} offenders, found {found} in:\n{source}"
