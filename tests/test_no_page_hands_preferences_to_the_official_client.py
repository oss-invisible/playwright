"""No page tells a reader to hand our binary preferences through the official Playwright client.

The engine refuses ``firefox_user_prefs`` (``Browser.enable`` answers that preferences are written into the profile before startup), so a page that
gives them to Playwright's ``launch()`` next to our binary describes a launch that fails. The route that works is a profile written by the core
(``build_launch_plan``) and ``launch_persistent_context`` on it (tests/test_the_stock_client_gets_the_persona_from_a_profile_e2e.py).

The rule, per block (a fenced code block, or a paragraph between blank lines) of README.md and of every page under docs/: a block that names the
preference option is a violation when the page also points a client at our binary and the block does not say that the engine refuses it.
A page about Firefox as Mozilla ships it never points at our binary, so it is free to use the option.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
OPTION = re.compile(r"(?i)\b(?:set)?firefox_?user_?prefs\b")
OUR_BINARY = re.compile(r"(?i)\b(?:set)?executable_?path\b|\bensure_binary\b|invisible-playwright fetch")
SAYS_REFUSED = re.compile(r"(?i)refus|reject|not supported")

HOW_TO_FIX = ("the engine refuses preferences sent by the client. Write the profile with invisible_core.build_launch_plan and open it with "
              "launch_persistent_context (docs/stock-playwright-patched-binary.md), or say in that block that the engine refuses the option "
              "and that the route is not supported.")


def _blocks(text):
    """(first line number, lines) of every fenced block and every paragraph outside the fences."""
    block, start, fenced = [], 0, False
    for number, line in enumerate(text.splitlines(), 1):
        fence = line.lstrip().startswith(("```", "~~~"))
        if not fenced and (fence or not line.strip()):
            if block:
                yield start, block
            block = []
            if not fence:
                continue
        if not block:
            start = number
        block.append(line)
        if fence:
            if fenced:
                yield start, block
                block = []
            fenced = not fenced
    if block:
        yield start, block


def violations(name, text):
    """One message per line of ``text`` that names the preference option in a block that breaks the rule."""
    if not OUR_BINARY.search(text):
        return []
    found = []
    for start, block in _blocks(text):
        if SAYS_REFUSED.search("\n".join(block)):
            continue
        found += ["%s:%d: %s -> %s" % (name, start + offset, line.strip(), HOW_TO_FIX)
                  for offset, line in enumerate(block) if OPTION.search(line)]
    return found


def pages():
    return [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]


def test_no_page_hands_preferences_to_the_official_client():
    found = [message for page in pages() for message in violations(page.relative_to(ROOT).as_posix(), page.read_text(encoding="utf-8"))]

    assert not found, "%d line(s):\n%s" % (len(found), "\n".join(found))


def test_the_rule_flags_the_recipe_that_fails_and_accepts_the_ones_that_do_not():
    fails = "Get the binary.\n\n```python\nbrowser = p.firefox.launch(\n    executable_path=path,\n\n    firefox_user_prefs=prefs)\n```\n"
    other_language = "Pass `executablePath` and `firefoxUserPrefs`.\n"
    refused = "Pass `executable_path`.\n\nThe engine refuses `firefox_user_prefs`.\n"
    stock_firefox = "```python\np.firefox.launch(firefox_user_prefs={'layout.css.devPixelsPerPx': '1.5'})\n```\n"

    assert [m.split(": ")[0] for m in violations("a.md", fails)] == ["a.md:7"]
    assert len(violations("b.md", other_language)) == 1
    assert violations("c.md", refused) == []
    assert violations("d.md", stock_firefox) == []
