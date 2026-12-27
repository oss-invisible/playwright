"""A move under the pointer lock has the movement of a real mouse.

A page that holds the pointer lock reads the mouse through ``movementX``/``movementY``, and ``clientX``/``clientY`` stay where the lock found them. Our client says where its pointer is as a
point of the page; that point, handed to Firefox as it was, was read against the centre of the window the lock had put the cursor on, so a move of twenty pixels carried a movement of hundreds.

THE SOURCE OF THE EXPECTATION is retail Firefox 162 driven by the real mouse of the system (``SendInput``), measured in the same run on Windows: five moves of the system cursor by (20, 10)
from where the lock left it, then four long ones that take it out of the middle half of the window, where Firefox puts it back on the centre, then twenty growing ones, a press and a release, and one more
move after the lock, from where the lock found the cursor (Firefox puts it back there). On Linux there is no retail build and no system mouse, so ours is held to the rule alone, which the Windows leg
proves on retail.

Our client has no cursor for Firefox to put back: its points go on from where the last one was, and the twenty growing moves take them far past the right and bottom edges of the viewport. Under the
lock the mouse is a movement, which has no edge: every one of those moves reaches the page with its step, and the press reaches it where the lock found the cursor. Without the lock a point outside the
viewport never reaches the page (the last test).

THE LOCK TAKEN AGAIN. A page ends its lock and takes it again in one press, with no input of the mouse in between. Firefox puts the cursor on the centre again, so the first move under the second lock
has the movement of that move and nothing of where the pointer was under the first one. The second test compares it with retail.

THE WHEEL UNDER THE LOCK. Firefox gives it to the element that holds the lock and reads ``clientX``/``clientY``/``screenX``/``screenY`` from the point before the lock, so where the wheel
is born cannot be read by a page. The third test compares it with retail: one notch, the pointer of our client past the edges of the viewport, retail's where Firefox holds it.

The lock is taken by the top document and by a frame of another site. Ours runs on the hidden desktop and, on Windows, also with its window on the screen and in front: only there does Firefox
put the cursor of the system on the centre of the window. A window opened by a process of a test does not get the front of the desktop by itself, so retail's and ours are asked for it: otherwise
the mouse of the system would go to whatever window covers that point of the screen.

It carries ``wall_clock``: the system cursor and the window in front are one per desktop.
"""
from __future__ import annotations

import ctypes
import json
import sys
from typing import Any, Callable, Dict, List, NamedTuple, Tuple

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
#: How long a wheel that may never reach the page is waited for: what arrived is what is compared with retail's.
_WHEEL_S = 10.0
ORIGIN_OF = {"top": (0, 0), "frame": (300, 20)}

# The records are the text of an element: both drivers read it the same way (Marionette sees no expando of the page).
LOCKER = """<div id=l style='position:absolute;left:0;top:0;width:200px;height:150px;background:#888'>l</div>
<pre id=log hidden></pre><pre id=heard hidden></pre><script>
document.getElementById('l').addEventListener('click', e => {
  // Armed by a test: this press ends the lock and takes it again, with no input of the mouse in between.
  if (e.currentTarget.dataset.again) { delete e.currentTarget.dataset.again; document.exitPointerLock(); }
  e.currentTarget.requestPointerLock();
});
document.addEventListener('pointerlockchange', () => { document.getElementById('heard').textContent += document.pointerLockElement ? 'taken ' : 'left '; });
for (const type of ['mousedown', 'click', 'pointerlockerror'])
  document.addEventListener(type, e => { document.getElementById('heard').textContent += e.type + ' '; }, true);
const record = row => { document.getElementById('log').textContent += JSON.stringify(row) + '\\n'; };
let pointer = [0, 0];
document.addEventListener('mousemove', e => { pointer = [e.screenX, e.screenY]; }, true);
for (const type of ['mousemove', 'pointermove', 'mousedown', 'mouseup'])
  document.addEventListener(type, e => record([e.type, e.movementX, e.movementY, e.clientX, e.clientY]), true);
// screenX/screenY of a wheel against those of the last mousemove: 0, 0 for a wheel read where the pointer was.
document.addEventListener('wheel', e => record([e.type, e.deltaX, e.deltaY, e.clientX, e.clientY, e.target.id, e.deltaMode, e.screenX - pointer[0], e.screenY - pointer[1]]),
                          {capture: true, passive: true});
</script>"""
PAGE = ("<!doctype html><title>t</title><body style='margin:0'>"
        "<iframe src='@FRAME@' style='position:absolute;left:300px;top:20px;width:300px;height:200px;border:0'></iframe>" + LOCKER)
FRAME = "<!doctype html><title>f</title><body style='margin:0'>" + LOCKER

