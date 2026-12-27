"""A move under the pointer lock has the movement of a real mouse.

A page that holds the pointer lock reads the mouse through ``movementX``/``movementY``, and ``clientX``/``clientY`` stay where the lock found them. Our client says where its pointer is as a
point of the page; that point, handed to Firefox as it was, was read against the centre of the window the lock had put the cursor on, so a move of twenty pixels carried a movement of hundreds.

THE SOURCE OF THE EXPECTATION is retail Firefox 162 driven by the real mouse of the system (``SendInput``), measured in the same run on Windows: five moves of the system cursor by (20, 10)
from where the lock left it, then four long ones that take it out of the middle half of the window, where Firefox puts it back on the centre, then twenty growing ones, a press and a release, and one more
move after the lock, from where the lock found the cursor (Firefox puts it back there). On Linux there is no retail build and no system mouse, so ours is held to the rule alone, which the Windows leg
proves on retail.

Our client has no cursor for Firefox to put back: its points go on from where the last one was, and the twenty growing moves take them far past the right and bottom edges of the viewport. Under the
lock the mouse is a movement, which has no edge: every one of those moves reaches the page with its step, and the press reaches it where the lock found the cursor. Without the lock a point outside the
viewport never reaches the page (the second test).

The lock is taken by the top document and by a frame of another site. Ours runs on the hidden desktop and, on Windows, also with its window on the screen and in front: only there does Firefox
put the cursor of the system on the centre of the window. A window opened by a process of a test does not get the front of the desktop by itself, so retail's and ours are asked for it: otherwise
the mouse of the system would go to whatever window covers that point of the screen.

It carries ``wall_clock``: the system cursor and the window in front are one per desktop.
"""
from __future__ import annotations

import ctypes
import json
import sys
from typing import Any, Callable, Dict, List, Tuple

import pytest

from _fission_frames import Sites
from _foreign_window import browser_window, take_the_front
from _system_input import SystemInput
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

_DEADLINE_S = 30.0
STEP = (20, 10)
#: The moves under the lock, each from where the pointer is: five small ones, four long ones that cross the edge of the middle half of the window, where Firefox puts the cursor back on the centre, and
#: twenty growing ones that take our client's point far past the right and bottom edges of the viewport.
TRAVEL = [STEP] * 5 + [(130, 80)] * 4 + [(8 * i, 4 * i) for i in range(1, 21)]
#: The viewport of both browsers, and a point outside it.
VIEWPORT = (800, 500)
OUTSIDE = (900, 560)
#: Where the lock is taken, in CSS pixels of the document that takes it, and where that document starts in the top one.
CLICK = (100, 75)
ORIGIN_OF = {"top": (0, 0), "frame": (300, 20)}

# The records are the text of an element: both drivers read it the same way (Marionette sees no expando of the page).
LOCKER = """<div id=l style='position:absolute;left:0;top:0;width:200px;height:150px;background:#888'>l</div>
<pre id=log hidden></pre><pre id=heard hidden></pre><script>
document.getElementById('l').addEventListener('click', e => e.currentTarget.requestPointerLock());
for (const type of ['mousedown', 'click', 'pointerlockerror'])
  document.addEventListener(type, e => { document.getElementById('heard').textContent += e.type + ' '; }, true);
for (const type of ['mousemove', 'pointermove', 'mousedown', 'mouseup'])
  document.addEventListener(type, e => {
    document.getElementById('log').textContent += JSON.stringify([e.type, e.movementX, e.movementY, e.clientX, e.clientY]) + '\\n';
  }, true);
</script>"""
PAGE = ("<!doctype html><title>t</title><body style='margin:0'>"
        "<iframe src='@FRAME@' style='position:absolute;left:300px;top:20px;width:300px;height:200px;border:0'></iframe>" + LOCKER)
FRAME = "<!doctype html><title>f</title><body style='margin:0'>" + LOCKER

READ = "document.getElementById('log').textContent"
CLEAR = "(document.getElementById('log').textContent = '')"
LOCKED = "!!document.pointerLockElement"
HEARD = "document.getElementById('heard').textContent"
UNLOCK = "(document.exitPointerLock(), true)"


