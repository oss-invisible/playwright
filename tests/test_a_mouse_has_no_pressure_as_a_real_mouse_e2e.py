"""The pressure of the mouse events of a click, a drag and a drag and drop is that of a real mouse.

A mouse has no pressure sensor: on retail Firefox on Windows ``MouseEvent.mozPressure`` is 0 on the ``mousedown``, ``mousemove`` and ``mouseup`` of a mouse, and the
0.5 while a button is down belongs to the Pointer Events only, which the engine computes from the buttons (their ``mozPressure`` is the same as their ``pressure``). Our
mouse passed 0.5 to the engine whenever a button was down, so a page read ``mozPressure`` 0.5 on a ``mousedown``.

THE SOURCE OF THE EXPECTATION is retail Firefox 159 driven by the real mouse of the system (``SendInput``), measured in the same run on Windows: the rule below is held on its
records, and ours are compared with them event type by event type. On Linux there is no retail build and no system mouse in this leg, so ours is held to the rule alone, which the
Windows leg proves on retail.
"""
from __future__ import annotations

import ctypes
import itertools
import json
import sys
import time
from typing import Any, Dict, List, Tuple

import pytest

from _fission_frames import Sites
from _waits import wait_until

pytestmark = pytest.mark.e2e

_DEADLINE_S = 30.0

# The records are the text of an element: both drivers read it the same way (Marionette sees no expando of the page).
RECORDER = """<pre id=log hidden></pre><script>
const types = ['pointerover','pointerenter','pointerdown','pointermove','pointerup','pointercancel','mouseover','mousedown','mousemove','mouseup','click','dblclick',
               'auxclick','contextmenu','dragstart','drag','dragenter','dragover','dragleave','drop','dragend'];
for (const type of types)
  document.addEventListener(type, e => {
    // a retail Firefox in a drag session answers no script, so the page tells the server that the drag began and where it is
    if (window === top && (type === 'dragstart' || type === 'dragover' || type === 'drop')) {
      const where = type + '&x=' + Math.round(e.clientX) + '&y=' + Math.round(e.clientY);
      if (where !== window.told) navigator.sendBeacon('/drag?type=' + (window.told = where));
    }
    if (type === 'dragover' || type === 'dragenter') e.preventDefault();
    if (type === 'drop') e.preventDefault();
    if (type === 'dragstart') e.dataTransfer.setData('text/plain', 'x');
    document.getElementById('log').textContent += JSON.stringify([e.type, e.pressure === undefined ? null : e.pressure,
        e.mozPressure === undefined ? null : e.mozPressure, e.buttons]) + '\\n';
  }, true);
</script>"""

PAGE = ("<!doctype html><title>t</title><body style='margin:0'>"
        "<button id=b style='position:absolute;left:20px;top:20px;width:120px;height:50px'>b</button>"
        "<div id=a style='position:absolute;left:20px;top:100px;width:200px;height:50px;user-select:none'></div>"
        "<div id=d draggable=true style='position:absolute;left:20px;top:200px;width:80px;height:40px;background:#888'>d</div>"
        "<div id=z style='position:absolute;left:20px;top:280px;width:200px;height:80px;background:#ccc'></div>"
        "<iframe id=f src='@FRAME@' style='position:absolute;left:300px;top:20px;width:300px;height:200px;border:0'></iframe>"
        + RECORDER)
FRAME = ("<!doctype html><title>f</title><body style='margin:0'>"
         "<button id=b style='position:absolute;left:20px;top:20px;width:120px;height:50px'>b</button>" + RECORDER)

READ = "document.getElementById('log').textContent"
CLEAR = "(document.getElementById('log').textContent = '')"

