"""Study only: what Windows says around each SendInput of the retail control of the drag, ten rounds. No browser of ours, no verdict.

Runs the retail half of tests/test_a_mouse_has_no_pressure_as_a_real_mouse_e2e.py unchanged, with a mouse that records the state of the desktop before and after each
input: cursor (GetCursorInfo), position (GetCursorPos), the window under it (WindowFromPoint: process and class) and the foreground window.
"""
import ctypes
import json
import os
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests"))

import test_a_mouse_has_no_pressure_as_a_real_mouse_e2e as control  # noqa: E402
from _fission_frames import Sites  # noqa: E402

ROUNDS = 10

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hCursor", ctypes.c_void_p), ("x", wintypes.LONG), ("y", wintypes.LONG)]


user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], ctypes.c_void_p
user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
user32.LoadCursorW.argtypes, user32.LoadCursorW.restype = [ctypes.c_void_p, ctypes.c_void_p], ctypes.c_void_p
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

STANDARD = {user32.LoadCursorW(None, number): name for name, number in (("arrow", 32512), ("ibeam", 32513), ("hand", 32649), ("no", 32648), ("wait", 32514))}


def image_of(pid):
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        text, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return os.path.basename(text.value) if kernel32.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)) else None
    finally:
        kernel32.CloseHandle(handle)


def window(handle):
    if not handle:
        return None
    pid, name = wintypes.DWORD(), ctypes.create_unicode_buffer(256)
    user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    user32.GetClassNameW(handle, name, 256)
    return {"pid": pid.value, "exe": image_of(pid.value), "class": name.value}


def state():
    info, point = CURSORINFO(cbSize=ctypes.sizeof(CURSORINFO)), wintypes.POINT()
    got_info, got_point = user32.GetCursorInfo(ctypes.byref(info)), user32.GetCursorPos(ctypes.byref(point))
    return {"cursor": STANDARD.get(info.hCursor, info.hCursor) if got_info else "GetCursorInfo error %d" % ctypes.get_last_error(), "flags": info.flags,
            "pos": [point.x, point.y] if got_point else "GetCursorPos error %d" % ctypes.get_last_error(),
            "under": window(user32.WindowFromPoint(point)) if got_point else None, "foreground": window(user32.GetForegroundWindow())}


LOG = []


SITES = None  # the sites of the round in progress


class RecordingMouse(control._SystemMouse):
    """The retail mouse of the control, as a hand moves it while a button is held: a first move past the drag threshold, then, once the page has said dragstart, ten distinct moves to the
    point asked for, one every 16 ms. The loop of the system calls DragOver on a new mouse message: one move alone gives it none."""

    down, last, fast = False, (0.0, 0.0), False

    def _send(self, flags, dx=0, dy=0):
        before = state()
        error = None
        try:
            super()._send(flags, dx, dy)
        except AssertionError as failure:
            error = str(failure)
            raise
        finally:
            after = state()
            if not self.fast:
                time.sleep(0.2)  # a study: the state once the system has had time to deliver the input
            LOG.append({"flags": flags, "dx": dx, "dy": dy, "sendinput": error or 1, "before": before, "after": after, "later": None if self.fast else state()})

    def button(self, step, count):
        super().button(step, count)
        self.down = step == ("down", "left")

    def move(self, x, y):
        if not self.down:
            super().move(x, y)
            self.last = (x, y)
            return
        self.fast = True
        try:
            if not any(seen["query"]["type"] == ["dragstart"] for seen in SITES.seen("A", "/drag")):
                super().move(self.last[0] + 8, self.last[1] + 8)
                for _ in range(300):
                    if any(seen["query"]["type"] == ["dragstart"] for seen in SITES.seen("A", "/drag")):
                        break
                    time.sleep(0.016)
                else:
                    LOG.append({"note": "the server never heard dragstart"})
            for left in range(10, -1, -1):  # eleven positions, one pixel apart, ending at the point asked for
                super().move(x - left, y)
                time.sleep(0.016)
        finally:
            self.fast = False
        self.last = (x, y)


control._SystemMouse = RecordingMouse
os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
# the page of the control, which also tells the server of dragstart (the test tells only dragover and drop)
TOLD = "(type === 'dragover' || type === 'drop')"
assert TOLD in control.PAGE
PAGE = control.PAGE.replace(TOLD, "(type === 'dragover' || type === 'drop' || type === 'dragstart')")
rounds = []
for number in range(ROUNDS):
    del LOG[:]
    with Sites() as sites:
        SITES = sites
        sites.route("B", "/frame", control.FRAME)
        sites.route("A", "/drag", "")
        sites.route("A", "/page", PAGE.replace("@FRAME@", sites.url("B", "/frame")))
        outcome = "passed"
        try:
            records = control._retail(sites.url("A", "/page"), sites)
            drag = [row[0] for row in records["drag and drop"]]
            print("rule broken by retail:", control._wrong(records), "| drag rows", sorted(set(map(repr, records["drag and drop"]))), flush=True)
        except Exception as failure:  # noqa: BLE001  a failed round is the thing studied
            outcome, drag = "%s: %s" % (type(failure).__name__, failure), None
        heard = [(seen["query"]["type"][0], seen["query"]["x"][0], seen["query"]["y"][0]) for seen in sites.seen("A", "/drag")]
    rounds.append({"round": number, "outcome": outcome, "drag_and_drop_events": drag, "server_heard": heard, "inputs": list(LOG)})
    print(number, outcome[:600], "| server heard", heard, "| inputs", len(LOG), flush=True)

with open("drag-measure.json", "w", encoding="utf-8") as out:
    json.dump(rounds, out, indent=1)