def _moves(text: str, kind: str = "mousemove") -> List[List[int]]:
    """``[movementX, movementY, clientX, clientY]`` of each event of ``kind`` the page recorded."""
    return [row[1:] for row in (json.loads(line) for line in text.splitlines()) if row[0] == kind]


def _walk(where: str, evaluate: Callable[[str, str], Any], click: Callable, press: Callable, position: Callable, move_to: Callable, pump: Callable, settled: Callable) -> Dict[str, str]:
    """The lock taken in the document ``where``, the moves of :data:`TRAVEL` and a press under it, the lock ended and one more move by :data:`STEP` from where the lock was taken: the events
    under the lock and after it.

    ``position`` and ``move_to`` speak of the pointer in CSS pixels of the top document: the cursor of the system for retail, the point the client last asked for ours."""

    def read() -> str:
        return evaluate(where, READ)

    def move(x: float, y: float) -> None:
        before = len(_moves(read()))
        move_to(x, y)
        assert wait_until(lambda: len(_moves(read())) > before, _DEADLINE_S, pump), "the page never heard the move to (%s, %s) (%s): %r" % (x, y, where, read())

    def quiet() -> None:
        seen = [None]

        def same() -> bool:
            before, seen[0] = seen[0], read()
            return before == seen[0]

        assert wait_until(same, _DEADLINE_S, lambda: [pump() for _ in range(4)]), "the events never stopped (%s): %r" % (where, read())

    def arrive(x: float, y: float) -> None:
        """The pointer comes over the element before the press, and its document hears it. A frame of another process that is not on the screen yet does not get a move, the document above it does: the
        pointer comes again, one pixel away, until the document hears it. Nothing is measured here."""
        before = len(_moves(read()))
        again = [0]

        def come() -> None:
            pump()
            if len(_moves(read())) == before:
                again[0] += 1
                move_to(x + again[0] % 2, y)

        move_to(x, y)
        assert wait_until(lambda: len(_moves(read())) > before, _DEADLINE_S, come), "the pointer never arrived at (%s, %s) (%s); the top document heard %r" % (x, y, where, evaluate("top", READ))
        if again[0]:
            print("ARRIVE|%s|%d more moves; the top document heard %r" % (where, again[0], evaluate("top", READ)[-300:]), flush=True)

    target = (ORIGIN_OF[where][0] + CLICK[0], ORIGIN_OF[where][1] + CLICK[1])
    arrive(target[0] - STEP[0], target[1] - STEP[1])
    move(*target)
    click(*target)
    assert wait_until(lambda: evaluate(where, LOCKED), _DEADLINE_S, pump), "the page never got the pointer lock (%s), it heard %r" % (where, evaluate(where, HEARD))
    settled("locked")
    quiet()
    evaluate(where, CLEAR)
    for dx, dy in TRAVEL:
        x, y = position()                               # retail: the cursor of the system, wherever Firefox put it; ours: the last point asked
        move(x + dx, y + dy)
    press()                                             # where the pointer is: retail's cursor is in the window, our client's point is past its edges
    assert wait_until(lambda: len(_moves(read(), "mouseup")) > 0, _DEADLINE_S, pump), "the page never heard the press under the lock (%s): %r" % (where, read())
    quiet()
    locked = read()
    evaluate(where, UNLOCK)
    assert wait_until(lambda: not evaluate(where, LOCKED), _DEADLINE_S, pump), "the pointer lock never ended (%s)" % where
    settled("unlocked")
    quiet()
    evaluate(where, CLEAR)
    move(target[0] + STEP[0], target[1] + STEP[1])      # Firefox put the cursor back where the lock found it
    return {"locked": locked, "after": read()}


