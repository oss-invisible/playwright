"""Probe, not a test: which key and click reach a page after another page was opened in its context, on ours and on Playwright's own Firefox."""
import os
import sys

from playwright.sync_api import sync_playwright

from invisible_playwright import InvisiblePlaywright


def launch(binary, headless):
    return InvisiblePlaywright(seed=42, binary_path=binary, headless=headless, locale="en-US", timezone="America/New_York")


def open_by_key(page, selector):
    page.focus(selector)
    page.keyboard.press("Enter")

PAGE = """<!doctype html><button id="open">open</button><script>
window.__n = {keydown: 0, keyup: 0, click: 0, popups: 0, nulls: 0};
window.__log = [];
for (const k of ['keydown', 'keypress', 'keyup', 'click', 'focus', 'blur', 'focusin', 'focusout', 'visibilitychange']) addEventListener(k, (e) => {
  if (k in window.__n) window.__n[k]++;
  window.__log.push([k, (e.target && (e.target.id || e.target.nodeName)) || 'window', document.hasFocus(), document.visibilityState, (document.activeElement && (document.activeElement.id || document.activeElement.nodeName)), Math.round(performance.now())].join(' '));
}, true);
document.getElementById('open').onclick = () => { const w = window.open('about:blank'); w ? window.__n.popups++ : window.__n.nulls++; };
</script>"""
STATE = "() => Object.assign({focus: document.hasFocus(), vis: document.visibilityState, active: document.activeElement.id}, window.__n)"


def say(arm, step, page, act):
    error = ""
    try:
        act()
        page.wait_for_timeout(2000)
    except Exception as e:
        error = " error=%s" % str(e).splitlines()[0][:200]
    print("PROBE %s | %s | %r%s" % (arm, step, page.evaluate(STATE), error), flush=True)
    print("PROBE %s | %s | log %s" % (arm, step, "; ".join(page.evaluate("window.__log"))), flush=True)


def fresh(browser):
    context = browser.new_context()
    page = context.new_page()
    page.set_content(PAGE)
    return context, page


def run(arm, browser):
    context, page = fresh(browser)
    say(arm, "alone: Enter", page, lambda: open_by_key(page, "#open"))
    context.close()
    def then(page, first, second):
        first(page)
        print("PROBE %s | between: %r" % (arm, page.evaluate(STATE)), flush=True)
        page.evaluate("window.__log.push('--- press')")
        second(page)

    for step, act in (("after new_page: Enter", lambda p: open_by_key(p, "#open")),
                      ("after new_page: press without focus()", lambda p: (p.evaluate("document.getElementById('open').focus()"), p.keyboard.press("Enter"))),
                      ("after new_page: Shift then Enter", lambda p: then(p, lambda q: (q.focus("#open"), q.keyboard.press("Shift")), lambda q: q.keyboard.press("Enter"))),
                      ("after new_page: click", lambda p: p.click("#open")),
                      ("after new_page: bring_to_front then Enter", lambda p: then(p, lambda q: q.bring_to_front(), lambda q: open_by_key(q, "#open")))):
        context, page = fresh(browser)
        context.new_page()
        say(arm, step, page, lambda: act(page))
        context.close()


binary = os.environ["INVPW_BINARY_PATH"]
for headless in (False,):
    with launch(binary, headless=headless) as browser:
        run("ours headless=%s" % headless, browser)
    with sync_playwright() as p:
        browser = p.firefox.launch(headless=headless)
        run("stock headless=%s" % headless, browser)
        browser.close()
