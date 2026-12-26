"""The editing keys of a text field, a textarea and an editable element do what they do on Firefox for Windows.

A page reads the caret, the selection and the text after a key. Firefox picks the rows of its shortcut table and the native key bindings by the system it was built for,
so a Linux build moved the caret where no Windows browser does (Ctrl+Up and Ctrl+Down in a textarea), whatever Windows the product declares.

THE SOURCE OF THE EXPECTATION is retail Firefox 159 for Windows. Its readings are in ``data/editing_keys_retail_windows.json``, read from the official
build on a Windows runner (its ``build`` field names the installer and its sha256). On Windows the test reads retail again in the same run and holds the file to it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from _fission_frames import Sites
from _window_origin import launch_case

# wall_clock for the machine it gets, not for a time it reads: the keys act only in the window in front and the paste cases go through the system clipboard,
# one of each per desktop, so no other test's browser may run beside it.
pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

RECORD = Path(__file__).parent / "data" / "editing_keys_retail_windows.json"

PAGE = """<!doctype html><meta charset=utf-8><title>keys</title>
<textarea id=t cols=60 rows=6></textarea><input id=i size=60><div id=c contenteditable></div><script>
const TEXT = 'alpha beta gamma\\ndelta epsilon zeta\\neta theta iota';
const LINE = 'alpha beta gamma delta';
window.prep = (id, select) => { const e = document.getElementById(id); e.focus();
  if (id === 'c') { e.textContent = LINE; getSelection().setBaseAndExtent(e.firstChild, select ? 6 : 8, e.firstChild, select ? 10 : 8); }
  else { e.value = id === 't' ? TEXT : LINE; const at = id === 't' ? 25 : 8; e.setSelectionRange(select ? 6 : at, select ? 10 : at); } return true; };
window.read = id => { const e = document.getElementById(id);
  if (id === 'c') { const s = getSelection(); return [s.anchorOffset, s.focusOffset, e.textContent === LINE ? '=' : e.textContent]; }
  return [e.selectionStart, e.selectionEnd, e.selectionDirection, e.value === (id === 't' ? TEXT : LINE) ? '=' : e.value]; };
</script>"""

# Keys pressed from a caret in the middle of the text.
FROM_A_CARET = [
    "ArrowLeft", "Shift+ArrowLeft", "Control+ArrowLeft", "Control+ArrowRight", "Control+Shift+ArrowLeft", "Control+Shift+ArrowRight",
    "Control+ArrowUp", "Control+ArrowDown", "Control+Shift+ArrowUp", "Control+Shift+ArrowDown",
    "Home", "End", "Shift+Home", "Shift+End", "Control+Home", "Control+End", "Control+Shift+Home", "Control+Shift+End",
    "Control+Backspace", "Control+Delete", "Control+Shift+Backspace", "Control+Shift+Delete", "Alt+Backspace",
    "Insert", "Control+PageUp", "Control+PageDown", "Control+a", "Control+e", "Control+k", "Control+u", "Control+w", "Control+h",
    "Meta+ArrowLeft", "Meta+ArrowRight", "Meta+ArrowUp", "Meta+Backspace", "Meta+a",
    # What AltGr sends on Windows is Control with Alt.
    "Control+Alt+ArrowLeft", "Control+Alt+Backspace", "Control+Alt+a", "Control+Alt+e",
]
# Keys pressed with a word selected; a "|" separates the keys of one case. The paste cases copy their own text first.
FROM_A_SELECTION = ["Shift+Delete|End|Shift+Insert", "Control+Insert|End|Shift+Insert"]
TARGETS = ("t", "i", "c")

_WEBDRIVER_KEYS = {"Control": "\ue009", "Shift": "\ue008", "Alt": "\ue00a", "Meta": "\ue03d", "ArrowLeft": "\ue012", "ArrowUp": "\ue013", "ArrowRight": "\ue014",
                   "ArrowDown": "\ue015", "Home": "\ue011", "End": "\ue010", "Backspace": "\ue003", "Delete": "\ue017", "Insert": "\ue016",
                   "PageUp": "\ue00e", "PageDown": "\ue00f"}


def _cases():
    return [(case, False) for case in FROM_A_CARET] + [(case, True) for case in FROM_A_SELECTION]


def _measure(evaluate, press):
    readings = {}
    for target in TARGETS:
        for case, select in _cases():
            evaluate("window.prep('%s', %s)" % (target, "true" if select else "false"))
            for keys in case.split("|"):
                press(keys)
            readings["%s %s" % (target, case)] = evaluate("window.read('%s')" % target)
    return readings


def _ours(binary, url):
    with launch_case(binary, "1920x1080-dpr1.0") as browser:
        page = browser.new_page()
        page.goto(url)
        return _measure(lambda expression: page.evaluate("() => " + expression), page.keyboard.press)


def _retail(url):
    from _doh_servers import wait_until
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        driver = RetailDriver(session)
        driver.goto(url)

        def press(chord):
            # The reference runs without the focus test mode: keys sent to a window that is not in front do not act as a user's.
            assert wait_until(lambda: driver.eval("document.hasFocus()"), 10.0), "the retail window is not the one in front, so %s would not act" % chord
            keys = [_WEBDRIVER_KEYS.get(key, key) for key in chord.split("+")]
            actions = [{"type": "keyDown", "value": key} for key in keys] + [{"type": "keyUp", "value": key} for key in reversed(keys)]
            session.call("content", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "kb", "actions": actions}]})

        return _measure(driver.eval, press)


def _served(sites):
    sites.route("A", "/keys", PAGE)
    return sites.url("A", "/keys")


def _differences(seen, expected):
    return {name: {"seen": seen.get(name), "retail": expected.get(name)} for name in sorted(set(seen) | set(expected)) if seen.get(name) != expected.get(name)}


def test_the_editing_keys_move_the_caret_as_on_retail_windows(firefox_binary, monkeypatch):
    expected = json.loads(RECORD.read_text(encoding="utf-8"))["readings"]
    with Sites() as sites:
        url = _served(sites)
        if sys.platform == "win32":
            monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
            assert _differences(_retail(url), expected) == {}, "the record is not what this retail build does"
        assert _differences(_ours(firefox_binary, url), expected) == {}