READ = "document.getElementById('log').textContent"
CLEAR = "(document.getElementById('log').textContent = '')"
LOCKED = "!!document.pointerLockElement"
HEARD = "document.getElementById('heard').textContent"
UNLOCK = "(document.exitPointerLock(), true)"
ARM = "(document.getElementById('l').dataset.again = '1', true)"


def _moves(text: str, kind: str = "mousemove") -> List[List[Any]]:
    """Each event of ``kind`` the page recorded, without its type: ``[movementX, movementY, clientX, clientY]`` for the mouse, see the page for the wheel."""
    return [row[1:] for row in (json.loads(line) for line in text.splitlines()) if row[0] == kind]


class _Browser(NamedTuple):
    """One of the two browsers, with the lock to be taken in the document ``where``. ``position`` and ``move_to`` speak of the pointer in CSS pixels of the top document: the cursor of the system
    for retail, the point the client last asked for ours. ``leave`` takes our client's point out of the viewport and leaves retail's cursor where Firefox holds it."""

    where: str
    evaluate: Callable[[str, str], Any]
    click: Callable
    press: Callable
    position: Callable
    move_to: Callable
    leave: Callable
    wheel: Callable
    pump: Callable
    settled: Callable

    def read(self) -> str:
        return self.evaluate(self.where, READ)

    def clear(self) -> None:
        self.evaluate(self.where, CLEAR)

    def move(self, x: float, y: float) -> None:
        before = len(_moves(self.read()))
        self.move_to(x, y)
        assert wait_until(lambda: len(_moves(self.read())) > before, _DEADLINE_S, self.pump), "the page never heard the move to (%s, %s) (%s): %r" % (x, y, self.where, self.read())

    def quiet(self) -> None:
        seen = [None]

        def same() -> bool:
            before, seen[0] = seen[0], self.read()
            return before == seen[0]

        assert wait_until(same, _DEADLINE_S, lambda: [self.pump() for _ in range(4)]), "the events never stopped (%s): %r" % (self.where, self.read())

    def arrive(self, x: float, y: float) -> None:
        """The pointer comes over the element before the press, and its document hears it. A frame of another process that is not on the screen yet does not get a move, the document above it does: the
        pointer comes again, one pixel away, until the document hears it. Nothing is measured here."""
        before = len(_moves(self.read()))
        again = [0]

        def come() -> None:
            self.pump()
            if len(_moves(self.read())) == before:
                again[0] += 1
                self.move_to(x + again[0] % 2, y)

        self.move_to(x, y)
        assert wait_until(lambda: len(_moves(self.read())) > before, _DEADLINE_S, come), "the pointer never arrived at (%s, %s) (%s); the top document heard %r" % (x, y, self.where, self.evaluate("top", READ))
        if again[0]:
            print("ARRIVE|%s|%d more moves; the top document heard %r" % (self.where, again[0], self.evaluate("top", READ)[-300:]), flush=True)

    def lock(self) -> Tuple[int, int]:
        """The lock taken by a press on the element, and the record empty: the point the lock was taken at, in the top document."""
        target = (ORIGIN_OF[self.where][0] + CLICK[0], ORIGIN_OF[self.where][1] + CLICK[1])
        self.arrive(target[0] - STEP[0], target[1] - STEP[1])
        self.move(*target)
        self.click(*target)
        assert wait_until(lambda: self.evaluate(self.where, LOCKED), _DEADLINE_S, self.pump), "the page never got the pointer lock (%s), it heard %r" % (self.where, self.evaluate(self.where, HEARD))
        self.settled("locked")
        self.quiet()
        self.clear()
        return target

    def unlock(self) -> None:
        self.evaluate(self.where, UNLOCK)
        assert wait_until(lambda: not self.evaluate(self.where, LOCKED), _DEADLINE_S, self.pump), "the pointer lock never ended (%s)" % self.where
        self.settled("unlocked")
        self.quiet()
        self.clear()


def _walk(browser: _Browser) -> Dict[str, str]:
    """The lock taken, the moves of :data:`TRAVEL` and a press under it, the lock ended and one more move by :data:`STEP` from where the lock was taken: the events under the lock and after it."""
    target = browser.lock()
    for dx, dy in TRAVEL:
        x, y = browser.position()                       # retail: the cursor of the system, wherever Firefox put it; ours: the last point asked
        browser.move(x + dx, y + dy)
    browser.press()                                     # where the pointer is: retail's cursor is in the window, our client's point is past its edges
    assert wait_until(lambda: len(_moves(browser.read(), "mouseup")) > 0, _DEADLINE_S, browser.pump), "the page never heard the press under the lock (%s): %r" % (browser.where, browser.read())
    browser.quiet()
    locked = browser.read()
    browser.unlock()
    browser.move(target[0] + STEP[0], target[1] + STEP[1])  # Firefox put the cursor back where the lock found it
    return {"locked": locked, "after": browser.read()}


