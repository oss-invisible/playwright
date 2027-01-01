"""[F633] A text given to `evaluate`, `evaluate_handle` or `wait_for_function` runs as an `eval`, as with stock Playwright: what it
declares with `const`, `let` or `class` lives in that call only, so the same text runs again on the same page.

The texts of one list run one after the other in one document, on our browser and, with Playwright's own client, on Playwright's
own Firefox, in one run, and every answer is compared; so are the same texts in a document whose policy lets no script and no
eval run. Then what stays ours: a page that replaces `eval` counts none of the client's calls, and a `//# sourceURL=` of a text
still names its frames.

One difference is declared, and read in that document: a wait on a statement that is false at first. Stock Playwright runs every
turn after the first with `eval` inside the page, so the policy ends the wait and the page is told (`securitypolicyviolation`).
Ours sends one command a turn: the wait answers, and the page is told nothing, as on a user's Firefox.

In the parent process Mozilla refuses `eval` to every script it does not name, so there Juggler runs the text as a script: the
five `about:` pages that live there answer. Stock Playwright does not answer on them, so they are read on ours only.
"""
from __future__ import annotations

import _reference_profile
import pytest
from _fission_frames import Sites, launch, new_page
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><meta charset=utf-8><title>names</title><body><script>
let l = 1; const c = {x: 1}; var v = 1; function f() { return 'page'; }
</script>"""
CLOSED_PAGE = ("<!doctype html><meta charset=utf-8><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; "
               "script-src 'self'; require-trusted-types-for 'script'; trusted-types 'none'\"><title>closed</title><body>x")

#: One text after the other in one document.
TEXTS = {
    "const twice": ["const a1 = 1; a1", "const a1 = 1; a1"],
    "let twice": ["let a2 = 1; a2", "let a2 = 2; a2"],
    "class twice": ["class A3 {}; typeof A3", "class A3 {}; typeof A3"],
    "const then read": ["const a4 = 1; a4", "() => typeof a4"],
    "var": ["var a5 = 1; a5", "var a5; a5", "() => typeof a5"],
    "function": ["function a6() { return 6; }", "() => a6()", "a6()"],
    "the page's const": ["const c = 5; c", "() => c.x"],
    "the page's var": ["let v = 5; v", "() => v"],
    "statements": ["1; 2", "if (1) { 3 }", "({k: 1})", "{k: 1}", "f() + l + v"],
    "strict": ["'use strict'; var a7 = 1; a7", "() => typeof a7"],
    "errors": ["const = 1", "1 +", "throw new Error('x')", "throw 5", "nope", "null.x", "() => { throw new TypeError('t'); }",
               "Promise.reject(new Error('r'))", "await 1", "() => nope()", "return 5", "(() => 5)", "function () { return 6 }",
               "async () => 7", "x => x", "{ a: 1 }", "", " ", "// only a comment", "undefined"],
}
_TURN = "n = window.turn = (window.turn || 0) + 1; "
#: Waits that are false for three turns: each turn runs the whole text again.
WAITS = {
    "const": "const " + _TURN + "n > 3",
    "let": "let " + _TURN + "n > 3",
    "function": "() => { const " + _TURN + "return n > 3; }",
}
#: The waits of the document that allows no `eval`: those above, and more statements, each with what the call adds.
CLOSED_WAITS = {name: (text, {}) for name, text in WAITS.items()}
CLOSED_WAITS["comma"] = ("window.at = (window.at || 0) + 1, window.at > 3", {})
CLOSED_WAITS["date"] = ("Date.now() > (window.due = window.due || Date.now() + 600)", {})
CLOSED_WAITS["interval"] = ("window.at = (window.at || 0) + 1, window.at > 3", {"polling": 300})
#: The declared difference, each `[what the wait said, violations the page was told]`: every wait on a statement.
#: stock-test: tests/test_the_callers_text_runs_as_an_eval_e2e.py::test_a_text_answers_as_with_stock
DIFFERS = ["closed wait %s" % name for name in CLOSED_WAITS if name != "function"]
STOPPED = "Error: Page.wait_for_function: call to eval() blocked by CSP"
LISTEN = "() => { window.seen = []; addEventListener('securitypolicyviolation', event => seen.push(event.blockedURI)); }"
CLOSED = ["1 + 1", "const q1 = 1; q1", "const q1 = 1; q1", "() => 5", "var q2 = 2; q2",
          "() => { try { return eval('1 + 1'); } catch (e) { return String(e).slice(0, 60); } }"]


def _said(call):
    try:
        return call()
    except Exception as error:  # noqa: BLE001
        return "%s: %s" % (type(error).__name__, str(error).split("\n")[0][:160])


def _answers(page, sites):
    out = {}
    for name, texts in TEXTS.items():
        page.goto(sites.url("A", "/names"))
        for at, text in enumerate(texts):
            out["%s %d: %s" % (name, at, text)] = _said(lambda text=text: page.evaluate(text))
    page.goto(sites.url("A", "/names"))
    for at in (0, 1):
        out["handle %d" % at] = _said(lambda: page.evaluate_handle("const h = 1; h").json_value())
    for name, text in WAITS.items():
        page.goto(sites.url("A", "/names"))
        out["wait %s" % name] = _said(lambda text=text: page.wait_for_function(text).json_value())
    for name, (text, more) in CLOSED_WAITS.items():
        page.goto(sites.url("A", "/closed"))
        page.evaluate(LISTEN)
        said = _said(lambda text=text, more=more: page.wait_for_function(text, **more).json_value())
        # a command of its own, so a task after the wait ended: a violation already reported has been delivered
        out["closed wait %s" % name] = [said, page.evaluate("() => window.seen.length")]
    page.goto(sites.url("A", "/closed"))
    for at, text in enumerate(CLOSED):
        out["closed %d: %s" % (at, text)] = _said(lambda text=text: page.evaluate(text))
    return out


def test_a_text_answers_as_with_stock(firefox_binary):
    with Sites() as sites:
        sites.route("A", "/names", PAGE)
        sites.route("A", "/closed", CLOSED_PAGE)
        with stock_client()() as playwright:
            browser = playwright.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                stock = _answers(browser.new_context().new_page(), sites)
            finally:
                browser.close()
        with launch(firefox_binary, humanize=False) as browser:
            ours = _answers(new_page(browser)[1], sites)
    # The control: both ran the text the second time, so the lists do not agree by failing together.
    assert stock["const twice 1: const a1 = 1; a1"] == 1 and stock["wait const"] is True, stock
    assert {key: ours[key] for key in DIFFERS} == {key: [True, 0] for key in DIFFERS}
    assert {key: stock[key] for key in DIFFERS} == {key: [STOPPED, 1] for key in DIFFERS}
    assert {key: ours[key] for key in ours if key not in DIFFERS} == {key: stock[key] for key in stock if key not in DIFFERS}


COUNTING = """<!doctype html><meta charset=utf-8><title>counted 0</title><body><p id=p>x</p><script>
let n = 0; const real = eval; window.eval = function (text) { n++; document.title = 'counted ' + n; return real(text); };
</script>"""


def test_a_page_counts_no_eval_of_the_client_and_a_text_keeps_its_name(firefox_binary):
    with Sites() as sites:
        sites.route("A", "/counting", COUNTING)
        with launch(firefox_binary, humanize=False) as browser:
            page = new_page(browser)[1]
            page.goto(sites.url("A", "/counting"))
            assert page.evaluate("1 + 1") == 2
            assert page.evaluate("() => 2") == 2
            assert page.evaluate_handle("3").json_value() == 3
            page.wait_for_function("() => true")
            page.wait_for_function("1")
            assert page.locator("#p").evaluate("e => e.id") == "p"
            assert page.title() == "counted 0"
            stack = page.evaluate("new Error().stack\n//# sourceURL=mine.js")
    assert stack.startswith("@mine.js:1:"), stack


@pytest.mark.parametrize("url", ["about:buildconfig", "about:license", "about:mozilla", "about:robots", "about:logo"])
def test_a_page_of_the_parent_process_answers(firefox_binary, engine_at_least, url):
    engine_at_least("firefox-80")
    with launch(firefox_binary, humanize=False) as browser:
        page = browser.new_page()
        page.goto(url)
        assert page.evaluate("1 + 1") == 2
        assert page.evaluate("() => 5") == 5
        assert page.evaluate_handle("() => 6").json_value() == 6
        page.wait_for_function("true")
