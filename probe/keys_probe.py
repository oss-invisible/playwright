"""Measurement, never merged: what the editing keys do in a textarea, an input and a contenteditable, ours (Linux, Windows) and retail Windows."""
import http.server
import json
import os
import sys
import threading

sys.path.insert(0, "tests")

PAGE = b"""<!doctype html><meta charset=utf-8><title>keys</title>
<textarea id=t cols=60 rows=6></textarea><input id=i size=60><div id=c contenteditable></div><script>
const TEXT = 'alpha beta gamma\\ndelta epsilon zeta\\neta theta iota';
const LINE = 'alpha beta gamma delta';
window.prep = id => { const e = document.getElementById(id); e.focus();
  if (id === 'c') { e.textContent = LINE; getSelection().collapse(e.firstChild, 8); }
  else { e.value = id === 't' ? TEXT : LINE; e.setSelectionRange(id === 't' ? 25 : 8, id === 't' ? 25 : 8); } return true; };
window.read = id => { const e = document.getElementById(id);
  if (id === 'c') { const s = getSelection(); return [s.anchorOffset, s.focusOffset, e.textContent === LINE ? '=' : e.textContent]; }
  return [e.selectionStart, e.selectionEnd, e.selectionDirection, e.value === (id === 't' ? TEXT : LINE) ? '=' : e.value]; };
</script>"""

CHORDS = ["Control+ArrowLeft", "Control+ArrowRight", "Control+Shift+ArrowLeft", "Control+Shift+ArrowRight",
          "Control+ArrowUp", "Control+ArrowDown", "Control+Shift+ArrowUp", "Control+Shift+ArrowDown",
          "Home", "End", "Shift+Home", "Shift+End", "Control+Home", "Control+End", "Control+Shift+Home", "Control+Shift+End",
          "Control+Backspace", "Control+Delete", "Control+a", "Shift+ArrowLeft", "Alt+ArrowLeft+x", "Control+e", "Control+k", "Control+u", "Control+w", "Control+h"]
CHORDS.remove("Alt+ArrowLeft+x")
CODES = {"Control": "\ue009", "Shift": "\ue008", "ArrowLeft": "\ue012", "ArrowUp": "\ue013", "ArrowRight": "\ue014", "ArrowDown": "\ue015",
         "Home": "\ue011", "End": "\ue010", "Backspace": "\ue003", "Delete": "\ue017"}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def measure(label, evaluate, press):
    for target in ("t", "i", "c"):
        for chord in CHORDS:
            evaluate("window.prep('%s')" % target)
            press(chord)
            print("RESULT %s %s %s %s" % (label, target, chord, json.dumps(evaluate("window.read('%s')" % target))), flush=True)


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    if sys.argv[1] == "ours":
        from invisible_playwright import InvisiblePlaywright

        headless = sys.argv[2] == "headless"
        with InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=headless, humanize=False) as browser:
            page = browser.new_page()
            page.goto(url)
            measure("ours-%s-%s" % (sys.platform, sys.argv[2]), lambda e: page.evaluate("() => " + e), page.keyboard.press)
    else:
        from _retail_reference import RetailDriver, RetailSession, retail_executable

        with RetailSession(retail_executable(), 1.0) as session:
            d = RetailDriver(session)
            d.goto(url)

            def press(chord):
                keys = [CODES.get(k, k) for k in chord.split("+")]
                actions = [{"type": "keyDown", "value": k} for k in keys] + [{"type": "keyUp", "value": k} for k in reversed(keys)]
                session.call("content", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "kb", "actions": actions}]})

            measure("retail", d.eval, press)


main()