def _wrong(walk: Dict[str, str]) -> List[str]:
    """What breaks the rule of a real mouse: under the lock one ``mousemove`` per move, each with the movement of the move (a pixel of rounding), their sum the whole travel, ``clientX``/``clientY``
    where the lock found them; the first ``mousemove`` after the lock with the movement and the point of a move from there."""
    wrong = []
    locked, after = _moves(walk["locked"]), _moves(walk["after"])
    if len(locked) != len(TRAVEL):
        wrong.append("%d mousemove for %d moves under the lock" % (len(locked), len(TRAVEL)))
    for (x, y, _, _), step in zip(locked, TRAVEL):
        if abs(x - step[0]) > 1 or abs(y - step[1]) > 1:
            wrong.append("a move of %r under the lock carried the movement (%d, %d)" % (step, x, y))
    total = (sum(row[0] for row in locked), sum(row[1] for row in locked))
    travelled = (sum(dx for dx, _ in TRAVEL), sum(dy for _, dy in TRAVEL))
    if abs(total[0] - travelled[0]) > 1 or abs(total[1] - travelled[1]) > 1:
        wrong.append("the movements under the lock add up to %r, the pointer travelled %r" % (total, travelled))
    frozen = sorted({(row[2], row[3]) for row in locked})
    if len(frozen) != 1 or abs(frozen[0][0] - CLICK[0]) > 1 or abs(frozen[0][1] - CLICK[1]) > 1:
        wrong.append("clientX/clientY under the lock are %r, the lock was taken at %r" % (frozen, CLICK))
    pressed = [row for kind in ("mousedown", "mouseup") for row in _moves(walk["locked"], kind)]
    if len(pressed) != 2 or any(abs(row[2] - CLICK[0]) > 1 or abs(row[3] - CLICK[1]) > 1 for row in pressed):
        wrong.append("the press under the lock gave %r, a real mouse gives one mousedown and one mouseup at %r" % (pressed, CLICK))
    expected = [STEP[0], STEP[1], CLICK[0] + STEP[0], CLICK[1] + STEP[1]]
    if not after or any(abs(a - b) > 1 for a, b in zip(after[0], expected)):
        wrong.append("the first move of %r after the lock is %r, a real mouse gives %r" % (STEP, after[:1], expected))
    return wrong


def _differs(retail: Dict[str, str], ours: Dict[str, str]) -> List[str]:
    """The events whose movement or point is not retail's: every move and the press under the lock, the first move after it."""
    differ = []
    for phase, count in (("locked", None), ("after", 1)):
        for kind in ("mousemove", "pointermove", "mousedown", "mouseup"):
            ref, mine = (_moves(walk[phase], kind)[:count] for walk in (retail, ours))
            if len(ref) != len(mine) or any(abs(x - y) > 1 for a, b in zip(ref, mine) for x, y in zip(a, b)):
                differ.append("%s %s: retail %r, ours %r" % (phase, kind, ref, mine))
    return differ


def _retail(url: str, where: str) -> Dict[str, str]:
    from ctypes import wintypes

    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        session.set_inner_size(VIEWPORT)
        driver = RetailDriver(session)
        driver.goto(url)
        assert wait_until(lambda: driver.eval_in_frame("!!document.getElementById('log')"), _DEADLINE_S, lambda: driver.wait_for_timeout(100)), "BROKEN CONTROL: retail never loaded the frame"
        origin = driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