#: (name, document the events are read in, steps, the event that ends the gesture). A step is ("move", x, y), ("down", button) or ("up", button); the points are CSS pixels of the top document.
GESTURES: List[Tuple[str, str, List[Tuple[Any, ...]], str]] = [
    ("click", "top", [("move", 80, 45), ("down", "left"), ("up", "left")], "click"),
    ("double click", "top", [("move", 82, 45), ("down", "left"), ("up", "left"), ("down", "left"), ("up", "left")], "dblclick"),
    ("drag with the button held", "top", [("move", 40, 125), ("down", "left"), ("move", 90, 125), ("move", 150, 125), ("move", 200, 125), ("up", "left")], "pointerup"),
    ("drag and drop", "top", [("move", 60, 220), ("down", "left"), ("move", 70, 232), ("move", 90, 270), ("move", 100, 310), ("move", 120, 320), ("up", "left")], "drop"),
    ("click in a frame of another site", "frame", [("move", 380, 65), ("down", "left"), ("up", "left")], "click"),
    ("right click", "top", [("move", 84, 45), ("down", "right"), ("up", "right")], "contextmenu"),
]
#: The mouse and drag events a real mouse gives no pressure. ``mouseover`` is not one: after a drag and drop retail makes one with 0.5, compared like every other event.
NO_PRESSURE = ("mousedown", "mousemove", "mouseup", "dblclick", "dragstart", "drag", "dragenter", "dragover", "dragleave", "drop", "dragend")
#: The event a press or a release of each button makes, in the order the steps wait for them.
HEARD = {("down", "left"): "mousedown", ("down", "right"): "mousedown", ("up", "left"): "mouseup", ("up", "right"): "mouseup"}


class _SystemMouse:
    """The mouse of the system (``SendInput``), in physical pixels of the primary screen. Windows only."""

    MOVE, ABSOLUTE = 0x0001, 0x8000
    BUTTONS = {("down", "left"): 0x0002, ("up", "left"): 0x0004, ("down", "right"): 0x0008, ("up", "right"): 0x0010}

    def __init__(self) -> None:
        from ctypes import wintypes

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("mi", MOUSEINPUT)]

        self._input, self._mouse = INPUT, MOUSEINPUT
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SetProcessDPIAware()
        self._last = (0.0, 0.0)

    def _send(self, flags: int, dx: int = 0, dy: int = 0) -> None:
        event = self._input(0, self._mouse(dx, dy, 0, flags, 0, 0))
        assert self._user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) == 1, "SendInput refused the event: error %d" % ctypes.get_last_error()

    def move(self, x: float, y: float, dragstarted: Any = None, arrived: Any = None) -> None:
        """Move to ``(x, y)``. In a drag, where ``dragstarted`` says whether the page has told the server of ``dragstart``, the mouse moves as a hand does: a first move starts the
        drag, and after ``dragstart`` come eleven positions one pixel apart, then it goes on
        between the last two until the page has heard ``dragover`` there (``arrived``): the drag loop of the system may begin after the beacon of ``dragstart``. The drag loop of Windows calls ``DragOver`` only for a new mouse message, so one move gives none."""
        if dragstarted is None:
            self._place(x, y)
            return
        if not dragstarted():
            self._place(self._last[0] + 8, self._last[1] + 8)
            wait_until(dragstarted, _DEADLINE_S, lambda: time.sleep(0.016))  # a drag that never starts fails the wait for its dragover, which lets the button go
        for left in range(10, -1, -1):
            self._place(x - left, y)
            time.sleep(0.016)  # one move for a frame, as a hand's
        back = itertools.cycle((1, 0))
        wait_until(arrived, _DEADLINE_S, lambda: (self._place(x - next(back), y), time.sleep(0.016)))  # the verdict is read by the caller
        self._place(x, y)

    def _place(self, x: float, y: float) -> None:
        width, height = self._user32.GetSystemMetrics(0), self._user32.GetSystemMetrics(1)
        self._send(self.MOVE | self.ABSOLUTE, round(x * 65535 / (width - 1)), round(y * 65535 / (height - 1)))
        self._last = (x, y)

    def button(self, step: Tuple[str, str], count: int) -> None:
        self._send(self.BUTTONS[step])  # the system counts the clicks itself


def _records(text: str) -> List[List[Any]]:
    return [json.loads(line) for line in text.splitlines()]


def _heard_at(sites: Any, kind: str, x: int, y: int) -> bool:
    """Whether the page has told the server of a drag event ``kind`` at this point (CSS pixels, within the rounding of an absolute position of the system mouse)."""
    return any(seen["query"]["type"] == [kind] and abs(int(seen["query"]["x"][0]) - x) <= 1 and abs(int(seen["query"]["y"][0]) - y) <= 1 for seen in sites.seen("A", "/drag"))