def _retake(browser: _Browser) -> Dict[str, str]:
    """The lock taken, the pointer moved off the centre under it, then the page ends the lock and takes it again in one press: the first move under the second lock, and the first one after it."""
    browser.lock()
    for _ in range(2):
        x, y = browser.position()
        browser.move(x + 60, y + 40)
    browser.evaluate(browser.where, ARM)
    browser.press()
    assert wait_until(lambda: browser.evaluate(browser.where, HEARD).split().count("taken") == 2, _DEADLINE_S, browser.pump), "the page never took the lock again (%s), it heard %r" % (
        browser.where, browser.evaluate(browser.where, HEARD))
    browser.settled("locked")
    browser.quiet()
    browser.clear()
    x, y = browser.position()
    browser.move(x + STEP[0], y + STEP[1])
    browser.quiet()
    locked = browser.read()
    # The second lock found the cursor on the centre the first one held it at: where an unlock leaves it says nothing about the lock taken again, so
    # the lock is ended with no check of the cursor.
    browser.evaluate(browser.where, UNLOCK)
    assert wait_until(lambda: not browser.evaluate(browser.where, LOCKED), _DEADLINE_S, browser.pump), "the pointer lock never ended (%s)" % browser.where
    return {"locked": locked}


def _turn(browser: _Browser) -> Dict[str, str]:
    """The lock taken, our client's point sent out of the viewport, and one notch of the wheel towards the user."""
    browser.lock()
    browser.leave()
    browser.quiet()
    browser.clear()
    browser.wheel()
    wait_until(lambda: len(_moves(browser.read(), "wheel")) > 0, _WHEEL_S, browser.pump)  # not asserted here: a wheel that never comes is compared as none
    browser.quiet()
    heard = browser.read()
    browser.unlock()
    return {"locked": heard}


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
    return wrong + _wrong_after(after)


def _wrong_after(after: List[List[Any]]) -> List[str]:
    """The first ``mousemove`` after the lock has the movement and the point of a move by :data:`STEP` from where the lock was taken."""
    expected = [STEP[0], STEP[1], CLICK[0] + STEP[0], CLICK[1] + STEP[1]]
    if not after or any(abs(a - b) > 1 for a, b in zip(after[0], expected)):
        return ["the first move of %r after the lock is %r, a real mouse gives %r" % (STEP, after[:1], expected)]
    return []


def _wrong_retake(walk: Dict[str, str]) -> List[str]:
    """What breaks the rule of a real mouse once the lock is taken again: one ``mousemove`` for the first move, with the movement of that move; then the first move after the lock as for any lock."""
    rows = _moves(walk["locked"])
    wrong = []
    if len(rows) != 1 or abs(rows[0][0] - STEP[0]) > 1 or abs(rows[0][1] - STEP[1]) > 1:
        wrong.append("the first move of %r under the lock taken again gave %r, a real mouse gives one mousemove with that movement" % (STEP, rows))
    return wrong


def _differs(retail: Dict[str, str], ours: Dict[str, str]) -> List[str]:
    """The events whose movement or point is not retail's: every move and the press under the lock, the first move after it."""
    differ = []
    for phase, count in (("locked", None), ("after", 1)):
        if phase not in retail:
            continue
        for kind in ("mousemove", "pointermove", "mousedown", "mouseup"):
            ref, mine = (_moves(walk[phase], kind)[:count] for walk in (retail, ours))
            if len(ref) != len(mine) or any(abs(x - y) > 1 for a, b in zip(ref, mine) for x, y in zip(a, b)):
                differ.append("%s %s: retail %r, ours %r" % (phase, kind, ref, mine))
    return differ


def _wrong_wheel(turn: Dict[str, str]) -> List[str]:
    """What breaks the rule of a wheel under the lock: one ``wheel`` on the element that holds it, downwards, read where the lock found the cursor."""
    rows = _moves(turn["locked"], "wheel")
    if len(rows) != 1:
        return ["%d wheel events for one notch under the lock: %r" % (len(rows), rows)]
    delta_x, delta_y, client_x, client_y, target = rows[0][:5]
    wrong = []
    if delta_x != 0 or delta_y <= 0:
        wrong.append("the notch towards the user gave deltaX %r, deltaY %r" % (delta_x, delta_y))
    if abs(client_x - CLICK[0]) > 1 or abs(client_y - CLICK[1]) > 1:
        wrong.append("the wheel under the lock has clientX/clientY (%r, %r), the lock was taken at %r" % (client_x, client_y, CLICK))
    if target != "l":
        wrong.append("the wheel under the lock reached %r, not the element that holds the lock" % target)
    return wrong


