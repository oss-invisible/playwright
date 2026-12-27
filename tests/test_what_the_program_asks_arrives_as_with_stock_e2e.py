"""What a program asks of the browser arrives in the page as the program said it.

Each test is one defect that a released version had and that no browser test held:

* typed `@`, `!` and capital letters arrived without Shift (no `keydown` of Shift, `shiftKey` false);
* a `firefox_user_prefs` value of None was written into the profile as the string "None";
* a refused `emulate_media` feature was not named in the error;
* `evaluate` rewrote the text "ARG" inside the user's code;
* a seed out of range, or of another type, was accepted by a public call.

The persona has the keyboard of its language; `locale="en-US"` fixes the US layout, the one whose Shift characters are named here. Playwright's own
Firefox does not press Shift for these characters, so the expected value of that test is the layout, not Playwright.
"""
from __future__ import annotations

import pytest

from _persona_live import stock_playwright
from _popup_geometry import in_a_thread_of_its_own
import _reference_profile

pytestmark = pytest.mark.e2e

SEED = 4262
#: Every character of the string, and whether Shift of the US layout of Windows types it.
TYPED = (("a", False), ("A", True), ("@", True), ("!", True), ("2", False), ("#", True), ("_", True), ("-", False), ("?", True), ("/", False))
KEYS = """() => { window.keys = [];
  for (const type of ['keydown', 'keyup'])
    document.addEventListener(type, e => window.keys.push([type, e.key, e.code, e.shiftKey]), true);
}"""


def _browser(firefox_binary, **options):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, **options)


def test_the_characters_of_shift_are_typed_with_shift(firefox_binary):
    text = "".join(c for c, _ in TYPED)
    with _browser(firefox_binary, locale="en-US") as browser:
        page = browser.new_page()
        page.set_content("<input autofocus>")
        page.evaluate(KEYS)
        page.locator("input").focus()
        page.keyboard.type(text)
        keys = page.evaluate("window.keys")
        value = page.locator("input").input_value()
    assert value == text
    shift_held, seen = False, {}
    for kind, key, _code, shift in keys:
        if key == "Shift":
            shift_held = kind == "keydown"
        elif kind == "keydown":
            seen[key] = (shift_held, shift)
    assert seen == {c: (wanted, wanted) for c, wanted in TYPED}, "for each character (Shift held before its keydown, shiftKey): %r" % seen


def _values(page):
    return [page.evaluate("(x) => ['CARGO'.length, 'ARG' + x, `ARG:${x}`.length]", 7), page.evaluate("() => 'ARG'.repeat(3)")]


def _on_stock():
    with stock_playwright()() as p:
        browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
        try:
            return _values(browser.new_page())
        finally:
            browser.close()


def test_the_text_of_the_code_of_the_program_is_not_rewritten(firefox_binary):
    stock = in_a_thread_of_its_own(_on_stock)
    with _browser(firefox_binary) as browser:
        ours = _values(browser.new_page())
    assert ours == stock == [[5, "ARG7", 5], "ARGARGARG"], "ours %r, stock %r" % (ours, stock)


def test_a_pref_of_none_is_not_written(firefox_binary, tmp_path):
    """The client leaves a value of None out, as stock Playwright does; a released version wrote the string "None" as the value of the pref."""
    from invisible_playwright._pw.sync_api import sync_playwright

    with sync_playwright() as p:
        p.firefox.launch_persistent_context(str(tmp_path), executable_path=firefox_binary, headless=True,
                                            firefox_user_prefs={"invpw.test.unset": None, "invpw.test.control": 7}).close()
    written = (tmp_path / "user.js").read_text(encoding="utf-8")
    assert 'user_pref("invpw.test.control", 7);' in written, "the prefs of the program did not reach the profile: %r" % written[:200]
    assert "invpw.test.unset" not in written, [line for line in written.splitlines() if "invpw.test.unset" in line]


@pytest.mark.parametrize("feature, option", [("reducedMotion", {"reduced_motion": "reduce"}), ("forcedColors", {"forced_colors": "active"}),
                                             ("contrast", {"contrast": "more"})])
def test_a_refused_media_feature_is_named(firefox_binary, feature, option):
    with _browser(firefox_binary) as browser:
        page = browser.new_page()
        with pytest.raises(Exception, match=feature):
            page.emulate_media(**option)


@pytest.mark.parametrize("seed", [-1, 2 ** 31, "5", 1.5, True], ids=repr)
def test_a_seed_out_of_range_is_refused_by_the_launch(firefox_binary, seed):
    from invisible_playwright import InvisiblePlaywright

    with pytest.raises(ValueError, match="seed"):
        with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, headless=True):
            pass


@pytest.mark.parametrize("seed", [0, 2 ** 31 - 1])
def test_a_seed_at_the_edge_of_the_range_launches(firefox_binary, seed):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, headless=True) as browser:
        assert browser.new_page().evaluate("1 + 1") == 2