def _perform(evaluate, move, button, pump, dragged=None, told=None, drag_move=None) -> Dict[str, List[List[Any]]]:
    """The events of each gesture: ``{name: [[type, pressure, mozPressure, buttons], ...]}``. Each step waits until the page has heard it; in the drag session of a retail Firefox the
    page answers no script, and a move waits for the ``dragover`` the page tells the server of (``dragged``)."""
    out: Dict[str, List[List[Any]]] = {}
    for name, where, steps, end in GESTURES:
        for document in ("top", "frame"):
            evaluate(document, CLEAR)

        def types(where: str = where) -> List[str]:
            return [row[0] for row in _records(evaluate(where, READ))]

        held = False
        for index, step in enumerate(steps):
            if held:
                # a real mouse in a drag session: on Windows the browser is inside the system's modal loop (DoDragDrop) and answers no script until the release. The release is
                # made only after the drag is over the point it is made at, or the drop is refused; the drop is waited for after the last step
                if step[0] == "move":
                    drag_move(step[1], step[2])
                    if not wait_until(lambda step=step: dragged("dragover", step[1], step[2]), _DEADLINE_S, pump):
                        # the button is let go so that the page answers again, and the report says what reached the server only then
                        button(("up", "left"), 1)
                        wait_until(lambda: "dragend" in types(), _DEADLINE_S, pump)
                        raise AssertionError("BROKEN CONTROL (retail, system mouse): no dragover at (%d, %d) while the drag lasted; after the release the server had heard %r and the page %r"
                                             % (step[1], step[2], told(), types()))
                else:
                    button(step, 1)
                continue
            held = dragged is not None and name == "drag and drop" and step[0] == "down"
            before = len(types())
            if step[0] == "move":
                move(step[1], step[2])
                assert wait_until(lambda before=before: len(types()) > before, _DEADLINE_S, pump), "the page never heard it (%s): %r" % (name, types())
            else:
                # the second press of a double click and its release are the second click, as the system counts them
                button(step, steps[:index + 1].count(step))
                # the release that ends a drag and drop makes ``drop`` and ``dragend``, never ``mouseup``
                heard = end if end == "drop" and step[0] == "up" else HEARD[step]
                count = types()[:before].count(heard)
                assert wait_until(lambda heard=heard, count=count: types().count(heard) > count, _DEADLINE_S, pump), "the page never heard it (%s): %r" % (name, types())
        assert wait_until(lambda end=end: end in types(), _DEADLINE_S, pump), "%sthe gesture never ended (%s): %r" % ("BROKEN CONTROL (retail, system mouse): " if dragged else "", name, types())
        out[name] = _records(evaluate(where, READ))
    return out


def _wrong(records: Dict[str, List[List[Any]]]) -> List[str]:
    """What breaks the rule of a real mouse: the mouse and drag events of ``NO_PRESSURE`` have ``mozPressure`` 0; a pointer event's ``mozPressure`` is its ``pressure``; that pressure is 0.5 on
    ``pointerdown`` and ``pointermove`` while a button is down and 0 with none, and 0 on ``pointerup``, ``click``, ``auxclick`` and ``contextmenu``."""
    wrong = []
    for name, rows in records.items():
        for kind, pressure, moz, buttons in rows:
            if kind in NO_PRESSURE and moz not in (None, 0):
                wrong.append("%s: %s has mozPressure %r" % (name, kind, moz))
            if pressure is not None and moz not in (None, pressure):
                wrong.append("%s: %s has pressure %r and mozPressure %r" % (name, kind, pressure, moz))
            expected = None
            if kind in ("pointerdown", "pointermove"):
                expected = 0.5 if buttons else 0
            elif kind in ("pointerup", "click", "auxclick", "contextmenu"):
                expected = 0
            if expected is not None and pressure != expected:
                wrong.append("%s: %s with buttons %d has pressure %r, expected %r" % (name, kind, buttons, pressure, expected))
    return sorted(set(wrong))


