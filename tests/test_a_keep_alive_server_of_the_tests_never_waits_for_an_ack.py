"""A server of the tests that keeps a connection open sends its answers without waiting for the client's ACK.

`BaseHTTPRequestHandler` writes the headers and the body of an answer in two sends. On a kept-alive connection Nagle's algorithm holds the second one until the
client acknowledges the first, and the client's delayed ACK makes that about 40 ms on Linux: 100 requests one after the other took 4374 ms instead of 306 on the
stock Firefox (run 52420120182), and a job ran into its 600 s. Real web servers set TCP_NODELAY (see `_tcp_nodelay`), so every handler that speaks HTTP/1.1 sets
`disable_nagle_algorithm = True` in its own class body. A time read from a server that does not is the server's, not the browser's.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCANNED = ("tests", "scripts")


def _targets(node):
    if isinstance(node, ast.Assign):
        return node.targets, node.value
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        return [node.target], node.value
    return [], None


def _named(target):
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return None


def faults(source: str):
    """``[(line, what)]`` of every way ``source`` makes a server keep a connection open with Nagle's algorithm on."""
    tree = ast.parse(source)
    found = []
    in_a_class_body = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        speaks, quiet = [], False
        for statement in node.body:
            targets, value = _targets(statement)
            for name in map(_named, targets):
                literal = value.value if isinstance(value, ast.Constant) else value
                if name == "protocol_version":
                    in_a_class_body.add(statement)
                    if literal != "HTTP/1.0":
                        speaks.append(statement.lineno)
                elif name == "disable_nagle_algorithm":
                    quiet = literal is True
        if not quiet:
            found += [(line, "class %s speaks HTTP/1.1 and does not set disable_nagle_algorithm = True" % node.name) for line in speaks]
    for node in ast.walk(tree):
        targets, value = _targets(node)
        for name in map(_named, targets):
            if name == "protocol_version" and node not in in_a_class_body:
                found.append((node.lineno, "protocol_version set outside a class body, where this check cannot read the handler"))
            if name == "disable_nagle_algorithm" and not (isinstance(value, ast.Constant) and value.value is True):
                found.append((node.lineno, "disable_nagle_algorithm set to something else than True"))
        if isinstance(node, ast.Dict):
            found += [(key.lineno, "protocol_version given in a dict (a class made by type()), where this check cannot read the handler")
                      for key in node.keys if isinstance(key, ast.Constant) and key.value == "protocol_version"]
    return sorted(found)


def test_every_server_of_the_tests_that_speaks_http_1_1_sends_without_waiting_for_an_ack():
    here = Path(__file__).name
    files = [path for folder in SCANNED for path in sorted((ROOT / folder).rglob("*.py")) if path.name != here]
    assert len(files) > 100
    red = ["%s:%d %s" % (path.relative_to(ROOT).as_posix(), line, what) for path in files for line, what in faults(path.read_text(encoding="utf-8"))]
    assert red == []


def test_the_check_reads_every_way_of_keeping_a_connection_open_with_nagle_on():
    nagle = "class H(BaseHTTPRequestHandler):\n    protocol_version = 'HTTP/1.1'\n"
    assert [line for line, _ in faults(nagle)] == [2]
    assert faults(nagle + "    disable_nagle_algorithm = True\n") == []
    assert faults("class H(BaseHTTPRequestHandler):\n    disable_nagle_algorithm = True\n    protocol_version: str = 'HTTP/1.1'\n") == []
    assert [line for line, _ in faults("class H(BaseHTTPRequestHandler):\n    protocol_version = VERSION\n")] == [2]
    assert faults("class H(BaseHTTPRequestHandler):\n    protocol_version = 'HTTP/1.0'\n") == []
    assert len(faults(nagle + "    disable_nagle_algorithm = False\n")) == 2
    assert len(faults("class H(Kept):\n    disable_nagle_algorithm = False\n")) == 1
    assert [line for line, _ in faults("def serve(handler):\n    handler.protocol_version = 'HTTP/1.1'\n")] == [2]
    assert [line for line, _ in faults("H = type('H', (Base,), {'protocol_version': 'HTTP/1.1'})\n")] == [1]
