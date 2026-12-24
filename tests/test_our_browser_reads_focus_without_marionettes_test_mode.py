"""A launch of ours that starts Marionette and reads focus, keys or clicks puts ``focusmanager.testmode`` back to the product's value.

Marionette sets ``focusmanager.testmode`` (``remote/shared/RecommendedPreferences.sys.mjs:347``), and in that mode the activation of a window happens in a later task
(``dom/base/nsFocusManager.cpp:3269``): a test then measures a browser no user runs. A call with ``extra_args`` that name Marionette, in a helper (its readers are elsewhere) or in a file that reads
focus or input, passes ``PRODUCT_FOCUS_PREFS`` (``_stock_twin.py``) in ``extra_prefs``, or turns all of Marionette's prefs off (``remote.prefs.recommended``). A test that needs no Marionette
starts none. The stock and retail browsers are launched with ``args`` or by hand, and are not read here.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

TESTS = Path(__file__).resolve().parent
READS = re.compile(r"""hasFocus|activeElement|keyboard\.|mouse\.|\.focus\(|\.click\(|["'](?:focus|blur)["'](?!:)""")
RESTORED = re.compile(r"""PRODUCT_FOCUS_PREFS|["']remote\.prefs\.recommended["']:\s*False""")


def _offenders(name: str, source: str) -> list[int]:
    """The lines of the launches of ``source`` that start Marionette with its focus test mode on, when the file reads focus or input."""
    if not name.startswith("_") and not READS.search(source):
        return []
    tree = ast.parse(source)
    assigned: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigned[target.id] = assigned.get(target.id, "") + ast.unparse(node.value)
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        keywords = {k.arg: k.value for k in node.keywords}
        if "extra_args" not in keywords or "marionette" not in ast.unparse(keywords["extra_args"]).lower():
            continue
        prefs = keywords.get("extra_prefs")
        text = "" if prefs is None else assigned.get(prefs.id, "") if isinstance(prefs, ast.Name) else ast.unparse(prefs)
        if not RESTORED.search(text):
            lines.append(node.lineno)
    return lines


def test_no_launch_of_ours_reads_focus_under_marionettes_test_mode():
    found = {path.name: _offenders(path.name, path.read_text(encoding="utf-8")) for path in sorted(TESTS.glob("*.py")) if path != Path(__file__).resolve()}
    offenders = {name: lines for name, lines in found.items() if lines}
    assert not offenders, "launches of ours with Marionette's focus test mode on: %r" % offenders


def test_the_check_sees_a_launch_that_keeps_the_test_mode():
    launch = 'with launch_case(b, c, extra_args=MARIONETTE_ARGS, extra_prefs=PREFS) as browser:\n    browser.new_page().keyboard.press("Enter")\n'
    assert _offenders("test_x.py", 'PREFS = {"marionette.port": 0}\n' + launch) == [2]
    assert _offenders("test_x.py", 'PREFS = {**PRODUCT_FOCUS_PREFS, "marionette.port": 0}\n' + launch) == []
    assert _offenders("test_x.py", 'PREFS = {"remote.prefs.recommended": False}\n' + launch) == []
    assert _offenders("_helper.py", "launch(extra_args=['-marionette'])\n") == [1]
    assert _offenders("test_x.py", "launch(extra_args=['-marionette'])\n") == []
