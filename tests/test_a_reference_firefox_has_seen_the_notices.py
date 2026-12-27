"""A reference without the notices seen is not the Firefox ours is compared with: the live Remote Settings puts the bar of the updated privacy notice above its
page, 41 CSS px that move every number read in the window (run 52155464251, the select, tooltip and popup blocker twins).

So a launch of a reference takes its profile from ``tests/_reference_profile.py``. A launch with Marionette does through ``_marionette`` (the only place that
starts one, ``test_a_launch_with_marionette_is_born_in_one_place.py``); a launch of a Playwright client that is not of our binary says it itself, and so does a
test that writes the command line of a Firefox by hand.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import List

import _marionette
import _reference_profile
import pytest
from invisible_core.prefs import product

ROOT = Path(__file__).resolve().parent.parent
#: The ``executable_path`` of a launch of ours: the core has declared the profile of that one, and our engine refuses the prefs of a client.
OURS = ("firefox_binary", "plan.binary")
#: The launches that cannot take the profile from here, with their count, and why. A count that changes either way is red.
ELSEWHERE = {
    # The round of the published packages: its stock pass runs from a venv that holds stock Playwright alone, with no core to read the values from, and the
    # Firefox of Playwright asks no Remote Settings (``services.settings.server`` is empty in its playwright.cfg), so no bar reaches it.
    "scripts/run_real_sites.py": 1,
}


def test_every_bar_the_core_keeps_off_the_page_is_off_for_a_reference():
    """A notice the core declares off for ours and a reference still has is a bar over one page and not over the other."""
    declared = {pref.name for pref in product.BASELINE if getattr(pref, "source", None) in (product._IN_USE, product._NOTICE)}
    assert declared and declared <= set(_reference_profile.NOTICE_PREFS), sorted(declared - set(_reference_profile.NOTICE_PREFS))


def _launches_without_the_notices(source: str) -> List[int]:
    """The lines of ``source`` where a Playwright client launches a Firefox that is not ours without the profile of a reference."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("launch", "launch_persistent_context")):
            continue
        client = node.func.value
        if getattr(client, "attr", getattr(client, "id", None)) != "firefox":
            continue
        named = {k.arg: ast.unparse(k.value) for k in node.keywords if k.arg}
        spread = [ast.unparse(k.value) for k in node.keywords if not k.arg]
        if named.get("executable_path") in OURS:
            continue
        if named.get("firefox_user_prefs", "").startswith("_reference_profile.prefs(") or any(s.startswith("_marionette.stock_launch(") for s in spread):
            continue
        found.append(node.lineno)
    return found


def test_every_launch_of_a_reference_has_seen_the_notices():
    found = {}
    for path in sorted([*ROOT.glob("tests/**/*.py"), *ROOT.glob("scripts/**/*.py"), *ROOT.glob("wpt_bank/*.py")]):
        lines = _launches_without_the_notices(path.read_text(encoding="utf-8"))
        if lines:
            found[path.relative_to(ROOT).as_posix()] = lines
    assert {path: len(lines) for path, lines in found.items()} == ELSEWHERE, "launches of a reference without its profile of tests/_reference_profile.py: %r" % found


def _command_lines_without_the_notices(source: str) -> List[int]:
    """The lines of ``source`` where a function starts a Firefox command line written out by hand and does not take the profile of a reference."""
    found = set()
    for function in ast.walk(ast.parse(source)):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls = [n for n in ast.walk(function) if isinstance(n, ast.Call)]
        if any(ast.unparse(n.func) == "_reference_profile.prefs" for n in calls):
            continue
        for call in calls:
            if ast.unparse(call.func) != "subprocess.Popen" or not call.args or not isinstance(call.args[0], ast.List):
                continue
            words = call.args[0].elts
            if ast.unparse(words[0]) != "sys.executable" and any(isinstance(w, ast.Constant) and w.value == "-profile" for w in words):
                found.add(call.lineno)
    return sorted(found)


def test_every_command_line_written_by_hand_takes_the_profile():
    found = {path.name: _command_lines_without_the_notices(path.read_text(encoding="utf-8")) for path in sorted([*ROOT.glob("tests/**/*.py"), *ROOT.glob("wpt_bank/*.py")])}
    assert not {name: lines for name, lines in found.items() if lines}


def test_a_command_line_written_by_hand_without_the_profile_is_found():
    launch = 'def f():\n    subprocess.Popen([retail, "-profile", folder])\n'
    assert _command_lines_without_the_notices(launch) == [2]
    assert _command_lines_without_the_notices(launch + "    _reference_profile.prefs()\n") == []


@pytest.mark.parametrize("source", [
    "p.firefox.launch()",
    "await p.firefox.launch(headless=False, env=display.environ())",
    "pw.firefox.launch_persistent_context(profile, accept_downloads=True)",
    "p.firefox.launch(executable_path=retail, firefox_user_prefs={'a.b': 1})",
    "firefox.launch(**options)",
])
def test_a_launch_without_the_profile_is_found(source):
    assert _launches_without_the_notices("async def f():\n    " + source + "\n") == [2]


@pytest.mark.parametrize("source", [
    "p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())",
    "p.firefox.launch(headless=False, **_marionette.stock_launch(asked))",
    "p.firefox.launch(executable_path=firefox_binary, headless=True)",
    "p.firefox.connect(server.ws_endpoint)",
])
def test_a_launch_with_the_profile_or_of_ours_passes(source):
    assert _launches_without_the_notices(source) == []


def test_a_launch_with_marionette_of_a_reference_has_seen_the_notices(tmp_path):
    seen = _reference_profile.prefs()
    assert seen and seen.items() <= _marionette.stock_launch()["firefox_user_prefs"].items()
    _marionette.command("firefox", tmp_path, {})
    written = (tmp_path / "user.js").read_text(encoding="utf-8")
    assert all('user_pref("%s", ' % name in written for name in seen)
    # Not ours: the core declares them for ours, and a test reads that on the browser.
    assert not set(seen) & set(_marionette.launch()["extra_prefs"])
