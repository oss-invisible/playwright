"""Every wait of the server says so first, through `juggler.waiting`, on the thread that is about to wait.

The reply of a call keeps a place on the way out from where the engine answered the last command of the call (`way_out.Answer`), and the
place holds back what the engine says after. A call that waits for anything with that place held holds back what may be the very thing it
waits for, so it gives the place up when it says that it is going to wait. A wait that says nothing is a place held across it: this reads
every source of the package for one, but the client the package vendors (`_pw`), which runs on the other side of the way out. The watch of
the suite (`_place_watch.py`) sees the waits a test runs into; this sees the ones nobody runs."""
from __future__ import annotations

import ast
import pathlib

import pytest

import invisible_playwright

pytestmark = pytest.mark.unit

PACKAGE = pathlib.Path(invisible_playwright.__file__).parent
#: The names a wait is called by, beside a thread's `join` and a queue's `get` (`_is_wait`).
#: The methods of `Lifecycle` that give a `Wait`.
LIFECYCLE_WAITS = {"state_wait", "new_navigation_wait"}
WAITS = {"sleep", "wait", "wait_for", "acquire", "result", "WaitForSingleObject", "communicate", "recv", "select"}

_PENDING = "`PendingReply.wait`, which says it itself"
_ANNOUNCED = "`Announcements.wait_for`, which says it itself (`waiting.Sleeps`)"
_LOOP = "a thread between two of its jobs: no call runs on it"
#: The waits that say nothing themselves, by file and function, with the reason. A wait is added to the server with its saying, not here.
UNSAID = {
    ("_juggler/_threads.py", "_loop"): _LOOP,
    ("_juggler/_threads.py", "_run"): _LOOP,
    ("_juggler/dispatcher.py", "say"): _ANNOUNCED,
    ("_juggler/memprobe.py", "_run"): "the thread of the memory probe: no call runs on it",
    ("_juggler/pointer.py", "sleep"): "the clock of a stroke: the core's `Stroke.hold_until` says it before it calls it",
    ("_juggler/remote.py", "pump"): "a coroutine of the event loop, which holds no place",
    ("_juggler/remote.py", "start"): "the start of the remote server, before it has a client",
    ("_juggler/remote.py", "_main"): "a coroutine of the event loop, which holds no place",
    ("_juggler/remote.py", "_work"): "before the call of the message runs, and between two messages",
    ("_juggler/remote.py", "close"): "the end of the remote server: no call of a client runs on the thread",
    ("_juggler/remote.py", "watch"): "the thread that watches the process: no call runs on it",
    ("_juggler/server.py", "events_owed"): _ANNOUNCED,
    ("_juggler/server.py", "_await_file_chooser_subscription"): _PENDING,
    ("_juggler/server.py", "_close_ended"): _PENDING + "; the wait after it says so",
    ("_juggler/server.py", "gated_dispatch"): "the reader of the pipe: no call runs on it",
    ("_juggler/steps.py", "settle"): "a reply that is already there",
    ("_juggler/steps.py", "_loop"): _LOOP,
    ("_juggler/steps.py", "wait"): "a thread of the pool, which waits for a turn and then posts to the line: no call runs on it",
    ("_juggler/steps.py", "wait_then_ready"): "a thread of the pool that waits before an answer is said: no place is taken by then",
    ("_juggler/transport.py", "wait"): "before the call of the message runs",
    ("_juggler/transport.py", "_join_workers"): "the stop of the transport: no call runs on the thread",
    ("_juggler/transport.py", "_work"): _LOOP,
}


def _called(node: ast.Call) -> str:
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _is(node: ast.AST, value: object) -> bool:
    return isinstance(node, ast.Constant) and node.value is value


def _is_wait(node: ast.Call) -> bool:
    name = _called(node)
    if name == "join":
        # A thread's `join` takes nothing, a `timeout` or a number; a joined string always has an argument that is not a number.
        return (all(k.arg == "timeout" for k in node.keywords)
                and all(isinstance(a, ast.Constant) and isinstance(a.value, (int, float)) for a in node.args))
    if name == "get":
        # A queue's `get` takes nothing, or how long. A dict's names a key, and a context variable is a constant, in capitals.
        return (isinstance(node.func, ast.Attribute) and not node.args
                and all(k.arg in ("block", "timeout") for k in node.keywords)
                and not ast.unparse(node.func.value).split(".")[-1].isupper())
    if name == "acquire" and any(k.arg == "blocking" and _is(k.value, False) for k in node.keywords):
        return False
    # `wait(0)` reads what is there and waits for nothing.
    if name == "wait" and len(node.args) == 1 and isinstance(node.args[0], ast.Constant) and node.args[0].value == 0:
        return False
    return name in WAITS


def _waits_of(source: pathlib.Path):
    """(function, line of the wait, whether it is said), for every wait of a module. Said: an `about_to_wait` of that function stands
    before it, or it is the `sleep` of a `waiting.Sleeps` made in that function, which says it itself, or the `result` of a wait of the
    lifecycle made there (`with ... as wait`), which says it itself when it sleeps (`Wait.result`, held by the core's own test)."""
    for function in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls, sleeps, lifecycle_waits, todo = [], set(), set(), list(function.body)
        while todo:
            node = todo.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue                       # read on its own
            if isinstance(node, ast.Call):
                calls.append(node)
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
            if targets and isinstance(node.value, ast.Call) and _called(node.value) == "Sleeps":
                sleeps.update(ast.unparse(target) for target in targets)
            if isinstance(node, ast.withitem) and isinstance(node.context_expr, ast.Call) \
                    and _called(node.context_expr) in LIFECYCLE_WAITS and node.optional_vars is not None:
                lifecycle_waits.add(ast.unparse(node.optional_vars))
            todo.extend(ast.iter_child_nodes(node))
        said = [c.lineno for c in calls if _called(c) == "about_to_wait"]
        for call in calls:
            if _is_wait(call):
                receiver = ast.unparse(call.func.value) if isinstance(call.func, ast.Attribute) else None
                slept = _called(call) == "sleep" and receiver in sleeps
                awaited = _called(call) == "result" and receiver in lifecycle_waits
                yield function.name, call.lineno, slept or awaited or any(line < call.lineno for line in said)


def test_every_wait_of_the_server_says_so_before_it_waits():
    silent, exempted = [], set()
    for source in sorted(PACKAGE.rglob("*.py")):
        name = source.relative_to(PACKAGE).as_posix()
        if name.startswith("_pw/"):
            continue
        for function, line, said in _waits_of(source):
            if said:
                continue
            if (name, function) in UNSAID:
                exempted.add((name, function))
            else:
                silent.append("%s:%d in %s" % (name, line, function))
    assert not silent, "a wait that the reply of its call does not hear of: %s" % ", ".join(sorted(silent))
    assert exempted == set(UNSAID), "an exemption no wait needs: %s" % sorted(set(UNSAID) - exempted)
