"""A call of the client that gives the focus, blurs, selects a text or commits a value reaches the listeners of the page as the gesture of a user does.

A page reads it with two listeners on one event: the first queues a microtask, the second looks whether it ran. An event born from the system, or from C++ with no script below, runs the checkpoint
between the two listeners; an event born inside JavaScript that is already running does not. The calls of the client ran inside the message of Juggler's actor, so ``page.focus()``,
``fill()``, ``select_text()``, ``press()``, ``blur()``, a range, a color and ``set_input_files()`` gave the page ``False`` where a user gives it ``True``.

THE SOURCE OF THE EXPECTATION is retail Firefox 162 driven by the mouse and the keyboard of the system (``SendInput``), measured in the same run on Windows: for each call the gesture a user
would make for it, a click, keys, a choice in the open dropdown, the dialog of the system for a file and for a color (filled in and closed by messages to the dialog, which no page hears). Retail is held to :data:`EXPECTED` first, so a change of Mozilla
is told by this test and not absorbed. ``input`` of typed text, and ``input``/``change`` of a select and of a date, read ``False`` there: retail makes them from script (the editor's key
listener, ``SelectChild``, ``datetimebox.js``), and ours keep that. On Linux there is no retail build and no system input in this leg, so ours is held to the table, which the Windows leg
proves on retail.

It carries ``wall_clock``, the lane the e2e run gives the machine alone: the system mouse, the keyboard and the window in front are one per desktop.
"""
from __future__ import annotations

import json
import sys
import time
from functools import partial
from typing import Any, Callable, Dict, List, Tuple

import pytest

from _fission_frames import Sites
from _system_input import SystemInput
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

_DEADLINE_S = 30.0

#: The fields of red, green and blue of the colour dialog of the system, by their ids (dlgs.h, COLOR_RED to COLOR_BLUE).
_COLOR_FIELDS = (706, 707, 708)

# The records are the text of an element: both drivers read it the same way (Marionette sees no expando of the page).
PAGE = """<!doctype html><meta charset=utf-8><title>t</title><body style='margin:0;height:600px'>
<style>input,select{position:absolute;left:20px;width:200px;height:30px;margin:0}
#t{top:20px}#u{top:70px}#s{top:120px}#d{top:170px}#r{top:220px;width:300px}#f{top:270px;width:400px}#c{top:320px;width:60px}</style>
<input id=t><input id=u><select id=s><option>a</option><option>b</option><option>c</option></select>
<input id=d type=date><input id=r type=range min=0 max=100 value=0><input id=f type=file><input id=c type=color>
<pre id=log hidden></pre><script>
const log = document.getElementById('log');
function probe(el, type) {
  let ran;
  el.addEventListener(type, () => { ran = false; queueMicrotask(() => ran = true); });
  el.addEventListener(type, () => { log.textContent += JSON.stringify([type + '@' + el.id, ran]) + '\\n'; });
}
for (const el of document.querySelectorAll('input,select'))
  for (const type of ['focus', 'blur', 'focusin', 'focusout', 'input', 'change']) probe(el, type);
</script>"""

READ = "document.getElementById('log').textContent"
CLEAR = "(document.getElementById('log').textContent = '')"

#: In the order the steps are made, each on the state the one before left: (step, {event@element: whether the microtask of its first listener had run at its second}, what the page
#: holds once the step is over). Events the table does not name for a step are not compared.
EXPECTED = [
    ("focus", {"focus@t": True, "focusin@t": True}, "true"),
    ("fill", {"input@t": False}, "document.getElementById('t').value === 'ab'"),
    ("focus another", {"change@t": True, "blur@t": True, "focusout@t": True, "focus@u": True, "focusin@u": True}, "true"),
    ("blur", {"blur@u": True, "focusout@u": True}, "true"),
    ("select text", {"focus@t": True, "focusin@t": True}, "document.getElementById('t').selectionEnd === 2"),
    ("press", {"blur@t": True, "focusout@t": True, "focus@u": True, "focusin@u": True, "input@u": False}, "document.getElementById('u').value === 'x'"),
    ("select option", {"input@s": False, "change@s": False}, "document.getElementById('s').value === 'b'"),
    ("date", {"focus@d": True, "input@d": False, "change@d": False}, "document.getElementById('d').value === '2026-03-04'"),
    ("range", {"focus@r": True, "input@r": True, "change@r": True}, "document.getElementById('r').value !== '0'"),
    ("files", {"input@f": True, "change@f": True}, "document.getElementById('f').files.length === 1"),
    ("color", {"focus@c": True, "input@c": True, "change@c": True}, "document.getElementById('c').value === '#ff0000'"),
]

Record = Dict[str, Dict[str, List[bool]]]


