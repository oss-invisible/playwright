"""Every server of the dual-stack lab raises itself above the browser when it says READY, on Windows, and nothing else of a run is raised.

A server of the lab stands "beyond the wire" for the browser under test, and a real server does not share its cores with the client: with every process at NORMAL, when the content processes of the browser start the
process of the services is left without CPU for tens of ms, and the family that wins Happy Eyeballs becomes random. The class is taken by the process that runs the server, in ``lab.say_ready`` when it says READY, and not
given by a flag of ``Popen``: the flag goes to the process that ``Popen`` creates, and the python of a venv on Windows is a launcher whose child (the interpreter that runs the server) is born NORMAL, so the launcher would
be HIGH and the server not. What is held, on the real road (``ServerProcess.start`` and the real echo server, no stand-in of ``Popen``):

* the process that runs the code of a server (the one that holds its listening socket, whatever the launchers above it) is HIGH on Windows (``psutil.HIGH_PRIORITY_CLASS``, never REALTIME), and on Linux it has the
  niceness of the test (the lab declares nothing there: a negative nice needs root);
* a process that a server starts after it said READY, with a plain ``Popen``, has the class of a plain child of its creator (``_expected_of_a_plain_process``): with no priority-class flag, CreateProcess gives the child
  NORMAL, unless the creating process is IDLE or BELOW_NORMAL, in which case the child gets the creator's class (Microsoft documentation of CreateProcess, ``dwCreationFlags``); on Linux fork and exec keep the niceness.
  A server is HIGH, so its plain child is NORMAL;
* a process started as the matrix starts the runner of its cells and the browser (a plain ``Popen`` from the process of the test) has the class of a plain child of the test by the same formula, and is never HIGH:
  the browser keeps the priority, the affinity (``navigator.hardwareConcurrency``) and the environment of a user's, whatever class the runner of the tests gives the test (the GitHub-hosted Windows runner runs it at
  BELOW_NORMAL);
* measured cases of the formula: a creator that sets its own class (IDLE, BELOW_NORMAL, NORMAL, ABOVE_NORMAL, HIGH on Windows; one step below the test on Linux) starts a plain child, and the child has the class that
  the formula gives for that creator;
* a server says READY only through ``lab.say_ready``: no ``print`` or ``write`` of ``READY_LINE`` is left in ``tests/`` or ``scripts/`` outside that function, so a server added later cannot be born NORMAL by forgetting it.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path
from typing import List, Tuple

import psutil
import pytest

import _dualstack_lab as lab

pytestmark = pytest.mark.unit

#: A wait that has not finished in this many seconds is stuck, not slow: a bound for a failure message, never a pace.
DEAD_MAN = 30.0
SLEEPER = "import time; time.sleep(600)"
#: The server of the test, run with ``-c`` (argv: the folder of the lab, the file for its own pid, the file for the pid of its child). It writes its own pid, says READY through ``say_ready``, and only then starts a
#: process with a plain ``Popen`` and writes its pid; then it answers every ``FLUSH_COMMAND`` of its standard input with ``FLUSHED_LINE`` until the input ends.
SERVER = (
    "import os, subprocess, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import _dualstack_lab as lab\n"
    "open(sys.argv[2], 'w').write(str(os.getpid()))\n"
    "lab.say_ready()\n"
    "child = subprocess.Popen([sys.executable, '-c', %r])\n"
    "open(sys.argv[3], 'w').write(str(child.pid))\n"
    "for line in sys.stdin:\n"
    "    if line.strip() == lab.FLUSH_COMMAND:\n"
    "        print(lab.FLUSHED_LINE, flush=True)\n" % SLEEPER
)
WINDOWS = sys.platform == "win32"
ROOT = Path(__file__).resolve().parents[1]
#: The only place that may print the READY line: ``(path relative to the root of the repository, function)``.
SAY_READY = ("tests/_dualstack_lab.py", "say_ready")


def _name(priority: int) -> str:
    if WINDOWS:
        names = {getattr(psutil, name): name for name in dir(psutil) if name.endswith("_PRIORITY_CLASS")}
        return "%s (%d)" % (names.get(priority, "unknown class"), priority)
    return "nice %d" % priority


def _own() -> int:
    return psutil.Process().nice()


def _expected_of_a_plain_process(creator: int) -> int:
    """The class of a child that its creator starts with a plain ``Popen`` (no priority-class flag), given the class ``creator`` of the creating process.

    On Windows, when no priority-class flag is given, CreateProcess gives the child NORMAL, except when the creating process is IDLE or BELOW_NORMAL: then the child gets the class of its creator (Microsoft
    documentation of CreateProcess, the ``dwCreationFlags`` parameter). A creator at ABOVE_NORMAL or HIGH therefore has a NORMAL child. On Linux fork and exec keep the niceness, so the child has ``creator``."""
    if not WINDOWS:
        return creator
    if creator in (psutil.IDLE_PRIORITY_CLASS, psutil.BELOW_NORMAL_PRIORITY_CLASS):
        return creator
    return psutil.NORMAL_PRIORITY_CLASS


def _tree(pid: int) -> List[psutil.Process]:
    root = psutil.Process(pid)
    return [root] + root.children(recursive=True)


def _describe(tree: List[psutil.Process]) -> str:
    lines = []
    for process in tree:
        try:
            lines.append("pid %d %s (class %s)" % (process.pid, process.exe(), _name(process.nice())))
        except psutil.Error as failure:
            lines.append("pid %d (unreadable: %s)" % (process.pid, type(failure).__name__))
    return "; ".join(lines)


def _holders_of(tree: List[psutil.Process], port: int) -> List[psutil.Process]:
    """The processes of ``tree`` that hold a TCP socket listening on ``port``."""
    holders = []
    for process in tree:
        try:
            connections = process.net_connections("tcp")
        except psutil.Error:
            continue
        if any(c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port for c in connections):
            holders.append(process)
    return holders


def test_the_process_that_runs_a_server_of_the_lab_is_high_on_windows_and_as_the_test_on_linux(tmp_path):
    server = lab.ServerProcess("echo", lab.echo_argv(tmp_path / "echo-log.jsonl", tmp_path / "echo-port.json"), tmp_path)
    try:
        server.start(DEAD_MAN)
        port = lab.read_echo_port(tmp_path / "echo-port.json")
        tree = _tree(server.pid)
        holders = _holders_of(tree, port)
        assert len(holders) == 1, "precondition: exactly one process of the tree of the echo server holds a listening TCP socket on port %d, found %d; the tree: %s" % (port, len(holders), _describe(tree))
        holder = holders[0]
        created = psutil.Process(server.pid)
        seen = holder.nice()
        wanted = psutil.HIGH_PRIORITY_CLASS if WINDOWS else _own()
        assert seen == wanted, (
            "the process that runs the echo server (pid %d, the one that holds its socket) has the priority %s, the lab declares %s; the process that Popen created is pid %d (%s) at %s; the test itself runs at %s"
            % (holder.pid, _name(seen), _name(wanted), created.pid, created.exe(), _name(created.nice()), _name(_own()))
        )
    finally:
        server.stop()


def test_a_process_that_a_server_of_the_lab_starts_after_it_said_ready_is_normal_on_windows_and_as_the_test_on_linux(tmp_path):
    pid_file, child_file = tmp_path / "server.pid", tmp_path / "child.pid"
    server = lab.ServerProcess("priority-test", [sys.executable, "-c", SERVER, str(lab.HERE), str(pid_file), str(child_file)], tmp_path, flushable=True)
    child = None
    try:
        server.start(DEAD_MAN)
        server.flush(DEAD_MAN)      # the server answers only after it has written both files
        runner = int(pid_file.read_text())
        child = int(child_file.read_text())
        if WINDOWS:
            raised = psutil.Process(runner).nice()
            assert raised == psutil.HIGH_PRIORITY_CLASS, "precondition: the server of the test (pid %d) has the priority %s after it said READY, not HIGH, so a process it starts says nothing about inheritance" % (runner, _name(raised))
        creator = psutil.Process(runner).nice()
        seen, wanted = psutil.Process(child).nice(), _expected_of_a_plain_process(creator)
        assert seen == wanted, "a process that a server (pid %d, at %s) starts with a plain Popen has the priority %s, the child of a plain Popen of that creator must have %s" % (runner, _name(creator), _name(seen), _name(wanted))
    finally:
        server.stop()
        if child is not None:
            lab.kill_tree(child)


def test_a_process_the_matrix_starts_like_its_runner_and_its_browser_has_the_class_of_a_plain_child_of_the_test_and_is_never_high():
    own = _own()
    wanted = _expected_of_a_plain_process(own)
    process = subprocess.Popen([sys.executable, "-c", SLEEPER], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        seen = psutil.Process(process.pid).nice()
        assert seen == wanted, "a process started as the matrix starts its runner and its browser (a plain Popen from the test, which runs at %s) has the priority %s, wanted %s" % (_name(own), _name(seen), _name(wanted))
        if WINDOWS:
            assert seen != psutil.HIGH_PRIORITY_CLASS, "a process started as the matrix starts its runner and its browser has the priority %s: the browser must never be raised above a user's" % _name(seen)
    finally:
        lab.kill_tree(process.pid)
        process.wait(DEAD_MAN)


#: The creator of the measured cases, run with ``-c`` (argv: the file for its own pid, the file for the pid of its child, the class it takes). It sets its own class, starts a child with a plain ``Popen``, writes both
#: pids, prints ``STARTED`` (never the READY line of the lab) and waits until its standard input ends.
CREATOR = (
    "import os, subprocess, sys\n"
    "import psutil\n"
    "psutil.Process().nice(int(sys.argv[3]))\n"
    "child = subprocess.Popen([sys.executable, '-c', %r])\n"
    "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
    "open(sys.argv[2], 'w').write(str(child.pid))\n"
    "print('STARTED', flush=True)\n"
    "sys.stdin.read()\n" % SLEEPER
)
if WINDOWS:
    CREATOR_CLASSES = [
        pytest.param(getattr(psutil, name + "_PRIORITY_CLASS"), id=name)
        for name in ("IDLE", "BELOW_NORMAL", "NORMAL", "ABOVE_NORMAL", "HIGH")
    ]
else:
    CREATOR_CLASSES = [pytest.param(min(_own() + 1, 19), id="nice+1")]


@pytest.mark.parametrize("asked", CREATOR_CLASSES)
def test_a_plain_child_of_a_creator_has_the_class_that_the_formula_gives_for_the_class_of_its_creator(tmp_path, asked):
    pid_file, child_file = tmp_path / "creator.pid", tmp_path / "child.pid"
    creator = subprocess.Popen(
        [sys.executable, "-c", CREATOR, str(pid_file), str(child_file), str(asked)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    child = None
    try:
        assert lab.wait_for_line(creator, "STARTED", DEAD_MAN), "the creator (class asked: %s) did not say STARTED within %.0f s" % (_name(asked), DEAD_MAN)
        runner, child = int(pid_file.read_text()), int(child_file.read_text())
        creator_class = psutil.Process(runner).nice()
        assert creator_class == asked, "precondition: the creator (pid %d) asked for the class %s and has %s, so its child says nothing about the formula" % (runner, _name(asked), _name(creator_class))
        seen, wanted = psutil.Process(child).nice(), _expected_of_a_plain_process(creator_class)
        assert seen == wanted, "the plain child (pid %d) of a creator at %s has the priority %s, the formula gives %s" % (child, _name(creator_class), _name(seen), _name(wanted))
    finally:
        if creator.stdin is not None:
            creator.stdin.close()
        lab.kill_tree(creator.pid)
        if child is not None:
            lab.kill_tree(child)
        creator.wait(DEAD_MAN)
        if creator.stdout is not None:
            creator.stdout.close()


class _ReadyPrints(ast.NodeVisitor):
    """The calls ``print(...)`` and ``<something>.write(...)`` that have the READY line as a positional argument, with the function that holds each."""

    def __init__(self) -> None:
        self.found: List[Tuple[str, int]] = []
        self._functions: List[str] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._functions.append(node.name)
        self.generic_visit(node)
        self._functions.pop()

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    @staticmethod
    def _is_ready(argument: ast.expr) -> bool:
        if isinstance(argument, ast.Name):
            return argument.id == "READY_LINE"
        if isinstance(argument, ast.Attribute):
            return argument.attr == "READY_LINE"
        return isinstance(argument, ast.Constant) and argument.value == lab.READY_LINE

    def visit_Call(self, node: ast.Call) -> None:
        function = node.func
        prints = isinstance(function, ast.Name) and function.id == "print"
        writes = isinstance(function, ast.Attribute) and function.attr == "write"
        if (prints or writes) and any(self._is_ready(argument) for argument in node.args):
            self.found.append((self._functions[-1] if self._functions else "<module>", node.lineno))
        self.generic_visit(node)


def _ready_prints_of(source: str) -> List[Tuple[str, int]]:
    visitor = _ReadyPrints()
    visitor.visit(ast.parse(source))
    return visitor.found


def test_every_server_of_the_lab_says_ready_only_through_say_ready():
    places: List[Tuple[str, str, int]] = []
    unreadable: List[str] = []
    for folder in ("tests", "scripts"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            relative = path.relative_to(ROOT).as_posix()
            try:
                found = _ready_prints_of(path.read_text(encoding="utf-8"))
            except (OSError, SyntaxError, ValueError) as failure:
                unreadable.append("%s: %s: %s" % (relative, type(failure).__name__, failure))
                continue
            places += [(relative, function, line) for function, line in found]
    assert not unreadable, "a file cannot be analysed, so the search for a server that prints READY by itself is not complete: %s" % "; ".join(unreadable)
    allowed = [place for place in places if place[:2] == SAY_READY]
    others: List[str] = ["%s:%d in %s" % (relative, line, function) for relative, function, line in places if (relative, function) != SAY_READY]
    assert len(allowed) == 1, "precondition: %s must print the READY line exactly once (found %d), or this check searches for nothing; all places: %s" % ("%s in %s" % SAY_READY, len(allowed), places)
    assert not others, "a server must say READY through lab.say_ready(), which raises its priority first; these places print the READY line themselves: %s" % "; ".join(others)