""")
        window = browser_window()
        assert window and take_the_front(window), "BROKEN CONTROL: the window of retail did not get the front of the desktop"
        mouse = SystemInput()

        def position() -> Tuple[float, float]:
            point = wintypes.POINT()
            assert mouse._user32.GetCursorPos(ctypes.byref(point))
            return point.x / origin["dpr"] - origin["x"], point.y / origin["dpr"] - origin["y"]

        def move_to(x: float, y: float) -> None:
            mouse.move((origin["x"] + x) * origin["dpr"], (origin["y"] + y) * origin["dpr"])

        def press() -> None:
            mouse.button(("down", "left"))
            mouse.button(("up", "left"))

        def click(x: float, y: float) -> None:
            move_to(x, y)
            press()

        def pump() -> None:
            driver.wait_for_timeout(50)

        def settled(phase: str) -> None:
            # under the lock Firefox holds the cursor on the centre of the window; after it, the cursor is back where the lock found it
            at = (ORIGIN_OF[where][0] + CLICK[0], ORIGIN_OF[where][1] + CLICK[1])

            def there() -> bool:
                x, y = position()
                return abs(x - at[0]) <= 2 and abs(y - at[1]) <= 2

            expected = phase == "unlocked"
            assert wait_until(lambda: there() == expected, _DEADLINE_S, pump), "BROKEN CONTROL: the cursor of retail is at %r once %s, the lock was taken at %r" % (position(), phase, at)

        return _walk(where, lambda document, expression: driver.eval(expression) if document == "top" else driver.eval_in_frame(expression), click, press, position, move_to, pump, settled)


def _ours(firefox_binary: str, url: str, where: str, headless: bool) -> Dict[str, str]:
    from invisible_playwright import InvisiblePlaywright

    pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=headless, humanize=False) as browser:
        page = browser.new_context(viewport={"width": VIEWPORT[0], "height": VIEWPORT[1]}).new_page()
        page.goto(url, wait_until="load")

        def frame():
            return [f for f in page.frames if f != page.main_frame][0]

        assert wait_until(lambda: len(page.frames) == 2 and frame().evaluate("() => !!document.getElementById('log')"), _DEADLINE_S, lambda: page.wait_for_timeout(100))
        if not headless:
            page.bring_to_front()
            window = browser_window()
            assert window and take_the_front(window), "the window of the browser did not get the front of the desktop"
        asked = [0.0, 0.0]

        def move_to(x: float, y: float) -> None:
            asked[:] = [x, y]
            page.mouse.move(x, y)

        def press() -> None:
            page.mouse.down()
            page.mouse.up()

        def click(x: float, y: float) -> None:
            move_to(x, y)
            press()

        def evaluate(document: str, expression: str):
            return (page if document == "top" else frame()).evaluate("() => (%s)" % expression)

        return _walk(where, evaluate, click, press, lambda: tuple(asked), move_to, lambda: page.wait_for_timeout(50), lambda phase: None)


@pytest.mark.parametrize("where", ["top", "frame"])
def test_a_move_under_pointer_lock_has_the_movement_of_a_real_mouse(firefox_binary, monkeypatch, where):
    with Sites() as sites:
        sites.route("B", "/frame", FRAME)
        sites.route("A", "/page", PAGE.replace("@FRAME@", sites.url("B", "/frame")))
        url = sites.url("A", "/page")
        retail = None
        if sys.platform == "win32":
            monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
            retail = _retail(url, where)
            assert not _wrong(retail), "BROKEN CONTROL: retail driven by the system mouse does not follow the rule: %r" % _wrong(retail)
        for headless in (True, False) if sys.platform == "win32" else (True,):
            ours = _ours(firefox_binary, url, where, headless)
            assert not _wrong(ours), "headless=%s, the movement under the pointer lock is not that of a real mouse: %r" % (headless, _wrong(ours))
            if retail is not None:
                assert not _differs(retail, ours), "headless=%s, events that are not retail's: %s" % (headless, "; ".join(_differs(retail, ours)))


def test_a_point_outside_the_viewport_without_the_lock_never_reaches_the_page(firefox_binary):
    """A move, a press and a release outside the viewport, then a move back inside: the page hears the two moves inside and nothing of the rest, as when the mouse of a person leaves the window."""
    from invisible_playwright import InvisiblePlaywright

    with Sites() as sites:
        sites.route("A", "/page", FRAME)
        pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = browser.new_context(viewport={"width": VIEWPORT[0], "height": VIEWPORT[1]}).new_page()
            page.goto(sites.url("A", "/page"), wait_until="load")

            def read() -> str:
                return page.evaluate("() => (%s)" % READ)

            def heard(point: List[int]) -> bool:
                return any(row[2:] == point for row in _moves(read()))

            page.mouse.move(100, 75)
            assert wait_until(lambda: heard([100, 75]), _DEADLINE_S, lambda: page.wait_for_timeout(50)), "BROKEN CONTROL: the page never heard a move inside it: %r" % read()
            page.mouse.move(*OUTSIDE)
            page.mouse.down()
            page.mouse.up()
            page.mouse.move(120, 85)
            assert wait_until(lambda: heard([120, 85]), _DEADLINE_S, lambda: page.wait_for_timeout(50)), "the page never heard the move back inside it: %r" % read()
            rows = [json.loads(line) for line in read().splitlines()]
            wrong = [row for row in rows if row[0] in ("mousedown", "mouseup") or not (0 <= row[3] <= VIEWPORT[0] and 0 <= row[4] <= VIEWPORT[1])]
            assert not wrong, "without the lock a point outside the viewport reached the page: %r" % wrong
