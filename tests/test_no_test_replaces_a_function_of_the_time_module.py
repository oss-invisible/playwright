"""No test replaces a function of the ``time`` module: it is one object for the whole process, so another thread reads the
fake. A test gives the module under test its own ``time`` with ``_module_time.own_time``.

Read from the source of every file under ``tests/``. A script a test writes for a child process is a string, not a
statement of the test, and the clock it changes is the child's own."""
import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent
REPLACES = ("setattr", "delattr", "object")
DOTTED = re.compile(r"(^|\.)time\.[a-z_0-9]+$")


def replacements(source):
    """The lines of ``source`` where a function of the ``time`` module is replaced."""
    tree = ast.parse(source)
    names = {"time"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.asname for a in node.names if a.name == "time" and a.asname)

    def is_time(node):
        return (isinstance(node, ast.Name) and node.id in names) or (isinstance(node, ast.Attribute) and node.attr == "time")

    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args:
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            first = node.args[0]
            text = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else None
            second = node.args[1] if len(node.args) > 1 else None
            named = isinstance(second, ast.Constant) and isinstance(second.value, str)
            if called in REPLACES and is_time(first) and named:
                found.add(node.lineno)
            elif called in ("setattr", "delattr", "patch") and text is not None and DOTTED.search(text):
                found.add(node.lineno)
        elif isinstance(node, (ast.Assign, ast.AugAssign, ast.Delete)):
            targets = [node.target] if isinstance(node, ast.AugAssign) else node.targets
            for target in targets:
                for one in ast.walk(target):
                    if isinstance(one, ast.Attribute) and isinstance(one.ctx, (ast.Store, ast.Del)) and is_time(one.value):
                        found.add(node.lineno)
    return sorted(found)


def test_no_file_of_the_tests_replaces_a_function_of_the_time_module():
    wrong = []
    for path in sorted(TESTS.rglob("*.py")):
        source = path.read_text(encoding="utf-8-sig")
        wrong += ["%s:%d" % (path.relative_to(TESTS).as_posix(), line) for line in replacements(source)]
    assert not wrong, "these lines change the clock of the whole process, use _module_time.own_time: %s" % wrong


@pytest.mark.parametrize("source", [
    'monkeypatch.setattr(download.time, "monotonic", clock)',
    'monkeypatch.setattr(time, "sleep", slept.append)',
    'monkeypatch.setattr("invisible_core.juggler.actions.time.sleep", sleep)',
    'mock.patch("time.sleep")',
    'mock.patch.object(module.time, "time")',
    'time.sleep = fake',
    'import time as t\nt.monotonic, x = fake, 1',
])
def test_each_way_of_replacing_a_function_of_the_time_module_is_seen(source):
    assert replacements(source), source


@pytest.mark.parametrize("source", [
    'monkeypatch.setattr(module, "time", clock)',
    'own_time(monkeypatch, module, sleep=slept.append)',
    'monkeypatch.setattr("invisible_core.juggler.keyboard.time", clock)',
    'self.time = 1\nnow = time.monotonic()',
    'SCRIPT = "time.sleep = fake"',
])
def test_a_clock_given_to_one_module_is_not_a_replacement(source):
    assert not replacements(source), source
