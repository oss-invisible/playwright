"""Study only: the events a page hears from the retail Firefox when a person types with the system keyboard, an IME, the emoji panel or pastes. No browser of ours, no verdict.

Each case writes real system input (SendInput, scan codes) into a focused textarea of the retail control and records every keyboard, input, composition and clipboard event.
"""
import ctypes
import http.server
import json
import os
import sys
import threading
import time
from ctypes import wintypes

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests"))

from _retail_reference import RetailDriver, RetailSession, retail_executable  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8><body style="margin:0">
<textarea id=t style="position:absolute;left:20px;top:20px;width:600px;height:200px;font-size:20px"></textarea>
<pre id=log style="position:absolute;top:260px;font-size:8px"></pre>
<script>
const log = document.getElementById('log'), t = document.getElementById('t');
let t0 = 0;
for (const type of ['keydown', 'keypress', 'keyup', 'beforeinput', 'input', 'compositionstart', 'compositionupdate', 'compositionend', 'paste', 'change'])
  document.addEventListener(type, e => {
    if (!t0) t0 = e.timeStamp;
    const r = {type, t: Math.round((e.timeStamp - t0) * 10) / 10, trusted: e.isTrusted, active: navigator.userActivation.isActive};
    for (const k of ['key', 'code', 'keyCode', 'which', 'charCode', 'isComposing', 'data', 'inputType', 'location', 'ctrlKey', 'shiftKey', 'altKey', 'metaKey'])
      if (e[k] !== undefined) r[k] = e[k];
    if (type === 'paste') r.clipboard = e.clipboardData.types.slice();
    log.textContent += JSON.stringify(r) + '\\n';
  }, true);
