"""No test of this repository passes because a process crashed by itself.

A crash nobody commands is a race. It shows on one machine and not on another, so a test that asks for it is red wherever it does not show, with nothing wrong in the product: one
that asked CPython to crash within 60 s, and had got its crash after 5, 13, 17 and 40 s in the four rounds before, turned a round of ``main`` red (job 157840945830). What a test can
ask for is the mechanism that makes the crash possible, on an event, as ``test_a_gil_free_thread_dump_kills_a_busy_process_and_the_stack_watchdog_does_not.py`` does.

What is read, with ``ast``: every ``.py`` file of ``tests/``. A test asks for a crash when it compares the exit status of a process with the values only a crash has: below 0 (a signal on
POSIX) or from 0x80000000 on (an NT status on Windows), whichever side the status is on; when it asks for one crash by its value (``== -11``, ``== -signal.SIGSEGV``,
``== 0xC0000005``) or for one of several (``in (-11, -6)``); and when the status is read as ``poll()``. Green next to it: a status compared with 0, or with the one signal the test itself sent
(``== -signal.SIGKILL``), an HRESULT in ``.code``, a comment and a string. ``scripts/`` is not read: there a crash is recognised to be judged red.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent
STATUS_NAMES = {"returncode", "exitcode", "exit_code", "exit_status"}
MIRROR = {ast.Lt: ast.Gt, ast.LtE: ast.GtE, ast.Gt: ast.Lt, ast.GtE: ast.LtE}
FIX = ("ask for the mechanism on an event, not for the crash: a crash is a race, and the test is red on the machine where it does not show "
       "(tests/test_a_gil_free_thread_dump_kills_a_busy_process_and_the_stack_watchdog_does_not.py)")


#: The signals only a crash raises, with their numbers on Linux. A signal a test sends itself (SIGKILL, SIGTERM, SIGINT) is not one.
CRASH_SIGNALS = {"SIGILL": 4, "SIGTRAP": 5, "SIGABRT": 6, "SIGBUS": 7, "SIGFPE": 8, "SIGSEGV": 11}


def _is_a_status(node: ast.expr) -> bool:
    if isinstance(node, ast.Call):
        return isinstance(node.func, ast.Attribute) and node.func.attr == "poll"
    return (node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None) in STATUS_NAMES


def _number(node: ast.expr):
    """The integer a node is, with its sign, or None."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        if isinstance(node.operand, ast.Attribute) and node.operand.attr in CRASH_SIGNALS:
            return -CRASH_SIGNALS[node.operand.attr]
        value = _number(node.operand)
        return None if value is None else -value
    return node.value if isinstance(node, ast.Constant) and type(node.value) is int else None


def _only_a_crash(operator: type, value: int) -> bool:
    """Whether ``status <operator> value`` can hold for a crash and never for a process that ended by itself (0 to 0x7FFFFFFF)."""
    return (operator is ast.Lt and value <= 0) or (operator is ast.LtE and value < 0) or (operator is ast.GtE and value > 0x7FFFFFFF) or (operator is ast.Gt and value >= 0x7FFFFFFF)


def _is_a_crash(value) -> bool:
    return value is not None and (-value in CRASH_SIGNALS.values() or value > 0x7FFFFFFF)


def crashes_asked_for(source: str) -> list:
    """(line, text) of every comparison of the exit status of a process that only a crash satisfies."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Compare):
            continue
        sides = [node.left, *node.comparators]
        for left, operator, right in zip(sides, map(type, node.ops), sides[1:]):
            if _is_a_status(left):
                value = _number(right)
            elif _is_a_status(right):
                value, operator = _number(left), MIRROR.get(operator, operator)
            else:
                continue
            if operator is ast.Eq:
                asked = _is_a_crash(value)
            elif operator is ast.In and isinstance(right, (ast.Tuple, ast.List, ast.Set)):
                asked = bool(right.elts) and all(_is_a_crash(_number(element)) for element in right.elts)
            else:
                asked = value is not None and _only_a_crash(operator, value)
            if asked:
                found.append((node.lineno, ast.unparse(node)))
    return found


def test_no_test_asks_a_process_to_crash_by_itself():
    found = ["%s:%d: `%s` holds only for a crash. How to fix: %s" % (path.relative_to(TESTS.parent).as_posix(), line, text, FIX)
             for path in sorted(TESTS.rglob("*.py")) if "__pycache__" not in path.parts
             for line, text in crashes_asked_for(path.read_text(encoding="utf-8"))]
    assert not found, "\n".join(found)


# The function the red round of main judged the child with.
OLD_VERDICT = "def _crashed(returncode: int) -> bool:\n    return returncode < 0 or returncode >= 0x80000000\n"


@pytest.mark.parametrize("source, lines", [
    (OLD_VERDICT, [2, 2]),
    ("assert done.returncode < 0\n", [1]),
    ("assert 0 > done.returncode, done.stderr\n", [1]),
    ("ok = child.exitcode <= -1\n", [1]),
    ("ok = 0x7FFFFFFF < child.returncode\n", [1]),
    ("ok = 0x80000000 <= child.returncode <= 0xFFFFFFFF\n", [1]),
    ("assert done.returncode == -11\n", [1]),
    ("import signal\nassert done.returncode == -signal.SIGSEGV\n", [2]),
    ("assert done.returncode == 0xC0000005\n", [1]),
    ("assert done.returncode in (-11, -6)\n", [1]),
    ("assert child.poll() < 0\n", [1]),
])
def test_every_way_to_ask_for_a_crash_is_red(source, lines):
    assert [line for line, _ in crashes_asked_for(source)] == lines


@pytest.mark.parametrize("source", [
    "assert done.returncode == 0\nassert done.returncode != 0\nassert done.returncode > 0\nassert 0 <= done.returncode < 128\n",
    "import signal\nchild.kill()\nassert child.returncode == -signal.SIGKILL\n",
    "assert err.value.code == 0x80070008\n",
    "# assert done.returncode < 0\nx = 'returncode < 0'\n",
])
def test_the_statuses_that_are_not_a_crash_nobody_commanded_are_green(source):
    assert crashes_asked_for(source) == []