def _values(records: Dict[str, List[List[Any]]]) -> Dict[Tuple[str, str, int], List[Tuple[Any, Any]]]:
    out: Dict[Tuple[str, str, int], set] = {}
    for name, rows in records.items():
        for kind, pressure, moz, buttons in rows:
            out.setdefault((name, kind, buttons), set()).add((pressure, moz))
    return {key: sorted(value, key=repr) for key, value in out.items()}


def _retail(url: str, sites: Any) -> Dict[str, List[List[Any]]]:
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0) as session:
        session.set_inner_size((800, 500))
        driver = RetailDriver(session)
        driver.goto(url)
        assert wait_until(lambda: driver.eval_in_frame("!!document.getElementById('log')"), _DEADLINE_S, lambda: driver.wait_for_timeout(100)), "BROKEN CONTROL: retail never loaded the frame"
        origin = driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
""")
        mouse = _SystemMouse()

        def pump() -> None:
            driver.wait_for_timeout(50)

        def move(x: float, y: float, dragstarted: Any = None, arrived: Any = None) -> None:
            mouse.move((origin["x"] + x) * origin["dpr"], (origin["y"] + y) * origin["dpr"], dragstarted, arrived)

        def dragstarted() -> bool:
            return any(seen["query"]["type"] == ["dragstart"] for seen in sites.seen("A", "/drag"))

        return _perform(
            lambda where, expression: driver.eval(expression) if where == "top" else driver.eval_in_frame(expression),
            move,
            mouse.button,
            pump,
            dragged=lambda kind, x, y: _heard_at(sites, kind, x, y),
            drag_move=lambda x, y: move(x, y, dragstarted, lambda: _heard_at(sites, "dragover", x, y)),
            told=lambda: [(seen["query"]["type"][0], seen["query"]["x"][0], seen["query"]["y"][0]) for seen in sites.seen("A", "/drag")])


def _ours(firefox_binary: str, url: str, humanize: bool) -> Dict[str, List[List[Any]]]:
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=humanize) as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load")

        def frame():
            return [f for f in page.frames if f != page.main_frame][0]

        assert wait_until(lambda: len(page.frames) == 2 and frame().evaluate("() => !!document.getElementById('log')"), _DEADLINE_S, lambda: page.wait_for_timeout(100))

        def evaluate(where: str, expression: str):
            return (page if where == "top" else frame()).evaluate("() => (%s)" % expression)

        def button(step: Tuple[str, str], count: int) -> None:
            (page.mouse.down if step[0] == "down" else page.mouse.up)(button=step[1], click_count=count)

        def pump() -> None:
            page.wait_for_timeout(50)

        return _perform(evaluate, page.mouse.move, button, pump)


@pytest.mark.parametrize("humanize", [False, True], ids=["direct", "humanized"])
def test_the_events_of_a_click_and_of_a_drag_carry_the_pressure_of_a_real_mouse(firefox_binary, monkeypatch, humanize):
    with Sites() as sites:
        sites.route("B", "/frame", FRAME)
        sites.route("A", "/drag", "")
        sites.route("A", "/page", PAGE.replace("@FRAME@", sites.url("B", "/frame")))
        url = sites.url("A", "/page")
        retail = None
        if sys.platform == "win32":
            monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
            retail = _retail(url, sites)
            assert not _wrong(retail), "BROKEN CONTROL: retail driven by the system mouse does not follow the rule: %r" % _wrong(retail)
        ours = _ours(firefox_binary, url, humanize)
    assert not _wrong(ours), "our mouse events do not carry the pressure of a real mouse: %r" % _wrong(ours)
    if retail is not None:
        ref, mine = _values(retail), _values(ours)
        common = sorted(set(ref) & set(mine))
        assert {(name, "mousedown") for name, *_ in GESTURES} <= {(name, kind) for name, kind, _ in common}, "BROKEN CONTROL: a gesture has no mousedown on both sides"
        differ = ["%r: retail %r, ours %r" % (key, ref[key], mine[key]) for key in common if ref[key] != mine[key]]
        assert not differ, "events whose pressure differs from retail's: %s" % "; ".join(differ)
