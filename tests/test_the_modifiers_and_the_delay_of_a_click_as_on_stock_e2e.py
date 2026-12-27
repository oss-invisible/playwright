"""``modifiers=`` of an action are keys, and ``delay=`` is waited between two clicks too: what a page hears is what it hears from stock Playwright.

A keyboard cannot produce a mouse event with ``ctrlKey`` and no ``keydown`` of Control before it, and a mouse cannot produce two clicks ``delay`` apart
from their own releases and none between them. Playwright presses the keys around the action (``keyboard.ensureModifiers``) and waits between the two
clicks, so a page reads both.

⛔ THE VERDICT IS "THE SAME AS STOCK" (``_stock_twin``): Playwright's own Firefox, driven by the stock Playwright client, runs the steps first, and ours
must read the same events with the same fields. Three records: stock; ours with no humanizing, equal to stock event by event; ours with the hand, which
walks the pointer to the element, so its moves are more than stock's: they are left out of the comparison and held by what every record must hold, that
an event says a modifier is down only between the ``keydown`` and the ``keyup`` of its key. Times are read only as "at least ``delay``": ours on the clock of the input messages of Windows (``_input_clock``), stock's on its own.

Two presses of the script that are not meant as a pair are more than the double click rectangle apart: the stock client sends every click with a
count of 1, while here close presses count up as on Windows (``test_close_clicks_count_as_on_windows_e2e.py``), and a script runs faster than the
double click time. The one difference left in the records is the trial: stock moves its pointer to the element, here a trial presses the keys and
moves nothing.
"""
from __future__ import annotations

import pytest

from _input_clock import interval_read
from _stock_twin import both, run_twin
from _window_origin import CASES

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

CASE = "1920x1080-dpr1.0"
DELAY = 120
# a page's clock stamps an event when it is born in the page: the first of two may arrive later than the second by the transport's own jitter
MARGIN = 0.05

PAGE = """<!doctype html><meta charset=utf-8><style>html,body{margin:0;user-select:none}
div,button{position:absolute;left:40px;width:200px;height:80px;border:0;padding:0;background:#aaa}
#a{top:40px}#b{top:160px}#d{top:280px}</style><body><div id=a></div><div id=b></div><button id=d onclick="alert('d')">d</button><script>
window.log = []; window.times = [];
window.mark = name => { log.push(['step', name]); times.push(null); };
for (const t of ['keydown', 'keyup', 'pointerdown', 'mousedown', 'pointermove', 'mousemove', 'pointerup', 'mouseup', 'click', 'dblclick', 'contextmenu'])
    document.addEventListener(t, e => {
        log.push([t, e.target.id || e.target.nodeName, e.key === undefined ? null : e.key, e.code === undefined ? null : e.code,
                  e.location === undefined ? null : e.location, !!e.repeat, e.altKey, e.ctrlKey, e.metaKey, e.shiftKey,
                  e.detail, e.button === undefined ? null : e.button, e.buttons === undefined ? null : e.buttons]);
        times.push(e.timeStamp);
    }, true);
</script>"""

_FLAGS = {"Alt": 6, "Control": 7, "Meta": 8, "Shift": 9}
_MOVES = ("pointermove", "mousemove")


def _steps(page):
    page.set_content(PAGE)
    page.on("dialog", lambda dialog: dialog.dismiss())

    def step(name):
        page.evaluate("name => window.mark(name)", name)

    step("click-control")
    page.click("#a", modifiers=["Control"])
    step("click-two")
    page.click("#b", modifiers=["Shift", "Alt"])
    step("hover")
    page.hover("#a", modifiers=["Control"])
    step("control-or-meta")
    page.click("#b", modifiers=["ControlOrMeta"], position={"x": 20, "y": 20})     # apart from the last press on it
    step("handle")
    page.query_selector("#a").click(modifiers=["Control"])
    step("held")
    page.keyboard.down("Shift")
    page.click("#a", modifiers=["Shift"], position={"x": 30, "y": 30})     # named and held: not pressed again
    page.click("#b", modifiers=[])             # held and not named: up for the click, down after it
    page.click("#a")                           # no modifiers named: the held one stays
    page.keyboard.up("Shift")
    step("trial")
    page.click("#b", modifiers=["Control"], trial=True)
    step("dialog")
    page.click("#d", modifiers=["Control"])
    step("delay-dblclick")
    page.dblclick("#a", modifiers=["Shift"], delay=DELAY)
    step("delay-click-count")
    page.click("#b", click_count=2, delay=DELAY)
    step("delay-mouse")
    page.mouse.click(140, 80, click_count=2, delay=DELAY)
    step("delay-mouse-dblclick")
    page.mouse.dblclick(140, 200, delay=DELAY)
    step("end")
    return {"log": page.evaluate("window.log"), "times": page.evaluate("window.times")}


