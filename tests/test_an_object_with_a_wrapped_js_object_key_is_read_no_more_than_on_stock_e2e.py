"""An object with a key of its own named `wrappedJSObject` costs the page no reading that stock Playwright's own Firefox does not make.

To give a returned object every one of its keys, the engine looks behind the Xray through a property of that very name
(`value.wrappedJSObject`), and reads through the Debugger the keys the Xray hides, this one among them. A page may own such a
key: an accessor, or data holding an accessor of its own.

The source of the readings is stock Playwright 1.61 (`packages/isomorphic/utilityScriptSerializers.ts`, `innerSerialize`): for
an object it takes `Object.keys(value)` and reads `value[name]`, so every own enumerable getter runs once per answer, and
`toJSON` is asked only of an object with no key. With no automation nothing reads them at all, and nothing is what ours does:
the key of an accessor stays out of the answer.

Known-bad input: a serializer that reads the property of that name from the page's own object -> the page counts a reading.
"""
from __future__ import annotations

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

#: The values of the page, each counting in `window.ran` what runs of it.
FORMS = {
    "an accessor": "({get wrappedJSObject() { ran.push('wrappedJSObject'); return 'seen'; }, a: 1})",
    "data with an accessor and a toJSON": """(() => {
        const inner = {b: 2, get c() { ran.push('c'); return 3; }};
        Object.defineProperty(inner, 'toJSON', {value: () => { ran.push('toJSON'); return 'no'; }});
        return {wrappedJSObject: inner, a: 1};
    })()""",
    "an accessor in an array": "[{get wrappedJSObject() { ran.push('wrappedJSObject'); return 'seen'; }, a: 1}]",
}
#: What stock reads and answers, from its serializer.
STOCK = {
    "an accessor": (["wrappedJSObject"], {"wrappedJSObject": "seen", "a": 1}),
    "data with an accessor and a toJSON": (["c"], {"wrappedJSObject": {"b": 2, "c": 3}, "a": 1}),
    "an accessor in an array": (["wrappedJSObject"], [{"wrappedJSObject": "seen", "a": 1}]),
}
#: Ours: nothing of the page runs, and the answer is stock's without the keys of the accessors.
OURS = {
    "an accessor": ([], {"a": 1}),
    "data with an accessor and a toJSON": ([], {"wrappedJSObject": {"b": 2}, "a": 1}),
    "an accessor in an array": ([], [{"a": 1}]),
}


def _read(browser):
    """(what ran of the page, the answer) for each form."""
    page = browser.new_page()
    page.set_content("<!doctype html><title>keys</title><body>keys")
    told = {}
    for name, value in FORMS.items():
        page.evaluate("() => { window.ran = []; }")
        answer = page.evaluate("() => %s" % value)
        told[name] = (page.evaluate("() => window.ran"), answer)
    return told


def test_a_key_named_wrapped_js_object_costs_the_page_no_reading(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    def on_stock():
        with stock_client()() as p:
            browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return _read(browser)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
        ours = _read(browser)

    assert stock == STOCK, "broken control: stock told %r" % stock
    assert ours == OURS, "ours %r, stock %r" % (ours, stock)
