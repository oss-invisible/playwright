"""Probe: the coherence walk of seed 42 it-IT, repeated, and on a red one who is the active window after the popup closed."""
import ctypes
import glob
import os
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
import _coherence  # noqa: E402

NATURAL = _coherence.LIB_JS
ASK = "out['media.devices'] = (await n.mediaDevices.enumerateDevices())"
assert NATURAL.count(ASK) == 1
# forced: a frame asks for the devices 400 ms late, when the popup is already in front
FORCED = NATURAL.replace(ASK, "if (self.window && window !== window.top) await new Promise(r => setTimeout(r, 400));\n        " + ASK)
ZONE = "Asia/Tokyo"
DESKTOPS = []


class GUI(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD)] + [(n, wintypes.HWND) for n in
                ("hwndActive", "hwndFocus", "hwndCapture", "hwndMenuOwner", "hwndMoveSize", "hwndCaret")] + [("rcCaret", wintypes.RECT)]


def windows(desktop):
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetForegroundWindow.restype = wintypes.HWND
    found = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        cls, title, pid = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(128), wintypes.DWORD()
        u.GetClassNameW(wintypes.HWND(hwnd), cls, 128)
        u.GetWindowTextW(wintypes.HWND(hwnd), title, 128)
        tid = u.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        info = GUI(cbSize=ctypes.sizeof(GUI))
        u.GetGUIThreadInfo(tid, ctypes.byref(info))
        visible = bool(u.IsWindowVisible(wintypes.HWND(hwnd)))
        if cls.value.startswith("Mozilla") and (visible or info.hwndActive == hwnd):
            found.append((hwnd, pid.value, tid, cls.value, title.value, "visible" if visible else "hidden",
                          "ACTIVE" if info.hwndActive == hwnd else "", "FOCUS" if info.hwndFocus == hwnd else "",
                          "threadActive=%s" % info.hwndActive))
        return True

    u.EnumDesktopWindows(wintypes.HANDLE(desktop), proc(each), 0)
    return found + [("foreground", u.GetForegroundWindow())]


def focus_log(prefix):
    for path in sorted(glob.glob(prefix + "*")):
        lines = [l.rstrip() for l in open(path, errors="replace") if any(k in l for k in ("Raised", "Lowered", "Hidden", "ctivat", "Shown"))]
        if "Parent" in "".join(lines[:5]) or lines:
            print("  LOG %s (%d lines)" % (os.path.basename(path), len(lines)))
            for line in lines[-25:]:
                print("    " + line[:260])


def one(arm, driver, sites, top, desktop, log):
    try:
        _coherence.walk(driver, sites, top)
        print("RESULT %s green" % arm, flush=True)
    except AssertionError as e:
        print("RESULT %s RED %s" % (arm, str(e)[:1500]))
        print("WINDOWS %s %s" % (arm, windows(desktop)))
        focus_log(log)
        sys.stdout.flush()


def main():
    kind, name, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
    for i in range(count):
        forced = i % 2 == 1
        _coherence.LIB_JS = FORCED if forced else NATURAL
        arm = "%s %s %s i=%d" % (kind, "forced" if forced else "natural", name, i)
        log = os.path.abspath("focuslog-%s-%s-%d" % (kind, name, i))
        os.environ["MOZ_LOG"] = "timestamp,sync,Focus:5"
        os.environ["MOZ_LOG_FILE"] = log
        start = time.time()
        try:
            with _coherence.served() as (sites, top):
                if kind == "ours":
                    from invisible_core import _headless
                    from invisible_playwright import InvisiblePlaywright
                    from _retail_reference import PlaywrightDriver

                    if not DESKTOPS:
                        real = _headless._WindowsVirtualDesktop.start

                        def start_and_keep(self):
                            real(self)
                            DESKTOPS.append(self)

                        _headless._WindowsVirtualDesktop.start = start_and_keep
                        DESKTOPS.append(None)
                    with InvisiblePlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], humanize=False, headless=True,
                                             locale="it-IT", timezone=ZONE, extra_prefs=_coherence.PREFS) as browser:
                        desktop = DESKTOPS[-1]._handle
                        one(arm, PlaywrightDriver(browser.new_context().new_page(), None), sites, top, desktop, log)
                else:
                    from invisible_core import generate_profile
                    from _retail_reference import RetailDriver, RetailSession, retail_executable

                    scale = generate_profile(seed=42).screen.dpr
                    prefs = dict(_coherence.PREFS, **{"webgl.force-enabled": True})
                    with RetailSession(retail_executable(), scale, prefs, reads_focus=True) as session:
                        one(arm, RetailDriver(session), sites, top, None, log)
        except Exception as e:  # the probe goes on and says what failed
            print("ERROR %s %s: %s" % (arm, type(e).__name__, str(e)[:400]), flush=True)
        print("TIME %s %.0fs" % (arm, time.time() - start), flush=True)


if __name__ == "__main__":
    main()
