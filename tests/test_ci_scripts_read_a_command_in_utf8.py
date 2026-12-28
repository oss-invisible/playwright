"""A script of the CI reads what a command prints as UTF-8, on every runner.

`subprocess.run(..., text=True)` with no `encoding` decodes with the encoding of the machine: on a Windows runner that is cp1252. `ci_engine_candidate._gh` compared the
commits of the core, whose messages came to name fonts in other alphabets, and the step «The engine of the round» died with a UnicodeDecodeError.

Two tests: no call in scripts/ opens a command in text mode without naming its encoding (read on the syntax tree), and `_gh` itself reads the answer and the error of a
fake `gh` that prints UTF-8, in an interpreter whose own encoding is not UTF-8 (PYTHONUTF8=0: cp1252 on Windows, ASCII under the C locale on Linux).

And the two ends use one encoding: a Python child writes a pipe in cp1252 on Windows, so a call that starts one and reads it as UTF-8 puts it in UTF-8 mode
(PYTHONUTF8 in its environment, PYTHONIOENCODING for a pytest child whose tests keep their own file encoding, or `-X utf8` on the line when `-I` makes it ignore the environment), and the powershell of the dual-stack lab is told the same in its
command.

Known-bad: `text=True` alone; `encoding="utf-8"` over a child that writes in the encoding of the machine.
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

#: The doors to a command: `subprocess`'s own, and the names the scripts inject them by (`run=subprocess.run`, `once=subprocess.run`).
_DOORS = {"run", "Popen", "check_output", "check_call", "call", "once"}
#: A keyword of those that opens the pipes in text mode (`errors` alone does too).
_TEXT_MODE = {"text", "universal_newlines", "errors"}


def _text_mode_without_an_encoding(source: str) -> list:
    """The line of each call that opens a command in text mode and names no encoding. `text=False` is bytes."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        door = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        named = {k.arg: k.value for k in node.keywords if k.arg}
        in_text = any(k in named and not (isinstance(named[k], ast.Constant) and not named[k].value) for k in _TEXT_MODE)
        if door in _DOORS and in_text and "encoding" not in named:
            lines.append(node.lineno)
    return sorted(lines)


@pytest.mark.unit
def test_the_reading_of_the_syntax_tree_refuses_text_mode_without_an_encoding():
    bad = ("subprocess.run(c, capture_output=True, text=True)\n"
           "run(c, universal_newlines=True)\n"
           "subprocess.Popen(c, errors='replace')\n"
           "subprocess.check_output(c,\n    text=True)\n")
    good = ("subprocess.run(c, text=True, encoding='utf-8')\n"
            "subprocess.run(c, text=False)\n"
            "subprocess.run(c, capture_output=True)\n"
            "parser.add_argument(text=True)\n")
    assert _text_mode_without_an_encoding(bad) == [1, 2, 3, 4]
    assert _text_mode_without_an_encoding(good) == []


@pytest.mark.unit
def test_no_script_reads_a_command_in_the_encoding_of_the_machine():
    files = sorted(SCRIPTS.rglob("*.py"))
    assert len(files) > 20, "the scripts were not found: %s" % SCRIPTS
    found = ["%s:%d" % (path.relative_to(SCRIPTS.parent).as_posix(), line)
             for path in files for line in _text_mode_without_an_encoding(path.read_text(encoding="utf-8"))]
    assert found == [], "a command opened in text mode says encoding=\"utf-8\""


#: What names a Python interpreter in the line of a command.
_PYTHON = re.compile(r"sys\.executable|\bset_command\(|(?<![\w'\"-])(python|py)(?![\w'\"-])")


