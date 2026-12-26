"""Where a test or a script identifies something by a number the system gives again.

A port, a process, a thread and the ``id()`` of an object are free again as soon as their owner ends, so a
reading assigned "to the number" sometimes belongs to somebody else (``rules/test.md``). Five forms are found:

* ``id``            a call of ``id()``;
* ``pid-exists``    ``psutil.pid_exists``, called or handed on: is *a* process there, not *that* process;
* ``by-number``     ``os.kill(n, ...)``, ``os.killpg(n, ...)`` or a method called straight on ``psutil.Process(n)``:
                    the object made and used in one expression pins no birth time. A ``Process`` that is kept does;
* ``thread-number`` ``get_ident()``, ``get_native_id()``, ``.native_id``, or ``.ident`` of a thread gathered
                    into a set, a dict, a list or a key;
* ``port-alone``    a comparison on the port of one end of a connection (``laddr.port``, ``raddr.port``).

Not found, and left to the review: a port or a pid kept as a key or in a set, or compared (most numbers of a
table are one or the other, and no name tells them apart); ``psutil.Process(pid=n)``; ``id`` handed on
(``map(id, ...)``, ``key=id``); ``psutil`` or ``Process`` imported under another name; the ``.ident`` of a thread
whose name does not say thread.

An occurrence that is right (the object is held for as long as the number is used, the number is the test's
own child not yet waited for) is listed in ``gates/identity_by_number_exceptions.json`` with its count and why.
"""
from __future__ import annotations

import ast
import collections
from pathlib import Path
from typing import Counter, Iterable, Tuple

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("tests", "scripts")
EXCEPTIONS = ROOT / "tests" / "gates" / "identity_by_number_exceptions.json"


def _name(node: ast.AST) -> str:
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""


def _is_process_of_a_number(node: ast.AST) -> bool:
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "Process"
            and _name(node.func.value) == "psutil" and bool(node.args) and not _of_this_process(node))


def _is_a_thread(owner: ast.AST) -> bool:
    """``.ident`` is also the number of a DNS question, so only a name that says thread counts, ``current_thread()`` included."""
    name = _name(owner.func) if isinstance(owner, ast.Call) else _name(owner)
    return name == "t" or "thread" in name.lower()


def _of_this_process(node: ast.Call) -> bool:
    """``psutil.Process(os.getpid())``: the number of the process that asks cannot be anybody else's."""
    first = node.args[0]
    return isinstance(first, ast.Call) and _name(first.func) == "getpid"


def _gathered(tree: ast.AST) -> Iterable[ast.AST]:
    """The expressions whose value goes into a collection or is a key."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.SetComp, ast.ListComp, ast.GeneratorExp)):
            yield node.elt
        elif isinstance(node, ast.DictComp):
            yield node.key
        elif isinstance(node, (ast.Set, ast.List)):
            yield from node.elts
        elif isinstance(node, ast.Subscript):
            yield node.slice
        elif isinstance(node, ast.Call) and _name(node.func) in ("add", "append"):
            yield from node.args


def occurrences(source: str) -> Iterable[Tuple[str, int]]:
    """(rule, line) for every identity by number in ``source``."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            leaf = _name(node.func)
            if leaf == "id" and isinstance(node.func, ast.Name):
                yield "id", node.lineno
            elif leaf in ("get_ident", "get_native_id"):
                yield "thread-number", node.lineno
            elif leaf in ("kill", "killpg") and isinstance(node.func, ast.Attribute) and _name(node.func.value) == "os":
                yield "by-number", node.lineno
            if isinstance(node.func, ast.Attribute) and _is_process_of_a_number(node.func.value):
                yield "by-number", node.lineno
        elif isinstance(node, (ast.Name, ast.Attribute)) and _name(node) == "pid_exists":      # called, or handed on to be called
            yield "pid-exists", node.lineno
        elif isinstance(node, ast.Attribute) and node.attr == "native_id":
            yield "thread-number", node.lineno
        elif isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            if any(isinstance(s, ast.Attribute) and s.attr == "port" and _name(s.value) in ("laddr", "raddr") for s in sides):
                yield "port-alone", node.lineno
    compared = [s for n in ast.walk(tree) if isinstance(n, ast.Compare) and not any(isinstance(c, ast.Constant) and c.value is None for c in n.comparators)
                for s in (n.left, *n.comparators)]
    for expression in [*_gathered(tree), *compared]:
        for node in ast.walk(expression):
            if isinstance(node, ast.Attribute) and node.attr == "ident" and _is_a_thread(node.value):
                yield "thread-number", node.lineno


def counts(root: Path = ROOT) -> Counter[Tuple[str, str]]:
    found: Counter[Tuple[str, str]] = collections.Counter()
    for folder in FOLDERS:
        for path in sorted((root / folder).rglob("*.py")):
            for rule, _ in occurrences(path.read_text(encoding="utf-8")):
                found[(path.relative_to(root).as_posix(), rule)] += 1
    return found
