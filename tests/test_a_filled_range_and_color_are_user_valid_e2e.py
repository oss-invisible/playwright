"""A colour or a slider value set by ``fill`` counts as picked by the user: the field matches ``:user-valid``, and the events are the browser's own.

``fill`` wrote the value of a range and built ``input`` and ``change`` itself, and built the ``change`` of a colour, so the control never counted as used: a page that styles or checks
its fields with ``:user-valid`` / ``:user-invalid`` read ``false`` where the same pick made by a person reads ``true``.

THE SOURCE OF THE EXPECTATION is retail Firefox 162 on Windows driven by the system's input: one click on the bar of the slider, twice, and one field of the colour dialog of the
system, filled in and closed with OK. :data:`SLIDER` and :data:`COLOUR` are what its page recorded. As in Firefox, the control does not count as used while ``input`` of the first pick
is heard and does while its ``change`` is.

The slider's page puts the value back in its own ``change`` listener, as a "slide to confirm" does: a second pick of the same value is a second pick, with its own ``input`` and
``change``. Leaving the slider afterwards says nothing more.
"""
from __future__ import annotations

import json

import pytest

from _fission_frames import Sites

pytestmark = pytest.mark.e2e

# The records are the text of an element: both drivers read it the same way (Marionette sees no expando of the page).
PAGE = """<!doctype html><meta charset=utf-8><title>t</title><body style='margin:0;height:600px'>
<style>input{position:absolute;left:20px;margin:0;height:30px}#r{top:20px;width:400px}#c{top:70px;width:60px}</style>
<input id=r type=range min=0 max=100 value=0><input id=c type=color>
<pre id=log hidden></pre><script>
const log = document.getElementById('log');
for (const el of document.querySelectorAll('input'))
  for (const type of ['input', 'change'])
    el.addEventListener(type, e => { log.textContent += JSON.stringify([el.id, type, e.isTrusted, el.matches(':user-valid')]) + '\\n'; });
const slider = document.getElementById('r');
slider.addEventListener('change', () => { slider.value = 0; });
</script>"""

READ = "document.getElementById('log').textContent"
USED = "['r', 'c'].map(id => document.getElementById(id).matches(':user-valid'))"

#: What the page hears of two picks of the slider: (element, event, trusted, ``:user-valid`` at that moment).
SLIDER = [["r", "input", True, False], ["r", "change", True, True], ["r", "input", True, True], ["r", "change", True, True]]
#: And of one pick of the colour.
COLOUR = [["c", "input", True, False], ["c", "change", True, True]]


def _records(text: str) -> list:
    return [json.loads(line) for line in text.splitlines()]


def test_a_filled_range_and_color_are_user_valid(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False, locale="en-US") as browser:
            page = browser.new_context().new_page()
            page.goto(sites.url("A", "/page"), wait_until="load")

            def read() -> list:
                return _records(page.evaluate("() => %s" % READ))

            used = page.evaluate("() => %s" % USED)
            page.fill("#r", "50")
            page.fill("#r", "50")
            page.locator("#r").blur()
            slider = read()
            page.evaluate("() => { document.getElementById('log').textContent = ''; }")
            page.fill("#c", "#ff0000")
            colour = read()
            after = page.evaluate("() => %s" % USED)

    assert used == [False, False], "a control nobody has used yet matches :user-valid: %r" % used
    assert slider == SLIDER, "two fills of the slider and a blur: the page heard %r where retail's two clicks give %r" % (slider, SLIDER)
    assert colour == COLOUR, "a fill of the colour: the page heard %r where retail's pick gives %r" % (colour, COLOUR)
    assert after == [True, True], "slider and colour match :user-valid after fill: %r" % after