def _differs_wheel(retail: Dict[str, str], ours: Dict[str, str]) -> List[str]:
    """The wheel is not retail's: its target, ``deltaX``/``deltaY``/``deltaMode``, its point on the document and on the screen."""
    ref, mine = (_moves(turn["locked"], "wheel") for turn in (retail, ours))
    same = len(ref) == len(mine) and all(x == y if isinstance(x, str) else abs(x - y) <= 1 for a, b in zip(ref, mine) for x, y in zip(a, b))
    return [] if same else ["wheel: retail %r, ours %r" % (ref, mine)]


def _retail(url: str, where: str, story: Callable[[_Browser], Dict[str, str]]) -> Dict[str, str]:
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

        def wheel() -> None:
            mouse.wheel(-120)                               # one notch towards the user, over the window under the cursor

        def settled(phase: str) -> None:
            # under the lock Firefox holds the cursor on the centre of the window; after it, the cursor is back where the lock found it
            at = (ORIGIN_OF[where][0] + CLICK[0], ORIGIN_OF[where][1] + CLICK[1])

            def there() -> bool:
                x, y = position()
                return abs(x - at[0]) <= 2 and abs(y - at[1]) <= 2

            expected = phase == "unlocked"
            assert wait_until(lambda: there() == expected, _DEADLINE_S, pump), "BROKEN CONTROL: the cursor of retail is at %r once %s, the lock was taken at %r" % (position(), phase, at)

        def evaluate(document: str, expression: str):
            return driver.eval(expression) if document == "top" else driver.eval_in_frame(expression)

        return story(_Browser(where, evaluate, click, press, position, move_to, lambda: None, wheel, pump, settled))


def _ours(firefox_binary: str, url: str, where: str, headless: bool, story: Callable[[_Browser], Dict[str, str]]) -> Dict[str, str]:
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

        def wheel() -> None:
            page.mouse.wheel(0, 1)                          # the least distance down: the client turns one notch


        def pump() -> None:
            page.wait_for_timeout(50)

        return story(_Browser(where, evaluate, click, press, lambda: tuple(asked), move_to, lambda: move_to(*OUTSIDE), wheel, pump, lambda phase: None))


def _against_retail(firefox_binary: str, monkeypatch, where: str, story: Callable, wrong: Callable, differs: Callable) -> None:
    """``story`` in retail (on Windows, the control) and in ours, hidden and on the screen: ours holds the rule of ``wrong`` and nothing of it ``differs`` from retail's.
    stock-test: tests/test_a_move_under_pointer_lock_has_the_movement_of_a_real_mouse_e2e.py::test_a_move_under_pointer_lock_has_the_movement_of_a_real_mouse"""
    with Sites() as sites:
        sites.route("B", "/frame", FRAME)
        sites.route("A", "/page", PAGE.replace("@FRAME@", sites.url("B", "/frame")))
        url = sites.url("A", "/page")
        retail = None
        if sys.platform == "win32":
            monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
            retail = _retail(url, where, story)
            print("RECORD|%s|retail|%r" % (where, retail), flush=True)
            assert not wrong(retail), "BROKEN CONTROL: retail driven by the system mouse does not follow the rule: %r" % wrong(retail)
        for headless in (True, False) if sys.platform == "win32" else (True,):
            ours = _ours(firefox_binary, url, where, headless, story)
            print("RECORD|%s|headless=%s|%r" % (where, headless, ours), flush=True)
            assert not wrong(ours), "headless=%s, ours under the pointer lock is not a real mouse: %r" % (headless, wrong(ours))
            if retail is not None:
                assert not differs(retail, ours), "headless=%s, events that are not retail's: %s" % (headless, "; ".join(differs(retail, ours)))


@pytest.mark.parametrize("where", ["top", "frame"])
def test_a_move_under_pointer_lock_has_the_movement_of_a_real_mouse(firefox_binary, monkeypatch, where):
    _against_retail(firefox_binary, monkeypatch, where, _walk, _wrong, _differs)


@pytest.mark.parametrize("where", ["top", "frame"])
def test_a_lock_taken_again_by_the_page_has_the_movement_of_a_real_mouse(firefox_binary, monkeypatch, where):
    _against_retail(firefox_binary, monkeypatch, where, _retake, _wrong_retake, _differs)


@pytest.mark.parametrize("where", ["top", "frame"])
def test_a_wheel_under_pointer_lock_is_that_of_a_real_mouse(firefox_binary, monkeypatch, where):
    _against_retail(firefox_binary, monkeypatch, where, _turn, _wrong_wheel, _differs_wheel)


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
