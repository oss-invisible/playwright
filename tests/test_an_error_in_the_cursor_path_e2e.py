"""An error in the cursor's path on a real browser: a bug of ours comes out of the click, what the engine refuses does not.

Until invisible-playwright 0.53.1 the pointer ended in ``except Exception``: an ``AttributeError`` or a ``TypeError`` of our
own was swallowed with one warning and the click went out with no path before it. The known-bad: with that ``except`` the
first test sees no error and the page hears the click. The second test makes the engine itself refuse the path (a
``modifiers`` that is not a number, refused by the protocol's own check), which the action survives.
"""
from __future__ import annotations

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.filterwarnings("ignore:invisible_playwright:RuntimeWarning")]

_PAGE = """<button id="b" style="margin:200px;width:120px;height:40px">b</button>
<script>window.clicks = 0; document.addEventListener('click', () => clicks++)</script>"""

_CLICKS = {
    "element": lambda page: page.click("#b"),
    "mouse": lambda page: page.mouse.click(260, 220),
}


@pytest.fixture
def page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, seed=1) as browser:
        page = browser.new_page()
        page.set_content(_PAGE)
        yield page


@pytest.mark.parametrize("click", list(_CLICKS))
def test_a_bug_of_ours_in_the_path_comes_out_of_the_click(page, monkeypatch, click):
    from invisible_core.juggler.actions import Actions

    def walk(self, events, **kw):
        raise TypeError("a bug of ours in the path")

    monkeypatch.setattr(Actions, "walk", walk)
    with pytest.raises(Exception, match="a bug of ours in the path"):
        _CLICKS[click](page)
    assert page.evaluate("clicks") == 0, "the click went out although its path could not"


@pytest.mark.parametrize("click", list(_CLICKS))
def test_a_path_the_engine_refuses_leaves_the_click_to_run(page, monkeypatch, click):
    from invisible_core.juggler.actions import Actions

    real = Actions.walk
    refused = []

    def walk(self, events, **kw):
        try:
            return real(self, events, **{**kw, "modifiers": "not a number"})
        except Exception as error:
            refused.append(type(error).__name__)
            raise

    monkeypatch.setattr(Actions, "walk", walk)
    _CLICKS[click](page)
    assert refused and set(refused) == {"ProtocolError"}, f"the engine did not refuse the path: {refused}"
    assert page.evaluate("clicks") == 1
