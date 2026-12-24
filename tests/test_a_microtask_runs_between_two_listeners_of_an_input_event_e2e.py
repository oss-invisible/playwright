"""A microtask queued by one listener of the page runs before the next listener, for the input the client sends, as for the input of a user.

A page reads it with two listeners on one type: the first queues a microtask, the second looks whether it ran. It ran when the event came from the system, and did not when the event was
born inside JavaScript already running: a key sent from Juggler's own script carried that script's microtask level, so ``preventDefault()`` asked in a microtask did not stop the key.
``beforeinput`` and ``input`` run no checkpoint between their listeners in retail Firefox either. The expected values are those of retail Firefox on Windows driven with ``SendInput``.

Red on an engine that sends a key from inside its own script: ``keydown``, ``keypress`` and ``keyup`` read False, and the field reads "Heo Word!".
"""
from __future__ import annotations

import pytest
from _window_origin import launch_case

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
RUNS = ("keydown", "keypress", "keyup", "mousemove", "mousedown", "mouseup", "click", "wheel", "focus", "blur", "dragstart", "dragover", "drop")
DOES_NOT_RUN = ("beforeinput", "input")

PAGE = """<!doctype html><meta charset=utf-8><title>microtask</title>
<style>body{margin:0;height:3000px}input,div{position:absolute;left:40px;width:300px;height:40px;margin:0}
#a{top:40px}#b{top:120px}#c{top:200px}#w{top:280px;background:#ddd}#s{top:360px;background:#bdf}#t{top:460px;background:#fdb}</style>
<input id=a><input id=b><input id=c><div id=w></div><div id=s draggable=true>drag</div><div id=t>drop</div>
<script>
window.__seen = {};
const $ = id => document.getElementById(id);
function probe(el, type) {
  let ran;
  el.addEventListener(type, () => { ran = false; queueMicrotask(() => ran = true); });
  el.addEventListener(type, () => { (window.__seen[type] ||= []).push(ran); });
}
for (const type of ['keydown','keypress','beforeinput','input','keyup','mousemove','mousedown','mouseup','click','focus','blur']) probe($('a'), type);
probe($('w'), 'wheel'); probe($('s'), 'dragstart'); probe($('t'), 'dragover'); probe($('t'), 'drop');
for (const type of ['dragover','dragenter']) $('t').addEventListener(type, e => e.preventDefault());
$('s').addEventListener('dragstart', e => e.dataTransfer.setData('text/plain', 'x'));
$('c').addEventListener('keydown', e => {
  if (e.key === 'l') e.preventDefault();
  if (e.key === 'o') Promise.resolve().then(() => e.preventDefault());
});
</script>"""


@pytest.fixture
def page(firefox_binary):
    with launch_case(firefox_binary, CASE) as browser:
        page = browser.new_page()
        page.set_content(PAGE)
        yield page


def test_a_microtask_of_a_listener_runs_before_the_next_one_where_it_does_in_retail(page):
    page.click("#a")
    page.keyboard.press("a")
    page.keyboard.press("b")
    page.keyboard.insert_text("\u00e9")
    page.click("#b")
    page.drag_and_drop("#s", "#t")
    page.hover("#w")
    with page.expect_event("console", predicate=lambda m: m.text == "scrolled"):
        page.evaluate("() => addEventListener('scroll', () => console.log('scrolled'), {once: true})")
        page.mouse.wheel(0, 100)
    page.wait_for_function("types => types.every(type => window.__seen[type])", arg=list(RUNS + DOES_NOT_RUN))

    seen = page.evaluate("() => window.__seen")
    wrong = {t: seen[t] for t in RUNS if not all(seen[t])}
    wrong.update({t: seen[t] for t in DOES_NOT_RUN if any(seen[t])})
    assert not wrong, "per event type, whether the first listener's microtask had run when the second listener ran, where it differs from retail: %r" % wrong


def test_preventdefault_asked_in_a_microtask_stops_the_key(page):
    page.click("#c")
    page.keyboard.type("Hello World!")

    assert page.input_value("#c") == "He Wrd!", "preventDefault() of 'l' in the listener and of 'o' in a microtask did not stop those keys"
