"""Every e2e file and shared helper of the tests that opens a popup with a click takes away the 5 s clock of the gesture, or opens the popup with the keyboard.

A page may open a popup only for 5 s after the PRESS of the mouse (``_waits.GESTURE_NEVER_EXPIRES``), so a browser that stands still between the
press and the release makes no popup and the test judges the machine (runs 51046901633 and 51057818494). A file is safe when it names
``GESTURE_NEVER_EXPIRES`` or ``open_by_key``, or its tests take the ``browser`` fixture of ``conftest.py``, which runs with that preference.

LIMIT: the check reads a file, not a launch: a file that names one of them for one browser and clicks a popup in another passes.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

HERE = Path(__file__).resolve().parent
OPENS = ("window.open(", "target=_blank", "target='_blank'", "target=\"_blank\"")
SAFE = ("GESTURE_NEVER_EXPIRES", "open_by_key")


def judged_by_the_clock(source: str) -> bool:
    """A click and a page that opens a popup, with nothing that takes the clock away (docstrings and comments are not pages)."""
    tree = ast.parse(source)
    docstrings = {node.body[0].value for node in ast.walk(tree)
                  if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
                  and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
    opens = clicks = False
    names: set = set()
    functions = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node not in docstrings and isinstance(node.value, (str, bytes)):
            text = node.value.decode("latin-1") if isinstance(node.value, bytes) else node.value
            opens = opens or any(mark in text for mark in OPENS)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            clicks = clicks or node.func.attr in ("click", "dblclick", "tap") or (node.func.attr == "down" and ast.unparse(node.func.value).endswith("mouse"))
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node)
    shared_browser = not any(f.name == "browser" for f in functions) and any(a.arg == "browser" for f in functions if f.name.startswith("test_") for a in f.args.args)
    return opens and clicks and not shared_browser and not names.intersection(SAFE)


def test_no_e2e_file_opens_a_popup_by_a_click_that_the_clock_of_the_gesture_can_lose() -> None:
    files = [path for path in sorted(HERE.glob("test_*.py")) if "mark.e2e" in path.read_text(encoding="utf-8")]
    assert len(files) > 100, "the e2e files were not found"
    helpers = sorted(HERE.glob("_*.py"))
    assert HERE / "_popup_geometry.py" in helpers, "the shared helpers were not found"
    files += helpers
    assert [path.name for path in files if judged_by_the_clock(path.read_text(encoding="utf-8"))] == []


def test_the_shared_browser_of_conftest_keeps_the_gesture() -> None:
    fixture = next(node for node in ast.parse((HERE / "conftest.py").read_text(encoding="utf-8")).body
                   if isinstance(node, ast.FunctionDef) and node.name == "browser")
    launches = [node for node in ast.walk(fixture) if isinstance(node, ast.Call) and ast.unparse(node.func) in ("InvisiblePlaywright", "launch_server")]
    assert len(launches) == 2 and all(any(k.arg == "extra_prefs" and ast.unparse(k.value) == "GESTURE_NEVER_EXPIRES" for k in launch.keywords) for launch in launches)


@pytest.mark.parametrize("body, judged", [
    ('PAGE = "<button onclick=window.open(1)>"\ndef test_a(page):\n    page.click("#o")\n', True),
    ('PAGE = b"<a href=/p target=_blank>"\ndef test_a(page):\n    page.mouse.down()\n', True),
    ('PAGE = "window.open(1)"\ndef test_a(page):\n    open_by_key(page, "#o")\n    page.click("#other")\n', False),
    ('PAGE = "window.open(1)"\ndef test_a(binary):\n    launch(binary, extra_prefs=GESTURE_NEVER_EXPIRES).click()\n', False),
    ('PAGE = "window.open(1)"\ndef test_a(browser):\n    browser.page.click("#o")\n', False),
    ('PAGE = "window.open(1)"\ndef browser():\n    pass\ndef test_a(browser):\n    browser.page.click("#o")\n', True),
    ('PAGE = "window.open(1)"\ndef helper(browser):\n    browser.click()\n', True),
    ('PAGE = "window.open(1)"\ndef read(page):\n    page.dblclick("#o")\n', True),
    ('PAGE = "window.open(1)"\ndef read(page):\n    page.tap("#o")\n', True),
    ('def test_a(page):\n    """window.open(1)"""\n    page.click("#o")\n', False),
])
def test_the_check_sees_the_popups_that_a_click_opens(body: str, judged: bool) -> None:
    assert judged_by_the_clock(body) is judged