def _on_the_hand(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    dpr, panel = CASES[CASE]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=True) as browser:
        return _steps(browser.new_page())


@pytest.fixture(scope="module")
def records(firefox_binary):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
        stock, ours = run_twin(CASE, firefox_binary, lambda page, chrome: _steps(page), reads_focus=True)
    return {"stock": stock, "ours": ours, "hand": _on_the_hand(firefox_binary)}


def _flags_without_their_key(log):
    """The events that say a modifier is down, or up, against the keys the page has heard go down and come up."""
    down, wrong = set(), []
    for index, event in enumerate(log):
        if event[0] == "step":
            continue
        if event[0] == "keydown" and event[2] in _FLAGS:
            down.add(event[2])
        elif event[0] == "keyup" and event[2] in _FLAGS:
            down.discard(event[2])
        said = {key for key, at in _FLAGS.items() if event[at]}
        if said != down:
            wrong.append((index, event, sorted(down)))
    return wrong


def _still(log):
    return [event for event in log if event[0] not in _MOVES]


def _without_moves_of(log, step):
    current, kept = "", []
    for event in log:
        if event[0] == "step":
            current = event[1]
        if current != step or event[0] not in _MOVES:
            kept.append(event)
    return kept


def _without_their_delay(record, stepped=False):
    """The steps of ``record`` whose two presses and two releases are not each ``DELAY`` after the one before. ``stepped``: the stamps are on the clock of
    the input messages (ours, not stock's), so each interval and the span of the three are read one step short at most."""
    shortest = interval_read(DELAY)[0] if stepped else DELAY * (1 - MARGIN)
    shortest_in_all = interval_read(3 * DELAY)[0] if stepped else 0
    short, step, stamps = [], "", {}
    for event, at in zip(record["log"], record["times"]):
        if event[0] == "step":
            step = event[1]
        elif step.startswith("delay-") and event[0] in ("mousedown", "mouseup"):
            stamps.setdefault(step, []).append(at)
    for name, ats in stamps.items():
        gaps = [round(later - earlier, 1) for earlier, later in zip(ats, ats[1:])]
        if len(gaps) != 3 or min(gaps) < shortest or ats[-1] - ats[0] < shortest_in_all:
            short.append((name, gaps))
    assert len(stamps) == 4, "BROKEN CONTROL: the delayed steps were not heard: %r" % sorted(stamps)
    return short


def test_the_modifiers_of_an_action_are_keys_as_on_stock(records):
    stock, ours, hand = records["stock"]["log"], records["ours"]["log"], records["hand"]["log"]
    assert stock[1][0] == "keydown" and stock[1][2] == "Control", "BROKEN CONTROL: %r" % stock[:4]
    assert _flags_without_their_key(stock) == [], "BROKEN CONTROL: %r" % _flags_without_their_key(stock)[:4]
    expected = _without_moves_of(stock, "trial")
    assert len(expected) < len(stock), "BROKEN CONTROL: stock's trial did not move its pointer"
    assert ours == expected, both(CASE, records["stock"], records["ours"])
    assert _flags_without_their_key(hand) == [], _flags_without_their_key(hand)[:4]
    assert _still(hand) == _still(stock), both(CASE, {"log": _still(stock)}, {"log": _still(hand)})
    moves = sum(1 for event in hand if event[0] == "mousemove")
    assert moves > sum(1 for event in stock if event[0] == "mousemove"), "BROKEN CONTROL: the hand did not walk: %d moves" % moves


def test_the_delay_of_two_clicks_is_waited_between_them_as_on_stock(records):
    assert _without_their_delay(records["stock"]) == [], "BROKEN CONTROL: %r" % _without_their_delay(records["stock"])
    assert _without_their_delay(records["ours"], stepped=True) == [], _without_their_delay(records["ours"], stepped=True)
    assert _without_their_delay(records["hand"], stepped=True) == [], _without_their_delay(records["hand"], stepped=True)
