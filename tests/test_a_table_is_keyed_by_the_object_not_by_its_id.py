"""No file of tests/ uses `id(x)` as the key of a table: the key is the object itself.

`id()` is an address, and an address is the identity of an object only while the object is alive. From Python 3.13 the allocator hands the address of a freed
object to the next one that is made at once, so a table keyed by `id(x)` that holds `x` only by its address can find two different objects under one key:
`Heard.open` of tests/fakeweb/profile_p2.py lost the entry of a request when a temporary `Req` of the next scenario step took its address
(`test_another_request_open_besides_the_lost_one_is_hung`, red on 3.13 and 3.14). A table keyed by the object itself (`self.open[request]`, as profile_p4 does) keeps the
object alive for as long as the key is there and cannot meet that address again. The rule does not look at what `x` is called: a rule that read the names (`request`,
`page`) would be got round by a new name.

What is scanned, with `ast`, in every `.py` of tests/ (helpers and fakeweb included): `id(x)`, with `x` any one expression, used as

* the key of a subscript (`flights[id(request)] = ...`, `del flights[id(page)]`, `seen[id(a), 1]`);
* the first argument of `pop`, `get`, `setdefault`, `add`, `discard`, `remove` or `__contains__`;
* the left side of `in` / `not in` (`id(node) in docstrings`);
* a key of a dict display or comprehension, an element of a set display or comprehension.

What is not a key and is left alone: an `id(x)` written as a value, to name an object in a log (`entry.update(req=id(request))`, `{"page": id(page)}`) or in a path, which looks nothing up.
Every finding is named with its file, its line and the correction. The scan is proved on small synthetic sources of its own: the forbidden forms are found at their line,
with names that have nothing to do with a request, and the correct forms are not.

Known-bad input: `self.open[id(request)] = request.url`, `flights.pop(id(page), None)`, `id(conn) in piped`, `seen.add(id(node))`. The green case is `self.open[request] = request.url`.
"""
from __future__ import annotations

import ast
import pathlib
from typing import Dict, List, NamedTuple

import pytest

pytestmark = pytest.mark.unit

TESTS = pathlib.Path(__file__).resolve().parent
THE_RULE = ("a table is keyed by the object, not by id(object): the allocator reuses the address of a freed object (Python 3.13 and later at once), "
            "so two objects can share one key")
FIX = "key it by the object itself (`table[x]`, `table.pop(x, None)`, `x in table`)"

#: The methods whose first argument is a key.
KEY_METHODS = frozenset({"pop", "get", "setdefault", "add", "discard", "remove", "__contains__"})

class Finding(NamedTuple):
    line: int
    what: str
    text: str


def _is_id_of_something(node: ast.AST) -> bool:
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "id"
            and len(node.args) == 1 and not node.keywords and not isinstance(node.args[0], ast.Starred))


def _use(node: ast.AST, parent: ast.AST, grandparent: ast.AST) -> str:
    """How `parent` uses the `id(x)` that is `node`, as a key; "" when it is not a key."""
    if isinstance(parent, ast.Subscript) and parent.slice is node:
        return "the key of a subscript"
    if isinstance(parent, ast.Tuple) and isinstance(grandparent, ast.Subscript) and grandparent.slice is parent:
        return "a part of the key of a subscript"
    if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Attribute) and parent.func.attr in KEY_METHODS and parent.args and parent.args[0] is node:
        return "the key given to `%s`" % parent.func.attr
    if isinstance(parent, ast.Compare) and parent.left is node and any(isinstance(op, (ast.In, ast.NotIn)) for op in parent.ops):
        return "the left side of an `in` test"
    if isinstance(parent, ast.Dict) and any(key is node for key in parent.keys):
        return "a key of a dict display"
    if isinstance(parent, ast.Set):
        return "an element of a set display"
    if isinstance(parent, ast.DictComp) and parent.key is node:
        return "the key of a dict comprehension"
    if isinstance(parent, ast.SetComp) and parent.elt is node:
        return "the element of a set comprehension"
    return ""


def scan(source: str) -> List[Finding]:
    """Every `id(x)` of ``source`` used as a key, in the order of the lines."""
    tree = ast.parse(source)
    parents: Dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    findings: List[Finding] = []
    for node in ast.walk(tree):
        if _is_id_of_something(node):
            parent = parents[node]
            use = _use(node, parent, parents.get(parent))
            if use:
                findings.append(Finding(node.lineno, "id(x) used as " + use, ast.get_source_segment(source, parent) or ""))
    return sorted(findings, key=lambda f: (f.line, f.what))