function clearLog() { log.textContent = ''; t.value = ''; t0 = 0; }
</script>
"""

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
imm32 = ctypes.WinDLL("imm32", use_last_error=True)

user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
user32.GetKeyboardLayout.argtypes, user32.GetKeyboardLayout.restype = [wintypes.DWORD], ctypes.c_void_p
user32.LoadKeyboardLayoutW.argtypes, user32.LoadKeyboardLayoutW.restype = [wintypes.LPCWSTR, wintypes.UINT], ctypes.c_void_p
user32.PostMessageW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, ctypes.c_void_p]
user32.SendMessageW.argtypes, user32.SendMessageW.restype = [ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, ctypes.c_void_p], ctypes.c_size_t
user32.OpenClipboard.argtypes = [ctypes.c_void_p]
user32.SetClipboardData.argtypes, user32.SetClipboardData.restype = [wintypes.UINT, ctypes.c_void_p], ctypes.c_void_p
kernel32.GlobalAlloc.argtypes, kernel32.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], ctypes.c_void_p
kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = [ctypes.c_void_p], ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
imm32.ImmGetDefaultIMEWnd.argtypes, imm32.ImmGetDefaultIMEWnd.restype = [ctypes.c_void_p], ctypes.c_void_p


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", UNION)]


def send(event):
    assert user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) == 1, "SendInput refused: error %d" % ctypes.get_last_error()


def mouse_click(x, y):
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    for flags in (0x8001, 0x0002, 0x0004):  # absolute move, left down, left up
        send(INPUT(0, UNION(mi=MOUSEINPUT(round(x * 65535 / (width - 1)), round(y * 65535 / (height - 1)), 0, flags, 0, 0))))
        time.sleep(0.08)


SCAN = dict(zip("qwertyuiop", range(0x10, 0x1A)))
SCAN.update(zip("asdfghjkl", range(0x1E, 0x27)))
SCAN.update(zip("zxcvbnm", range(0x2C, 0x33)))
SCAN.update({" ": 0x39, "Enter": 0x1C, "Control": 0x1D, "Shift": 0x2A, "Meta": 0x5B, ".": 0x34, "Insert": 0x52, "Escape": 0x01})
EXTENDED = {"Meta", "Insert"}


def key(name, up=False):
    flags = 0x0008 | (0x0002 if up else 0) | (0x0001 if name in EXTENDED else 0)
    send(INPUT(1, UNION(ki=KEYBDINPUT(0, SCAN[name], flags, 0, 0))))


def vkey(vk):
    for flags in (0, 0x0002):
        send(INPUT(1, UNION(ki=KEYBDINPUT(vk, 0, flags, 0, 0))))
        time.sleep(0.08)


def press(name):
    key(name)
    time.sleep(0.08)
    key(name, up=True)
    time.sleep(0.12)


def chord(modifier, name):
    key(modifier)
    time.sleep(0.08)
    press(name)
    key(modifier, up=True)
    time.sleep(0.12)


def window():
    handle = user32.GetForegroundWindow()
    if not handle:
        return {"handle": None}
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(handle, name, 256)
    thread = user32.GetWindowThreadProcessId(handle, None)
    ime = imm32.ImmGetDefaultIMEWnd(handle)
    out = {"handle": handle, "class": name.value, "layout": "%08x" % ((user32.GetKeyboardLayout(thread) or 0) & 0xFFFFFFFF)}
    if ime:  # WM_IME_CONTROL: IMC_GETOPENSTATUS 5, IMC_GETCONVERSIONMODE 1
        out["ime_open"] = user32.SendMessageW(ime, 0x0283, 5, None)
        out["ime_mode"] = user32.SendMessageW(ime, 0x0283, 1, None)
    return out


def set_layout(klid):
    layout = user32.LoadKeyboardLayoutW(klid, 1)
    assert layout, "LoadKeyboardLayout %s: error %d" % (klid, ctypes.get_last_error())
    user32.PostMessageW(user32.GetForegroundWindow(), 0x0050, 0, layout)  # WM_INPUTLANGCHANGEREQUEST
    time.sleep(1.5)


def set_clipboard(text):
    data = text.encode("utf-16-le") + b"\0\0"
    assert user32.OpenClipboard(None), "OpenClipboard: error %d" % ctypes.get_last_error()
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(0x0002, len(data))
        ctypes.memmove(kernel32.GlobalLock(handle), data, len(data))
        kernel32.GlobalUnlock(handle)
        assert user32.SetClipboardData(13, handle), "SetClipboardData: error %d" % ctypes.get_last_error()  # CF_UNICODETEXT
    finally:
        user32.CloseClipboard()


def typed(text):
    for char in text:
        press(char)


def case_latin():
    typed("ab")
    chord("Shift", "c")


def case_russian():
    typed("ghbdtn ")


def case_greek():
    typed("geia ")


def case_japanese():
    vkey(0x16)  # VK_IME_ON
    time.sleep(0.5)
    typed("nihon")
    press(" ")
    press("Enter")


def case_japanese_escape():
    vkey(0x16)
    time.sleep(0.5)
    typed("ni")
    press("Escape")
    press("Escape")


def case_chinese():
    typed("nihao")
    press(" ")


def case_korean():
    vkey(0x15)  # VK_HANGUL
    time.sleep(0.5)
    typed("gksrmf")
    press(" ")


def case_korean_right_alt():
    for flags in (0x0009, 0x000B):  # scan code of the right Alt, extended: the Hangul key of a Korean keyboard
        send(INPUT(1, UNION(ki=KEYBDINPUT(0, 0x38, flags, 0, 0))))
        time.sleep(0.08)
    time.sleep(0.5)
    typed("gksrmf")
    press(" ")


def case_korean_ime_message():
    ime = imm32.ImmGetDefaultIMEWnd(user32.GetForegroundWindow())
    user32.SendMessageW(ime, 0x0283, 6, 1)  # IMC_SETOPENSTATUS
    user32.SendMessageW(ime, 0x0283, 2, 1)  # IMC_SETCONVERSIONMODE: native
    time.sleep(0.5)
    typed("gksrmf")
    press(" ")


def case_paste_ctrl_v():
    set_clipboard("h\u00e9llo \u4e2d\u6587 \U0001F600\r\nsecond")
    chord("Control", "v")


def case_paste_shift_insert():
    set_clipboard("abc")
    chord("Shift", "Insert")


def case_emoji_panel():
    chord("Meta", ".")
    time.sleep(3)
    during = window()
    press("Enter")
    time.sleep(1)
    press("Escape")
    return during


CASES = [
    ("us", "00000409", case_latin),
    ("russian", "00000419", case_russian),
    ("greek", "00000408", case_greek),
    ("japanese", "00000411", case_japanese),
    ("japanese escape", "00000411", case_japanese_escape),
    ("chinese pinyin", "00000804", case_chinese),
    ("korean", "00000412", case_korean),
    ("korean right alt", "00000412", case_korean_right_alt),
    ("korean ime message", "00000412", case_korean_ime_message),
    ("paste ctrl+v", "00000409", case_paste_ctrl_v),
    ("paste shift+insert", "00000409", case_paste_shift_insert),
    ("emoji panel", "00000409", case_emoji_panel),
]


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode("utf-8"))

    def log_message(self, *args):
        pass


OURS = [
    ("insert emoji", lambda page: page.keyboard.insert_text("\U0001F60A")),
    ("insert chinese", lambda page: page.keyboard.insert_text("\u4f60\u597d")),
    ("type chinese", lambda page: page.keyboard.type("\u4f60\u597d")),
    ("type russian", lambda page: page.keyboard.type("\u043f\u0440\u0438\u0432\u0435\u0442 ")),
    ("type korean", lambda page: page.keyboard.type("\ud55c\uae00 ")),
]


def ours():
    """The same page in the published browser of ours: what the client's text calls make a page hear."""
    from invisible_playwright import InvisiblePlaywright

    url = serve()
    report = {}
    with InvisiblePlaywright(headless=True) as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load")
        for name, run in OURS:
            page.click("#t")
            page.evaluate("() => window.clearLog()")
            run(page)
            page.wait_for_timeout(1000)
            lines = page.evaluate("() => document.getElementById('log').textContent")
            report[name] = {"events": [json.loads(line) for line in lines.splitlines()], "value": page.evaluate("() => document.getElementById('t').value")}
    with open("ime-ours.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_address[1]


def main():
    url = serve()
    user32.SetProcessDPIAware()
    report = {}
    # one retail process per case: a layout or an open IME of one case cannot reach the next one
    for name, klid, run in CASES:
        out = report[name] = {}
        try:
            with RetailSession(retail_executable(), 1.0) as session:
                session.set_inner_size((800, 500))
                driver = RetailDriver(session)
                driver.goto(url)
                origin = driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
""")
                mouse_click((origin["x"] + 200) * origin["dpr"], (origin["y"] + 80) * origin["dpr"])
                time.sleep(1)
                set_layout(klid)
                session.call("content", "WebDriver:ExecuteScript", {"script": "window.clearLog();", "args": []})
                out["before"] = window()
                during = run()
                if during:
                    out["during"] = during
                time.sleep(2)
                out["after"] = window()
                lines = driver.eval("document.getElementById('log').textContent")
                out["events"] = [json.loads(line) for line in lines.splitlines()]
                out["value"] = driver.eval("document.getElementById('t').value")
        except Exception as error:  # a study: the case says why it could not be made, the others are made
            out["error"] = "%s: %s" % (type(error).__name__, error)
        print("=== %s: %s" % (name, out.get("error", "")))
        print("before %s after %s value %r" % (out.get("before"), out.get("after"), out.get("value")))
        for row in out.get("events", []):
            print("  " + json.dumps(row))
        sys.stdout.flush()
        with open("ime-measure.json", "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1)


if __name__ == "__main__":
    ours() if sys.argv[1:] == ["ours"] else main()