def _heard(evaluate: Callable[[str], Any], events: Dict[str, bool]) -> Dict[str, List[bool]]:
    rows = [json.loads(line) for line in evaluate(READ).splitlines()]
    return {key: sorted({ran for at, ran in rows if at == key}) for key in events}


def _ended(evaluate: Callable[[str], Any], events: Dict[str, bool], done: str) -> bool:
    return all(_heard(evaluate, events).values()) and evaluate(done)


def _perform(evaluate: Callable[[str], Any], gestures: Dict[str, Callable[[], None]], pump: Callable[[], None]) -> Record:
    """``{step: {event@element: the values seen}}``: each step is made and waited for, until the page has heard each event of the step and holds what the step leaves."""
    assert [step for step, _, _ in EXPECTED] == list(gestures), "the gestures are not the steps of the table"
    out: Record = {}
    for step, events, done in EXPECTED:
        evaluate(CLEAR)
        gestures[step]()
        if not wait_until(partial(_ended, evaluate, events, done), _DEADLINE_S, pump):
            raise AssertionError("the step %r never ended as it should (%s): the page heard %r" % (step, done, evaluate(READ)))
        out[step] = _heard(evaluate, events)
    return out


def _differences(record: Record) -> List[str]:
    return ["%s, %s: %r where the table says %r" % (step, key, record[step][key], [ran])
            for step, events, _ in EXPECTED for key, ran in events.items() if record[step][key] != [ran]]


