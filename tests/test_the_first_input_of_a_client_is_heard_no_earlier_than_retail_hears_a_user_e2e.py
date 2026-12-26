"""The first input of a client is received by a page no earlier than retail Firefox 159 gives it the input of a user, on the same runner.

The time judged is that of receipt, the clock of the page when its listener runs. The ``timeStamp`` of an input of the system is that of its birth, and an input born
before the document takes input can wait in the queue and be received after: retail gives such a page a ``timeStamp`` far below the rule, so the birth is no floor.

The floor is the preference of the rule in retail (``_retail_input_floor.py``). On Windows the input of the system (``SendInput``) also floods retail while its documents
load, and the control of the floor is that no page of retail received any of it earlier. On Linux there is no system input in this leg. Of retail no move counts: its
pointer is the one of the system, which can rest anywhere before the first load, and Gecko itself makes a move under a resting pointer, which the rule lets through.

The mouse and the keyboard of the system are one per desktop, and this reference reads them: the module runs alone (``wall_clock``). The grid of the loads is in
``test_the_input_of_a_client_is_heard_no_earlier_than_that_of_a_user_e2e.py``.
"""
from __future__ import annotations

import ctypes
import json
import sys
import time

import pytest

from _fission_frames import launch, new_page
from _input_of_a_client import CELLS, DEADLINE_S, KINDS, input_sites, run_loads, too_early
from _retail_input_floor import read_floor_ms
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

_OUR_REFERENCE_LOADS = 3  # of each cell of the grid, beside the reference
_RETAIL_LOADS = 20        # of the reference, the document of the tab and a frame in turn

#: Starts a load of retail without waiting for it, and answers where its content area is on the screen.
_LOAD_JS = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
win.gBrowser.selectedBrowser.loadURI(Services.io.newURI(arguments[0]), {triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()});
const box = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + box.left, y: win.mozInnerScreenY + box.top, dpr: win.devicePixelRatio});
"""


class _SystemInput:
    """The mouse and the keyboard of the system (``SendInput``), in physical pixels of the primary screen. Windows only."""

    MOVE, ABSOLUTE, LEFT_DOWN, LEFT_UP, WHEEL = 0x0001, 0x8000, 0x0002, 0x0004, 0x0800
    KEY_UP, F15 = 0x0002, 0x7E      # F15: a key no program and no system takes

    def __init__(self) -> None:
        from ctypes import wintypes

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        class EITHER(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

        class INPUT(ctypes.Structure):
            _anonymous_ = ("u",)
            _fields_ = [("type", wintypes.DWORD), ("u", EITHER)]

        self._input, self._mouse, self._key = INPUT, MOUSEINPUT, KEYBDINPUT
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SetProcessDPIAware()

    def _send(self, event) -> None:
        assert self._user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) == 1, "SendInput refused the event: error %d" % ctypes.get_last_error()

    def _mouse_event(self, flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
        event = self._input(type=0)
        event.mi = self._mouse(dx, dy, data, flags, 0, 0)
        self._send(event)

    def _key_event(self, flags: int) -> None:
        event = self._input(type=1)
        event.ki = self._key(self.F15, 0, flags, 0, 0)
        self._send(event)

    def burst(self, x: float, y: float) -> None:
        """A move to (x, y), a press and a release of the left button, a notch of the wheel and a key."""
        width, height = self._user32.GetSystemMetrics(0), self._user32.GetSystemMetrics(1)
        self._mouse_event(self.MOVE | self.ABSOLUTE, round(x * 65535 / (width - 1)), round(y * 65535 / (height - 1)))
        self._mouse_event(self.LEFT_DOWN)
        self._mouse_event(self.LEFT_UP)
        self._mouse_event(self.WHEEL, data=120)
        self._key_event(0)
        self._key_event(self.KEY_UP)


def _flood(driver, sites) -> list:
    """What the documents of retail hear while the input of the system floods them as they load: ``[(event, age at birth, age at receipt)]`` of the first of each."""
    inputs = _SystemInput()
    ages = []
    for number in range(_RETAIL_LOADS):
        place, path, site = ("top", "/page", "A") if number % 2 == 0 else ("frame", "/outer", "B")
        run = "retail%d" % number
        origin = driver.chrome.script(_LOAD_JS, (sites.url("A", path) + "?run=" + run,))
        bursts = [0]

        def heard(site=site, run=run) -> dict:
            return {r["query"]["type"][0]: (float(r["query"]["born"][0]), float(r["query"]["received"][0]))
                    for r in sites.seen(site, "/got") if r["query"]["run"] == [run]}

        def pump(origin=origin, bursts=bursts) -> None:
            bursts[0] += 1
            inputs.burst((origin["x"] + 100 + 50 * (bursts[0] % 2)) * origin["dpr"], (origin["y"] + 120) * origin["dpr"])
            time.sleep(0.01)

        assert wait_until(lambda heard=heard: set(heard()) == set(KINDS), DEADLINE_S, pump), \
            "BROKEN CONTROL (retail, system input): load %d (%s) heard only %r" % (number, place, sorted(heard()))
        ages.extend((kind, born, received) for kind, (born, received) in heard().items())
    return ages


def test_the_first_input_of_a_client_is_heard_no_earlier_than_retail_hears_a_user(firefox_binary, record_property):
    with input_sites() as sites:
        with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
            session.set_inner_size((800, 500))     # at the origin of the screen, the points of the system input inside the content
            driver = RetailDriver(session)
            floor = read_floor_ms(driver)
            retail = _flood(driver, sites) if sys.platform == "win32" else []
        ours = []
        with launch(firefox_binary) as browser:
            _context, page = new_page(browser)
            pointer = [None]
            for index, (place, command) in enumerate(CELLS):
                ours += run_loads(page, sites, place, command, _OUR_REFERENCE_LOADS, 10 * index, pointer)
    record_property("preference_ms", floor)
    for name, ages in (("retail", retail), ("ours", ours)):
        for kind in KINDS:
            of_kind = [(born, received) for heard, born, received in ages if heard == kind]
            record_property("%s_%s_born_ms" % (name, kind), json.dumps(sorted(round(born) for born, _received in of_kind)))
            record_property("%s_%s_received_ms" % (name, kind), json.dumps(sorted(round(received) for _born, received in of_kind)))
    sooner = too_early([(kind, received) for kind, _born, received in retail if kind != "mousemove"], floor)
    assert not sooner, "BROKEN CONTROL: retail gave a page an input of the system %r ms after its response, before the %.0f ms of the rule" % (sooner, floor)
    early = too_early([(kind, received) for kind, _born, received in ours], floor)
    assert not early, "a page received the input of the client %r ms after its response; a user of retail is received no earlier than %.0f ms" % (early, floor)
