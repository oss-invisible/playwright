"""A server of the tests reads the body of a POST before it answers and closes.

THE FAULT. The page server of ``test_a_beacon_sent_as_a_context_closes_resolves_through_its_proxy`` answered a POST and closed the connection with the body still unread. A host that closes a connection whose received bytes no one has
read resets it (RFC 1122, "Closing a Connection"), and the reset can reach the client before it has read the answer: ``ConnectionAbortedError [WinError 10053]`` on Windows (run 51136277135, job 157919901678), in a test that is about
something else. Whether it happens is a matter of which of the two comes first, so it is red by chance.

THE RULE. In every handler of ``tests`` and ``scripts`` that has a ``do_POST``, that method, or one it calls, reads ``rfile``.

Known-bad input: the handler as it was. Green: the same handler that reads the body.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Dict, List, Set

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]

AS_IT_WAS = """
class Handler(BaseHTTPRequestHandler):
    def _answer(self):
        arrived.append(self.path)
        self.send_response(204)
        self.end_headers()

    do_GET = do_POST = _answer
"""
READS_THE_BODY = AS_IT_WAS.replace("        self.send_response(204)", "        self.rfile.read(int(self.headers.get('Content-Length') or 0))\n        self.send_response(204)")
READS_IT_IN_A_FUNCTION = """
def body_of(handler):
    return handler.rfile.read(int(handler.headers["Content-Length"]))

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self._answer(body_of(self))

    def _answer(self, body):
        self.send_response(204)
"""


def _functions(nodes: List[ast.stmt]) -> Dict[str, ast.AST]:
    """The functions of a body by name, an assignment of one name to another (``do_GET = do_POST = _answer``) included."""
    found: Dict[str, ast.AST] = {n.name: n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in nodes:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Name) and node.value.id in found:
            found.update({target.id: found[node.value.id] for target in node.targets if isinstance(target, ast.Name)})
    return found


def handlers_that_leave_the_body_unread(source: str) -> List[str]:
    """``<line> <class>`` of every class with a ``do_POST`` that reads ``rfile`` neither itself nor in a method or a function of the file it calls."""
    tree = ast.parse(source)
    of_the_file = _functions(tree.body)
    out: List[str] = []
    for found in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        methods = _functions(found.body)
        if "do_POST" not in methods:
            continue
        to_read: List[ast.AST] = [methods["do_POST"]]
        read: Set[ast.AST] = set()
        reads = False
        while to_read and not reads:
            node = to_read.pop()
            if node in read:
                continue
            read.add(node)
            for inner in ast.walk(node):
                if isinstance(inner, ast.Attribute) and inner.attr == "rfile":
                    reads = True
                elif isinstance(inner, ast.Attribute) and inner.attr in methods:
                    to_read.append(methods[inner.attr])
                elif isinstance(inner, ast.Name) and inner.id in of_the_file:
                    to_read.append(of_the_file[inner.id])
        if not reads:
            out.append("%d %s" % (found.lineno, found.name))
    return out


def test_the_check_names_a_handler_that_answers_a_post_with_its_body_unread_and_no_other():
    assert handlers_that_leave_the_body_unread(AS_IT_WAS) == ["2 Handler"]
    assert handlers_that_leave_the_body_unread(READS_THE_BODY) == []
    assert handlers_that_leave_the_body_unread(READS_IT_IN_A_FUNCTION) == []


def test_every_server_of_the_tests_that_takes_a_post_reads_its_body():
    files = [path for folder in ("tests", "scripts") for path in sorted((ROOT / folder).rglob("*.py")) if path != Path(__file__).resolve()]
    with_a_post = [path for path in files if "do_POST" in path.read_text(encoding="utf-8")]
    assert len(with_a_post) >= 15, "the check read almost nothing: %s" % with_a_post
    unread = ["%s:%s" % (path.relative_to(ROOT).as_posix(), handler) for path in with_a_post for handler in handlers_that_leave_the_body_unread(path.read_text(encoding="utf-8"))]
    assert unread == [], "a handler answers a POST and leaves its body unread, so its connection can be reset before the client has the answer: %s" % unread
