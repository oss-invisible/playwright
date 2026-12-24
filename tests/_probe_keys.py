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
for (const k of ['keydown', 'keyup', 'click']) addEventListener(k, () => window.__n[k]++, true);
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


def fresh(browser):
    context = browser.new_context()
    page = context.new_page()
    page.set_content(PAGE)
    return context, page


def run(arm, browser):
    context, page = fresh(browser)
    say(arm, "alone: Enter", page, lambda: open_by_key(page, "#open"))
    context.close()
    for step, act in (("after new_page: Enter", lambda p: open_by_key(p, "#open")),
                      ("after new_page: click", lambda p: p.click("#open", timeout=10000)),
                      ("after new_page: bring_to_front + Enter", lambda p: (p.bring_to_front(), open_by_key(p, "#open"))),
                      ("after new_page: Enter twice", lambda p: (open_by_key(p, "#open"), open_by_key(p, "#open")))):
        context, page = fresh(browser)
        context.new_page()
        say(arm, step, page, lambda: act(page))
        context.close()


binary = os.environ["INVPW_BINARY_PATH"]
for headless in (False, True):
    with launch(binary, headless=headless) as browser:
        run("ours headless=%s" % headless, browser)
    with sync_playwright() as p:
        browser = p.firefox.launch(headless=headless)
        run("stock headless=%s" % headless, browser)
        browser.close()
