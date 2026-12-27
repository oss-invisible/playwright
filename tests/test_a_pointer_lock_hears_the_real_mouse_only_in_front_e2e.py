"""A pointer lock with ``unadjustedMovement`` of a driven browser hears the real mouse only while its window is the one in front.

Such a lock reads the mouse of Windows itself (raw input), and retail Firefox asks for it with ``RIDEV_INPUTSINK``, which delivers the mouse to a window that is not in front too. A driven browser takes
the input of its client wherever its window is, and its page believes it is in front: behind another application the page hears the moves of its client and nothing of the mouse of whoever is working
in front.

THE SOURCE OF THE EXPECTATION is the invariant of the product, not retail: the user of a driven browser is its client, so movements that nobody sent must not reach the page, mixed with those the client
did send. Retail Firefox 162 behind another application of the same integrity loses its lock and hears the mouse of the system all the same. In this run it is the control that on this machine the real
mouse reaches a window that is behind at all.

Red on an engine that lets the mouse of the system reach a locked page behind: ours hears more than its client moved. Windows only: raw input and the foreground window of a desktop are Windows'. It
carries ``wall_clock``: a desktop has one mouse and one window in front.
"""
from __future__ import annotations

import sys
from typing import Any, Callable, Dict

import pytest

from _fission_frames import Sites
from _foreign_window import browser_window, foreign_window, take_the_front
from _system_input import SystemInput
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock,
              pytest.mark.skipif(sys.platform != "win32", reason="raw input and the foreground window of a desktop are Windows'")]

_DEADLINE_S = 30.0
#: How long a movement that must not reach a page is given to reach it.
_SETTLE_MS = 1000
#: Movements of the mouse of the system, in its counts: the raw input reads them as they are.
SHIFTS = [(6, 4)] * 5
#: A point of the screen inside the window of the other application (tests/_foreign_window.py).
OVER_THE_OTHER = (150, 100)
#: Where the clients press, in CSS pixels of the document, and a move of our client from there.
PRESS = (200, 200)
STEP = (20, 10)

PAGE = """<!doctype html><meta charset=utf-8><title>t</title><body style='margin:0'><div id=t style='width:100vw;height:100vh'></div>
<pre id=heard hidden></pre><script>
const t = document.getElementById('t');
t.addEventListener('click', () => { if (!document.pointerLockElement) t.requestPointerLock({unadjustedMovement: true}).catch(e => { t.dataset.refused = e.name; }); });
// The movement the page hears, locked or not, added up, as the text of an element: both drivers read it the same way.
let moved = 0;
addEventListener('mousemove', e => { moved += Math.abs(e.movementX) + Math.abs(e.movementY); document.getElementById('heard').textContent = moved; });
</script>
"""

HEARD = "Number(document.getElementById('heard').textContent || 0)"
LOCKED = "!!document.pointerLockElement"
REFUSED = "document.getElementById('t').dataset.refused || ''"


def _locked(evaluate: Callable[[str], Any], pump: Callable[[], None]) -> None:
    assert wait_until(lambda: evaluate(LOCKED), _DEADLINE_S, pump), "the page never got the pointer lock with unadjustedMovement, refused with %r" % evaluate(REFUSED)
    for _ in range(10):
        pump()                                            # the move Firefox itself makes to put the cursor on the centre has been heard


def _heard_in_front(evaluate: Callable[[str], Any], pump: Callable[[], None], mouse: SystemInput) -> float:
    """What the page hears of the movements of the mouse of the system, waiting for them."""
    before = evaluate(HEARD)
    for dx, dy in SHIFTS:
        mouse.shift(dx, dy)
    wait_until(lambda: evaluate(HEARD) > before, _DEADLINE_S, pump)  # not asserted here: the caller says what it expected
    return evaluate(HEARD) - before


def _retail(url: str, other) -> Dict[str, Any]:
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        session.set_inner_size((800, 500))
        driver = RetailDriver(session)
        driver.goto(url)
        origin = driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
