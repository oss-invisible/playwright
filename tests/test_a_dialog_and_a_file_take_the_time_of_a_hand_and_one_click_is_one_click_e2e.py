"""A dialog is answered and a file arrives after the time a person takes, and one click is one click.

Three defects of a released version, each judged from the page:

* `alert`, `confirm` and `prompt` came back in a few milliseconds, with no pause to read the message;
* the files of a file chooser arrived a few milliseconds after the click that opened it;
* a button that hides after its click received many clicks for one `click()` (1068 for 30 calls).

The two pauses are the product's own: the answer of a dialog is `dialogs.plan_answer_ms` of the seed, the page and the message, and the files wait two
hesitations of the typing persona of the seed (`invisible_core` `plan_hesitation`, act "file"). Only the lower bound is judged: what else a machine does
in between can only make the page's clock read more.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

SEED = 4263
MESSAGE = "Read all of this line before you press the button"
#: The page number of the first page of a session is small; the lowest of the plans of these pages is what any of them must take.
PAGES = range(0, 4)
DIALOG = """(message) => { const t0 = performance.now(); alert(message); return performance.now() - t0; }"""
CHOOSER = """<!doctype html><input type=file><script>
  window.times = {};
  document.querySelector('input').addEventListener('click', () => { window.times.click = performance.now(); });
  document.querySelector('input').addEventListener('change', () => { window.times.change = performance.now(); });
</script>"""


def _browser(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True)


def test_an_alert_is_answered_after_the_time_of_reading_it(firefox_binary):
    from invisible_playwright._juggler.dialogs import plan_answer_ms

    least = min(plan_answer_ms(SEED, number, 1, MESSAGE) for number in PAGES)
    with _browser(firefox_binary) as browser:
        page = browser.new_page()
        page.set_content("<p>x</p>")
        page.on("dialog", lambda dialog: dialog.accept())
        took = page.evaluate(DIALOG, MESSAGE)
    assert took >= least - 1, "the page saw the alert answered after %.0f ms, less than the %.0f ms of reading it" % (took, least)


def test_the_files_of_a_chooser_arrive_after_the_time_of_picking_one(firefox_binary, tmp_path):
    from invisible_core.juggler._behaviour import TypingPersona, act_nonce, plan_hesitation

    persona = TypingPersona.from_seed(SEED)
    least = min(plan_hesitation(persona, "file", act_nonce(number, 1), times=2) for number in PAGES)
    picked = tmp_path / "picked.txt"
    picked.write_bytes(b"picked")
    with _browser(firefox_binary) as browser:
        page = browser.new_page()
        page.set_content(CHOOSER)
        with page.expect_file_chooser() as chooser:
            page.click("input")
        chooser.value.set_files(str(picked))
        page.wait_for_function("window.times.change !== undefined")
        times = page.evaluate("window.times")
    took = times["change"] - times["click"]
    assert took >= least - 1, "the file arrived %.0f ms after the click, less than the %.0f ms of picking one" % (took, least)


def test_one_click_on_a_button_that_hides_is_one_click(firefox_binary):
    with _browser(firefox_binary) as browser:
        page = browser.new_page()
        page.set_content("<button onclick=\"window.clicks = (window.clicks || 0) + 1; this.hidden = true\">go</button>")
        for _ in range(8):
            page.click("button")
            page.evaluate("document.querySelector('button').hidden = false")
        clicks = page.evaluate("window.clicks")
    assert clicks == 8, "8 calls of click() gave the page %r clicks" % clicks