#: The screen point of the top left corner of the content area, in the chrome's CSS pixels, and the chrome's scale.
ORIGIN_JS = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
"""
#: The middle of item ``arguments[0]`` of the open dropdown of a select, in the chrome's CSS pixels from the top left of the content area; null while the dropdown is not open.
ITEM_JS = """
const [index] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
const popup = win.document.querySelector("#ContentSelectDropdown > menupopup");
if (!popup || popup.state !== "open") return JSON.stringify(null);
const items = popup.querySelectorAll("menuitem");
const outer = popup.getOuterScreenRect(), client = popup.getBoundingClientRect(), item = items[index].getBoundingClientRect();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
const origin = win.windowUtils.toScreenRectInCSSUnits(b.left, b.top, 1, 1);
return JSON.stringify({x: outer.left + (item.x - client.x) + item.width / 2 - origin.left, y: outer.top + (item.y - client.y) + item.height / 2 - origin.top});
"""


#: True once the document is 500 ms past its response and has drawn two frames since.
TAKES_INPUT_JS = """(() => {
    if (performance.now() - performance.getEntriesByType('navigation')[0].responseStart <= 500) return false;
    const root = document.documentElement;
    if (!root.dataset.asked) {
        root.dataset.asked = '1';
        requestAnimationFrame(() => requestAnimationFrame(() => { root.dataset.painted = '1'; }));
    }
    return root.dataset.painted === '1';
})()"""


def _retail(url: str, upload: str) -> Record:
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        session.set_inner_size((800, 600))
        driver = RetailDriver(session)
        driver.goto(url)
        origin = driver.chrome.script(ORIGIN_JS)
        system = SystemInput()

        def pump() -> None:
            driver.wait_for_timeout(50)

        def wait_for(what: str, found: Callable[[], Any]) -> None:
            assert wait_until(found, _DEADLINE_S, pump), "BROKEN CONTROL (retail, system input): %s; the window in front is %r, its focused control holds %r" % (
                what, system.foreground(), system.focused_text())

        def at(x: float, y: float) -> None:
            system.move((origin["x"] + x) * origin["dpr"], (origin["y"] + y) * origin["dpr"])
            system.button(("down", "left"))
            system.button(("up", "left"))

        def click(element: str, across: float = 0.5) -> None:
            """A click in ``element``, ``across`` its width from its left edge."""
            box = driver.eval("(r => [r.left, r.top, r.width, r.height])(document.getElementById('%s').getBoundingClientRect())" % element)
            at(box[0] + box[2] * across, box[1] + box[3] / 2)

        def typed(keys: str) -> None:
            for key in keys:
                system.key(key)

        def select_text() -> None:
            click("t")
            wait_for("the click never gave #t the focus", lambda: driver.eval("document.activeElement.id === 't'"))
            system.key("a", "control")

        def press() -> None:
            system.key("tab")
            system.key("x")

        def select_option() -> None:
            click("s")
            item: List[Any] = [None]

            def opened() -> bool:
                item[0] = driver.chrome.script(ITEM_JS, (1,))
                return item[0] is not None

            wait_for("the dropdown of the select never opened", opened)
            at(item[0]["x"], item[0]["y"])

        def date() -> None:
            click("d", 0.05)        # the first field of the box, the month of the US order of the runners' locale
            typed("03042026")

        def dialog(element: str, across: float, ready: Callable[[str], bool], fill_in: Callable[[Any], None], items: Tuple[int, ...] = ()) -> None:
            """The dialog of the system a click on ``element`` opens, with the controls ``items``, filled in and closed with OK."""
            click(element, across)
            found: List[Any] = [None]

            def opened() -> bool:
                found[0] = system.dialog_in_front(*items)
                return found[0] is not None and ready(system.foreground()[1])

            wait_for("the dialog of the system never opened on #%s" % element, opened)
            fill_in(found[0])
            # OK by the command of its button, posted once, and not by Enter: the listeners hear the dialog closing with OK, however it was closed. Enter goes to
            # whatever has the focus, and on the runner the colour dialog was left open, the focus still on the grid of its basic colours, after the keys sent for it.
            system.press_ok(found[0])
            pressed = [time.monotonic()]

            def closed() -> bool:
                if system.foreground()[0] != "#32770":
                    return True
                if time.monotonic() - pressed[0] >= 5.0 and opened():
                    # Still open long after OK: what was put in can be lost before OK is taken (the dialog then does not close), so it is put in and pressed again.
                    fill_in(found[0])
                    system.press_ok(found[0])
                    pressed[0] = time.monotonic()
                return False

            wait_for("the dialog of the system on #%s never closed" % element, closed)

        def files() -> None:
            def name(window: Any) -> None:
                # Put in at once, not typed, and held there before OK: the listeners hear the dialog closing with a file, however
                # its name box was filled, and on the runner the box was found empty afterwards, with the dialog still open.
                held: List[str] = []          # what the box held each time the path was put in
                since = [0.0]

                def stays() -> bool:
                    text = system.focused_text()
                    if text != upload:
                        held.append(text)
                        system.set_focused_text(upload)
                        since[0] = time.monotonic()
                    return time.monotonic() - since[0] >= 2.0

                wait_for("the name box of the dialog on #f does not keep the path", stays)
                print("the name box of the dialog on #f held %r each time the path was put in" % held)     # shown with a failure

            dialog("f", 0.08, lambda control: control == "Edit", name)

        def color() -> None:
            def red(window: Any) -> None:
                # Put in at once, as the name of the file is, in each field by its id: no control has to have the focus.
                for item, value in zip(_COLOR_FIELDS, ("255", "0", "0")):
                    system.set_item_text(window, item, value)

            dialog("c", 0.5, lambda control: True, red, _COLOR_FIELDS)

        def takes_input() -> bool:
            return driver.eval(TAKES_INPUT_JS)

        # Retail takes no input of the user in the first moments of a document (dom.input_events.security.minNumTicks and minTimeElapsedInMS, on in this
        # reference: _retail_input_floor), and a press sent then is lost for good. The first gesture waits for what tests/_input_of_a_client.py waits for
        # in a document made late: 500 ms of the page's own clock since the response, and two frames drawn.
        wait_for("the document never began to take input", takes_input)
        return _perform(lambda expression: driver.eval(expression), {
            "focus": lambda: click("t"),
            "fill": lambda: typed("ab"),
            "focus another": lambda: system.key("tab"),
            "blur": lambda: at(600, 450),
            "select text": select_text,
            "press": press,
            "select option": select_option,
            "date": date,
            "range": lambda: click("r", 0.7),
            "files": files,
            "color": color,
        }, pump)


def _ours(firefox_binary: str, url: str, upload: str) -> Record:
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False, locale="en-US") as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load")

        return _perform(lambda expression: page.evaluate("() => (%s)" % expression), {
            "focus": lambda: page.focus("#t"),
            "fill": lambda: page.fill("#t", "ab"),
            "focus another": lambda: page.focus("#u"),
            "blur": lambda: page.locator("#u").blur(),
            "select text": lambda: page.locator("#t").select_text(),
            "press": lambda: page.locator("#u").press("x"),
            "select option": lambda: page.select_option("#s", "b"),
            "date": lambda: page.fill("#d", "2026-03-04"),
            "range": lambda: page.fill("#r", "70"),
            "files": lambda: page.set_input_files("#f", upload),
            "color": lambda: page.fill("#c", "#ff0000"),
        }, pump=lambda: page.wait_for_timeout(50))


def test_the_listeners_of_a_call_that_focuses_get_the_checkpoints_of_a_users_gesture(firefox_binary, monkeypatch, tmp_path):
    upload = tmp_path / "upload.txt"
    upload.write_text("x", encoding="ascii")
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        url = sites.url("A", "/page")
        retail = None
        if sys.platform == "win32":
            monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
            retail = _retail(url, str(upload))
            assert not _differences(retail), "BROKEN CONTROL: retail driven by the system's input does not read as the table of this test says: %s" % "; ".join(_differences(retail))
        ours = _ours(firefox_binary, url, str(upload))
    assert not _differences(ours), ("per event, whether the first listener's microtask had run when the second listener ran, where ours differs from retail's gesture: %s\nretail: %r\nours: %r"
                                    % ("; ".join(_differences(ours)), retail, ours))