""")
        window = browser_window()
        assert window and take_the_front(window), "BROKEN CONTROL: the window of retail did not get the front of the desktop"
        mouse = SystemInput()

        def pump() -> None:
            driver.wait_for_timeout(50)

        mouse.move((origin["x"] + PRESS[0]) * origin["dpr"], (origin["y"] + PRESS[1]) * origin["dpr"])

        def takes_the_mouse() -> bool:
            mouse.shift(4, 0)
            mouse.shift(-4, 0)
            return driver.eval(HEARD) > 0

        # Retail drops the input of the user in the first moments of a document (PresShell::CanHandleUserInputEvents) and a press sent then is lost for good:
        # the press waits for the page to hear the mouse.
        assert wait_until(takes_the_mouse, _DEADLINE_S, pump), "BROKEN CONTROL: the page of retail never heard the mouse of the system over it"
        mouse.button(("down", "left"))
        mouse.button(("up", "left"))
        _locked(driver.eval, pump)
        front = _heard_in_front(driver.eval, pump, mouse)

        other.front()
        mouse.move(*OVER_THE_OTHER)
        driver.wait_for_timeout(_SETTLE_MS)
        before = driver.eval(HEARD)
        for dx, dy in SHIFTS:
            mouse.shift(dx, dy)
        driver.wait_for_timeout(_SETTLE_MS)
        return {"front": front, "behind": driver.eval(HEARD) - before, "locked_behind": driver.eval(LOCKED)}


def _ours(firefox_binary: str, url: str, other, where: str) -> float:
    """In front: what the page hears of the mouse of the system. Behind: what it hears from the movements of the mouse of the system until a move of the client has arrived, and a while more."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=False) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load")

        def evaluate(expression: str):
            return page.evaluate("() => (%s)" % expression)

        def pump() -> None:
            page.wait_for_timeout(50)

        if where == "in-front":
            page.bring_to_front()
            window = browser_window()
            assert window and take_the_front(window), "the window of the browser did not get the front of the desktop"
        else:
            other.front()
        page.mouse.click(*PRESS)
        _locked(evaluate, pump)
        mouse = SystemInput()
        if where == "in-front":
            return _heard_in_front(evaluate, pump, mouse)

        mouse.move(*OVER_THE_OTHER)
        page.wait_for_timeout(_SETTLE_MS)
        before = evaluate(HEARD)
        for dx, dy in SHIFTS:
            mouse.shift(dx, dy)
        page.mouse.move(PRESS[0] + STEP[0], PRESS[1] + STEP[1])
        assert wait_until(lambda: evaluate(HEARD) - before >= sum(STEP), _DEADLINE_S, pump), "the locked page never heard the move of its client"
        page.wait_for_timeout(_SETTLE_MS)
        return evaluate(HEARD) - before


def test_a_lock_with_unadjusted_movement_hears_the_real_mouse_only_in_front(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    with Sites() as sites, foreign_window() as other_application:
        sites.route("A", "/page", PAGE)
        url = sites.url("A", "/page")
        retail = _retail(url, other_application)
        print("RECORD|retail|%r" % retail, flush=True)
        front = _ours(firefox_binary, url, other_application, "in-front")
        behind = _ours(firefox_binary, url, other_application, "behind-another-window")
        print("RECORD|ours|front %r, behind %r" % (front, behind), flush=True)

        assert retail["front"] > 0, "BROKEN CONTROL: retail in front never heard the mouse of the system under the lock"
        assert retail["behind"] > 0, "BROKEN CONTROL: the mouse of the system never reached retail with another application in front, so ours hearing none of it would show nothing: %r" % retail
        assert front > 0, "ours in front never heard the mouse of the system under the lock"
        assert behind == sum(STEP), "behind another application the page heard %r of movement, its client moved it %r: the rest is the mouse of whoever works in front" % (behind, sum(STEP))
