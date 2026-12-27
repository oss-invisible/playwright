"""``page.evaluate`` formats as the retail Firefox of the language does, and as the page does.

``page.evaluate`` runs in a sandbox, a second global on the window of the page: the language the page is declared has to reach that global too. A first language with
no country ("de", "ar") takes the Windows regional format of its country in the page ("de-DE", "ar-SA"), and ``page.evaluate`` reads the same; without the hook where
a sandbox is born the engine would hand it the tag as written.

THE REFERENCE is what Mozilla's own build of each language reads, kept in ``tests/data/page_formats_retail_162_<language>.json`` by
``test_the_formats_of_a_page_are_those_of_the_localized_retail_in_every_global``, which also says when a record is stale.
"""
from __future__ import annotations

import json
from typing import Any

import pytest
from _persona_live import serving
from _retail_record import kept
from _stock_twin import BrokenControl
from _window_origin import CASES, DEADLINE_S, launch_case
from test_the_texts_of_a_page_are_those_of_the_localized_retail_e2e import FORMATS_JS

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
PAGE = ('<!doctype html><meta charset="utf-8"><title>formats</title><body><pre id="readings" hidden></pre><script>%s'
        "document.getElementById('readings').textContent = JSON.stringify(readFormats());</script>" % FORMATS_JS).encode("utf-8")
ROUTES = {"/": ("text/html; charset=utf-8", PAGE)}
READ = "document.getElementById('readings').textContent"
#: The function is defined inside the call: one the page had defined would run in the page's own global.
EVALUATE = "() => {\n%s\nreturn readFormats();\n}" % FORMATS_JS
#: The language of the session, the language of a context of its own (None: the default context) and the language whose retail is the reference.
SESSIONS = {"de": ("de", None, "de"), "ar": ("ar", None, "ar"), "it-IT": ("it-IT", None, "it-IT"), "de-DE context of an en-US session": ("en-US", "de-DE", "de")}


def _differing(expected: dict[str, Any], read: dict[str, Any]) -> list[str]:
    return ["%s: expected %r, read %r" % (name, expected.get(name), read.get(name)) for name in sorted(set(expected) | set(read)) if expected.get(name) != read.get(name)]


@pytest.mark.parametrize("case", list(SESSIONS))
def test_page_evaluate_formats_as_the_page_and_the_retail_of_the_language(firefox_binary, case):
    session, context, language = SESSIONS[case]
    record = "page_formats_retail_162_" + language
    stored = kept(record)
    if stored is None:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: tests/data/%s.json is not there; the test of the formats writes it" % record)
    retail = {name: value for name, value in stored["reading"]["page"].items() if not name.startswith("width ")}

    with serving(ROUTES) as base, launch_case(firefox_binary, CASE, locale=session) as browser:
        page = browser.new_context(locale=context).new_page() if context else browser.new_page()
        page.goto(base + "/")
        page.wait_for_function(READ, timeout=DEADLINE_S * 1000, polling=100)
        of_the_page = json.loads(page.evaluate(READ))
        evaluated = page.evaluate(EVALUATE)

    differing = _differing(retail, evaluated)
    assert not differing, "%d of the %d formats of page.evaluate are not those of the retail of %s:\n%s" % (len(differing), len(retail), language, "\n".join(differing))
    differing = _differing(of_the_page, evaluated)
    assert not differing, "page.evaluate and the page format differently in %d of %d readings (the page is 'expected'):\n%s" % (len(differing), len(retail), "\n".join(differing))