def _python_child_not_in_utf8(source: str) -> list:
    """The line of each call that starts a Python child, reads it as text and does not put it in UTF-8 mode."""
    tree = ast.parse(source)
    assigned = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            assigned.setdefault(node.targets[0].id, []).append(ast.unparse(node.value))
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        door = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        named = {k.arg: k.value for k in node.keywords if k.arg}
        if door not in _DOORS or "encoding" not in named:
            continue
        command = ast.unparse(node.args[0])
        behind = [text for name in ast.walk(node.args[0]) if isinstance(name, ast.Name) for text in assigned.get(name.id, [])]
        if not _PYTHON.search(" ".join([command] + behind)):
            continue
        env = ""
        if "env" in named:
            env = " ".join([ast.unparse(named["env"])] + [text for name in ast.walk(named["env"]) if isinstance(name, ast.Name) for text in assigned.get(name.id, [])])
        # `-I` ignores the environment's PYTHON* variables: only the line's own flag counts there.
        if "'-X', 'utf8'" not in command and (not ("PYTHONUTF8" in env or "PYTHONIOENCODING" in env) or "'-I'" in command):
            lines.append(node.lineno)
    return sorted(lines)


@pytest.mark.unit
def test_every_python_child_read_as_utf8_writes_utf8():
    bad = ("run([sys.executable, 'x.py'], text=True, encoding='utf-8')\n"
           "run([python, '-I', '-c', c], text=True, encoding='utf-8', env=dict(e, PYTHONUTF8='1'))\n"
           "argv = [sys.executable, 'x.py']\nsubprocess.Popen(argv, text=True, encoding='utf-8')\n")
    good = ("run([sys.executable, 'x.py'], text=True, encoding='utf-8', env=dict(os.environ, PYTHONUTF8='1'))\n"
            "run([python, '-I', '-X', 'utf8', '-c', c], text=True, encoding='utf-8')\n"
            "run(['git', 'log'], text=True, encoding='utf-8')\n")
    assert _python_child_not_in_utf8(bad) == [1, 2, 4]
    assert _python_child_not_in_utf8(good) == []
    found = ["%s:%d" % (path.relative_to(SCRIPTS.parent).as_posix(), line)
             for path in sorted(SCRIPTS.rglob("*.py")) for line in _python_child_not_in_utf8(path.read_text(encoding="utf-8"))]
    assert found == [], "a Python child read as UTF-8 is started in UTF-8 mode"


#: Font names as they reach a commit message: several of their UTF-8 bytes are undefined in cp1252.
_ANSWER = "font: ＭＳ Ｐゴシック, Arial Ünïcode — «été»"

_FAKE_GH = """import sys
sys.stdout.buffer.write(%r if sys.argv[2] == "answer" else b"")
sys.stderr.buffer.write(%r if sys.argv[2] == "refused" else b"")
sys.exit(1 if sys.argv[2] == "refused" else 0)
"""

#: The script's own `_gh`; only the program it starts is the fake one.
_CALLER = """import subprocess, sys
sys.path.insert(0, sys.argv[1])
import ci_engine_candidate as script
real = subprocess.Popen
def with_the_fake_gh(command, **kwargs):
    assert command[0] == "gh", command
    return real([sys.executable, sys.argv[2]] + command[1:], **kwargs)
script.subprocess.Popen = with_the_fake_gh  # the one door of both paths of `_gh`: `run` opens it too
if sys.argv[3] == "answer":
    said = script._gh("answer")
else:
    try:
        script._gh("refused", dest=sys.argv[4])
    except script.GhError as exc:
        said = exc.text
sys.stdout.buffer.write(said.encode("utf-8"))
"""


@pytest.mark.unit
@pytest.mark.parametrize("what", ["answer", "refused"])
def test_gh_is_read_as_utf8_by_a_machine_that_is_not(tmp_path, what):
    fake, caller = tmp_path / "fake_gh.py", tmp_path / "caller.py"
    fake.write_text(_FAKE_GH % (_ANSWER.encode("utf-8"), _ANSWER.encode("utf-8")), encoding="utf-8")
    caller.write_text(_CALLER, encoding="utf-8")
    env = dict(os.environ, PYTHONUTF8="0", PYTHONCOERCECLOCALE="0", LC_ALL="C")
    env.pop("PYTHONIOENCODING", None)

    done = subprocess.run([sys.executable, str(caller), str(SCRIPTS), str(fake), what, str(tmp_path / "answer.zip")],
                          capture_output=True, env=env, timeout=60)

    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-2000:]
    assert done.stdout.decode("utf-8") == _ANSWER
