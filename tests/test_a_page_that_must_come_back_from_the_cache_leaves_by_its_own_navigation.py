"""A test that needs a page back from the back-forward cache leaves that page by its own navigation, not by ``goto``.

Firefox may refuse the cache for a page left by a ``goto``, the retail one too: the parent starts that navigation, and it may ask whether the page can be kept before it knows that the one
request left in the page's loadgroup is that same navigation (``tests/_bfcache_evidence.py``). The page is then built again, with nothing wrong in the product, and a test that asked for a
restore is red now and then: one was, in a round of ``main`` (job 157880027513). After the page's own ``location.href`` the parent knows the request from the start.

What is read, with ``ast``: every ``.py`` file of ``tests/`` that reads whether a page came back from the cache (it compares something ``persisted``, or calls ``decide_outcome``). In such a
file a function that goes back, itself or through a function of the same file, leaves the page after its last ``goto`` with ``leave_by_its_own_navigation``. Green without it: a function that
judges both outcomes of a ``goto`` (``decide_outcome`` with a ``may_reload`` that is not ``False``).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent
LEAVE = "leave_by_its_own_navigation"
FIX = ("leave it with `%s` (tests/_bfcache_evidence.py): Firefox may refuse the cache for a page left by `goto`, and the test is then red with nothing wrong in the product. A test about the "
       "navigation of the client judges both outcomes: `decide_outcome(..., may_reload=...)`" % LEAVE)


def _called(node: ast.Call) -> str:
    """The name of what a call calls: ``goto`` of ``page.goto(...)``."""
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")


def _calls(node: ast.AST) -> list:
    """(line, name) of every call below ``node``, in the order of the source."""
    return [(line, name) for line, _, name in sorted((call.lineno, call.col_offset, _called(call)) for call in ast.walk(node) if isinstance(call, ast.Call))]


def _reads_whether_a_page_came_back(tree: ast.AST) -> bool:
    return any(isinstance(node, ast.Call) and _called(node) == "decide_outcome"
               or isinstance(node, ast.Compare) and any(isinstance(part, ast.Constant) and part.value == "persisted" for part in ast.walk(node))
               for node in ast.walk(tree))


def _judges_both_outcomes(function: ast.AST) -> bool:
    return any(word.arg == "may_reload" and not (isinstance(word.value, ast.Constant) and word.value.value is False)
               for node in ast.walk(function) if isinstance(node, ast.Call) for word in node.keywords)


def left_by_goto(source: str) -> list:
    """(line of the ``goto``, function) of every function that leaves by ``goto`` a page it needs back from the cache."""
    tree = ast.parse(source)
    if not _reads_whether_a_page_came_back(tree):
        return []
    functions = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    back = {"go_back"} | {function.name for function in functions if "go_back" in [name for _, name in _calls(function)]}
    found = []
    for function in functions:
        gone = None                              # the line of the `goto` the page was last left with
        for line, name in _calls(function):
            if name == "goto":
                gone = line
            elif name == LEAVE:
                gone = None
            elif name in back and gone is not None:
                if not _judges_both_outcomes(function):
                    found.append((gone, function.name))
                break
    return found


def test_a_test_that_needs_the_page_back_leaves_it_by_its_own_navigation():
    found = ["%s:%d: `%s` leaves the page with `goto` and then goes back to it, in a file that reads whether the page came back from the cache. How to fix: %s"
             % (path.relative_to(TESTS.parent).as_posix(), line, function, FIX)
             for path in sorted(TESTS.rglob("*.py")) if "__pycache__" not in path.parts
             for line, function in left_by_goto(path.read_text(encoding="utf-8"))]
    assert not found, "\n".join(found)


# The function the red round of main left the page with, without its texts.
OLD_SEQUENCE = '''def _leave_the_top_and_come_back(page, loop):
    page.goto(loop["top_shown"], wait_until="load")
    page.goto(loop["plain"], wait_until="load")
    page.go_back(wait_until="load")
    assert wait_for(page, lambda: any(r["query"]["persisted"] == ["true"] for r in loop["reports"]))
'''


@pytest.mark.parametrize("source, lines", [
    (OLD_SEQUENCE, [3]),
    ("def back(page):\n    page.go_back()\n\ndef case(page, away):\n    page.goto(away)\n    back(page)\n    assert decide_outcome(read(page), may_reload=False) == 'restored'\n", [5]),
    ("async def case(page, away):\n    await page.goto(away)\n    await page.go_back()\n    decide_outcome(await read(page), False)\n", [2]),
], ids=["the old sequence", "through a function of the file", "async"])
def test_a_page_left_by_goto_is_red_where_it_must_come_back(source, lines):
    assert [line for line, _ in left_by_goto(source)] == lines


@pytest.mark.parametrize("source", [
    OLD_SEQUENCE.replace('page.goto(loop["plain"], wait_until="load")', LEAVE + '(page, loop["plain"])'),
    "def case(page, away, how):\n    page.goto(away)\n    page.go_back()\n    decide_outcome(read(page), may_reload=(how == 'goto'))\n",
    "def case(page, away):\n    page.goto(away)\n    page.go_back()\n    assert page.url\n",
    "def case(page, away):\n    page.goto(away)\n    assert read(page)['persisted'] == ['false']\n",
], ids=["left by its own navigation", "both outcomes judged", "the cache is not read", "nobody goes back"])
def test_a_page_that_may_be_built_again_is_green(source):
    assert left_by_goto(source) == []
