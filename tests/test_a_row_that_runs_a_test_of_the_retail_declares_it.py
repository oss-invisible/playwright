"""A row of ``ci/required-suites.json`` says which of its systems need the retail Firefox 162.0.2: ``needs_retail``, checked against the tests of the row.

THE KNOWN-BAD INPUT. The engine's gate installed the retail build for rows written by hand in its workflow, so a new test that asked for it in another row was
red only in a candidate (two files of ``wrapper.e2e.suite.windows.2``, found before the build). The gate now reads this field, and this test holds it to the files:

  * a row whose files ask for the retail on a system declares that system (red otherwise), and
  * a row that declares a system has a file that asks for it there (red otherwise).

WHAT ASKS. The entry points are read from the helpers, never from a list here: a module-level function of ``tests/_*.py`` asks when it calls
``retail_executable`` or reads ``INVPW_RETAIL_FIREFOX``, or calls a function that asks; a method of a class of a helper counts by its name, so ``lab.trust_model()`` asks
(``main``, a script's entry point, and the ``__`` methods are not followed). A test
file asks when it uses one of those names (an import alone is not a use). A use inside ``if ... == "windows":`` or ``== "win32":`` asks on Windows only.

The rows ``wrapper.e2e.dualstack.*`` are left out: the gate installs the retail build for the whole family.
"""
import ast
import json
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent
REQUIRED = TESTS.parent / "ci" / "required-suites.json"
VARIABLE = "INVPW_RETAIL_FIREFOX"
ROOT_NAME = "retail_executable"
WINDOWS = ("windows", "win32")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _names_called(function: ast.AST, modules: Set[str]) -> Set[str]:
    """The functions a function calls (by name, or as ``helper_module.name``), and the retail entry point when it reads the variable."""
    called = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Call):
            target = node.func
            if isinstance(target, ast.Name):
                called.add(target.id)
            elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id in modules:
                called.add(target.attr)
        elif isinstance(node, ast.Constant) and node.value == VARIABLE:
            called.add(ROOT_NAME)
    return called


def entry_points(helpers: Dict[str, str]) -> Set[str]:
    """The names of the module-level functions of the helpers that reach the retail build."""
    functions = []
    for text in helpers.values():
        tree = ast.parse(text)
        modules = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        modules |= {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names if a.name in helpers}
        defined = list(tree.body) + [m for c in tree.body if isinstance(c, ast.ClassDef) for m in c.body]
        functions += [(n.name, _names_called(n, modules)) for n in defined if isinstance(n, FUNCTIONS) and n.name != "main" and not n.name.startswith("__")]
    asking = {ROOT_NAME}
    while True:
        more = {name for name, called in functions if name not in asking and called & asking}
        if not more:
            return asking
        asking |= more


def _is_windows_branch(test: ast.expr) -> bool:
    return any(isinstance(n, ast.Compare) and isinstance(n.ops[0], ast.Eq)
               and any(isinstance(c, ast.Constant) and c.value in WINDOWS for c in n.comparators) for n in ast.walk(test))


def systems_asked(text: str, asking: Set[str]) -> Set[str]:
    """The systems on which a test file asks for the retail build."""
    found: Set[str] = set()

    def visit(node: ast.AST, windows_only: bool) -> None:
        if isinstance(node, ast.If) and _is_windows_branch(node.test):
            visit(node.test, windows_only)
            for child in node.body:
                visit(child, True)
            for child in node.orelse:
                visit(child, windows_only)
            return
        used = (node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute)
                else ROOT_NAME if isinstance(node, ast.Constant) and node.value == VARIABLE else None)
        if used in asking:
            found.update(("windows",) if windows_only else ("linux", "windows"))
        for child in ast.iter_child_nodes(node):
            visit(child, windows_only)

    visit(ast.parse(text), False)
    return found


def problems(rows: List[dict], helpers: Dict[str, str], read: Callable[[str], Optional[str]]) -> List[str]:
    """One line per e2e row whose ``needs_retail`` is not the systems of the row on which its files ask for the retail build."""
    asking = entry_points(helpers)
    bad = []
    for row in rows:
        if not row["id"].startswith("wrapper.e2e.") or row["id"].startswith("wrapper.e2e.dualstack."):
            continue
        systems: Set[str] = set()
        for name in sorted({entry.split("::")[0] for entry in row["tests"]}):
            text = read(name)
            if text is not None:
                systems |= systems_asked(text, asking)
        wanted = sorted(systems & set(row["os"]))
        field = row.get("needs_retail") or []
        declared = sorted(row["os"] if field is True else field)
        if wanted != declared:
            bad.append("%s: needs_retail is %s, its files ask for the retail Firefox on %s" % (row["id"], declared, wanted))
    return bad


def _read(name: str) -> Optional[str]:
    path = TESTS.parent / name
    return path.read_text(encoding="utf-8") if path.is_file() else None


def test_every_row_declares_the_systems_on_which_its_files_ask_for_the_retail():
    helpers = {p.stem: p.read_text(encoding="utf-8") for p in TESTS.glob("_*.py")}
    rows = json.loads(REQUIRED.read_text(encoding="utf-8"))
    assert problems(rows, helpers, _read) == []


HELPERS = {
    "_reference": "def retail_executable():\n    return 'x'\n\ndef twin():\n    return retail_executable()\n\ndef main():\n    retail_executable()\n",
    "_lab": "import _reference as reference\n\ndef page():\n    return reference.twin()\n\nclass Lab:\n    def model(self):\n        return reference.retail_executable()\n",
}


def _row(**over):
    row = {"id": "wrapper.e2e.one", "os": ["linux", "windows"], "tests": ["tests/test_one.py"]}
    row.update(over)
    return row


@pytest.mark.parametrize("text, systems", [
    ("from _reference import retail_executable\nretail_executable()\n", ["linux", "windows"]),
    ("from _lab import page\ndef test_one():\n    page()\n", ["linux", "windows"]),
    ("def test_one():\n    if OS_NAME == 'windows':\n        twin()\n", ["windows"]),
    ("def test_one():\n    if sys.platform == 'win32':\n        pass\n    else:\n        twin()\n", ["linux", "windows"]),
    ("import os\nos.environ['INVPW_RETAIL_FIREFOX']\n", ["linux", "windows"]),
    ("from _reference import retail_executable\n", []),
    ("from _lab import Lab\ndef test_one():\n    Lab()\n    main()\n", []),
    ("def test_one(lab):\n    lab.model()\n", ["linux", "windows"]),
])
def test_the_systems_a_file_asks_on_are_read_from_its_uses(text, systems):
    assert sorted(systems_asked(text, entry_points(HELPERS))) == systems


def test_a_row_that_does_not_declare_the_retail_its_file_asks_for_is_named():
    read = lambda name: "twin()\n"
    assert problems([_row()], HELPERS, read) == ["wrapper.e2e.one: needs_retail is [], its files ask for the retail Firefox on ['linux', 'windows']"]
    assert problems([_row(needs_retail=["linux", "windows"])], HELPERS, read) == []


def test_a_row_that_declares_a_retail_no_file_asks_for_is_named():
    assert problems([_row(needs_retail=["linux"])], HELPERS, lambda name: "pass\n") == [
        "wrapper.e2e.one: needs_retail is ['linux'], its files ask for the retail Firefox on []"]