def _files() -> List[pathlib.Path]:
    return sorted(p for p in TESTS.rglob("*.py") if "__pycache__" not in p.parts)


def _shown(path: pathlib.Path) -> str:
    return path.relative_to(TESTS.parent).as_posix() if path.is_absolute() and TESTS.parent in path.parents else path.as_posix()


def line_of(path: pathlib.Path, finding: Finding) -> str:
    """The finding as one line: file, line, what it is, the correction."""
    return "%s:%d: %s (%s): %s" % (_shown(path), finding.line, finding.what, finding.text, FIX)


def test_no_file_of_the_tests_keys_a_table_by_the_id_of_an_object():
    files = _files()
    names = {p.relative_to(TESTS).as_posix() for p in files}
    assert len(files) > 100 and {"fakeweb/profile_p2.py", "fakeweb/profile_p4.py", "_goto_progress.py", "_moving_page.py"} <= names, \
        "the scan does not read the files it should read: %d files" % len(files)
    problems: List[str] = []
    for path in files:
        for finding in scan(path.read_text(encoding="utf-8")):
            problems.append(line_of(path, finding))
    assert not problems, "\n".join(problems) + "\n" + THE_RULE


# -------------------------------------------------------------------------------------------------------------- the scan, on small sources of its own
#: Known-bad sources and the line the scan must name; known-good sources it must leave alone.
BAD = [
    ("def f(request):\n    self.open[id(request)] = request.url\n", 2),
    ("flights.pop(id(request), None)\n", 1),
    ("_SENT.get(id(page), frozenset())\n", 1),
    ("flights.setdefault(id(thing), Flight(thing)).state = 1\n", 1),
    ("if id(conn) in piped:\n    pass\n", 1),
    ("if id(node) not in docstrings:\n    pass\n", 1),
    ("seen.add(id(obj))\n", 1),
    ("seen.discard(id(self.sock))\n", 1),
    ("seen.remove(id(items[0]))\n", 1),
    ("del flights[id(r)]\n", 1),
    ("via[id(sock)]\n", 1),
    ("via[id(sock), 1] = 2\n", 1),
    ("table = {id(s): via_of(s) for s in sockets}\n", 1),
    ("table = {id(n.body[0].value) for n in nodes}\n", 1),
    ("table = {id(a): 1, 2: 3}\n", 1),
    ("table = {id(x), 1}\n", 1),
]
GOOD = [
    "self.open[request] = request.url\n",
    "flights.pop(request, None)\n",
    "_SENT.get(page, frozenset())\n",
    "flights.setdefault(thing, Flight(thing)).state = 1\n",
    "if conn in piped:\n    pass\n",
    "if node not in docstrings:\n    pass\n",
    "seen.add(obj)\n",
    "table = {s: via_of(s) for s in sockets}\n",
    "table = {n.body[0].value for n in nodes}\n",
    "entry.update(req=id(request), type=request.resource_type)\n",     # a name in a log: nothing is looked up by it
    "entry = {'req': id(request), 'page': id(page)}\n",
    "log.append(id(page))\n",
    "path = tmp_path / str(id(logs))\n",
    "name = '%d' % id(obj)\n",
    "flights.pop(id(request, 1), None)\n",                            # not the builtin with one argument
    "x.id(request) in flights\n",                                      # a method called id, not the builtin
]


def test_the_scan_names_every_form_of_a_table_keyed_by_an_id():
    for source, line in BAD:
        found = scan(source)
        assert [f.line for f in found] == [line], "the scan should name line %d, and only it, in:\n%s\nit named: %s" % (line, source, found)


def test_the_scan_leaves_the_tables_keyed_by_the_object_and_the_ids_written_as_values_alone():
    for source in GOOD:
        assert scan(source) == [], "the scan named a form that keys by the object or writes an id as a value, in:\n%s" % source


def test_a_finding_says_the_file_the_line_the_rule_and_the_correction():
    source = "class Heard:\n    def start(self, request):\n        self.open[id(request)] = request.url\n"
    found = scan(source)
    assert len(found) == 1, found
    line = line_of(pathlib.Path("fakeweb/profile_p2.py"), found[0])
    assert line.startswith("fakeweb/profile_p2.py:3: id(x) used as the key of a subscript (self.open[id(request)]): "), line
    assert "table[x]" in line and "address" in THE_RULE, line
