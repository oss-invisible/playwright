"""A test that runs `node` does not count the start of `node` in the time of its script (`tests/_node.py`)."""
import ast
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent


def _fake_node(tmp_path, body):
    fake = tmp_path / "fake_node.py"
    fake.write_text("import sys, time\nsys.stdin.read()\n" + body, encoding="utf-8")
    return (sys.executable, str(fake))


def test_a_node_that_starts_later_than_the_limit_of_its_script_passes(tmp_path):
    from _node import run_node  # imported here: the static check below is judged on a tree that has no helper

    command = _fake_node(tmp_path, "time.sleep(8)\nprint('node-started', flush=True)\nprint('done', flush=True)\n")
    assert run_node("", script_s=5, command=command).split() == ["done"]


def test_a_node_that_stops_after_its_first_line_is_red_and_names_the_phase(tmp_path):
    from _node import run_node

    command = _fake_node(tmp_path, "print('node-started', flush=True)\ntime.sleep(600)\n")
    with pytest.raises(AssertionError, match="node started and its script did not finish in 1 s"):
        run_node("", script_s=1, command=command)


def _calls_of_node(source):
    """The lines that start `node`, or ask where it is, without the helper."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        first = node.args[0]
        if isinstance(first, (ast.List, ast.Tuple)) and first.elts:
            first = first.elts[0]
        if (name in ("run", "Popen", "call", "check_call", "check_output", "which", "create_subprocess_exec")
                and isinstance(first, ast.Constant) and first.value in ("node", "node.exe")):
            found.append(node.lineno)
    return found


def test_no_test_runs_node_without_the_helper():
    assert _calls_of_node('subprocess.run(["node", "-e", s], timeout=60)\nshutil.which("node")\n') == [1, 2]
    found = {path.name: _calls_of_node(path.read_text(encoding="utf-8-sig"))
             for path in sorted(TESTS.rglob("*.py")) if path.name != "_node.py"}
    assert {name: lines for name, lines in found.items() if lines} == {}
