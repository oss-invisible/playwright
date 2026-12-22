"""Measurement, never merged: what a page reads from copied HTML and text, ours and retail Firefox 159.

Usage: python probe/clipboard_probe.py ours|retail   (ours: FF; retail: INVPW_RETAIL_FIREFOX)."""
import http.server
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tests"))

PAGE = b"""<!doctype html><meta charset=utf-8><body>
<button id=b style="position:fixed;left:10px;top:10px;width:80px;height:30px">go</button>
<textarea id=t style="position:fixed;left:10px;top:60px;width:200px;height:50px"></textarea>
<div id=src style="position:fixed;left:10px;top:140px;width:300px;font:20px monospace"><pre draggable=false style="margin:0">alpha
beta</pre><div>one</div><div>two</div></div>
<div id=ed contenteditable style="position:fixed;left:400px;top:10px;width:300px;height:100px;border:1px solid"></div>
<div id=dz style="position:fixed;left:400px;top:130px;width:300px;height:100px;border:1px solid">zone</div>
<script>
window.r = {};
const ed = document.getElementById('ed'), dz = document.getElementById('dz');
ed.addEventListener('beforeinput', e => { if (e.dataTransfer) window.r[e.inputType + '_' + window.step] = data(e.dataTransfer); });
dz.addEventListener('dragover', e => e.preventDefault());
dz.addEventListener('drop', e => { e.preventDefault(); window.r.drop_zone = data(e.dataTransfer); });
addEventListener('copy', e => { if (window.step === 'setData') { e.clipboardData.setData('text/html', '<i>q\\nr</i>'); e.clipboardData.setData('text/plain', 'q\\nr'); e.preventDefault(); } });
const sel = () => { const s = getSelection(); s.removeAllRanges(); s.selectAllChildren(document.getElementById('src')); };
const read = async () => { const out = {}; try { for (const i of await navigator.clipboard.read()) for (const t of i.types) out[t] = await (await i.getType(t)).text(); } catch (e) { out.error = String(e); } return out; };
const data = dt => { const out = {}; for (const t of dt.types) out[t] = dt.getData(t); return out; };
document.getElementById('b').addEventListener('click', async () => {
  const step = window.step;
  if (step === 'copy') { sel(); window.r.copied = document.execCommand('copy'); window.r.api_read = await read(); }
  if (step === 'writeText') { await navigator.clipboard.writeText('x\\ny'); window.r.written_text = await read(); }
  if (step === 'writeHtml') { await navigator.clipboard.write([new ClipboardItem({'text/html': new Blob(['<b>a\\nb</b>'], {type:'text/html'}), 'text/plain': new Blob(['a\\nb'], {type:'text/plain'})})]); window.r.written_html = await read(); }
  if (step === 'setData') { sel(); document.execCommand('copy'); window.r.api_setData = await read(); }
  window.done = step;
});
addEventListener('paste', e => { window.r['paste_' + window.step] = data(e.clipboardData); if (e.target.closest && e.target.closest('#ed')) { setTimeout(() => { window.r['editor_' + window.step] = ed.innerHTML; window.pasted = window.step; }, 200); } else { e.preventDefault(); window.pasted = window.step; } });
addEventListener('dragstart', e => { window.r.dragstart = data(e.dataTransfer); });
</script>"""


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def wait(cond, what):
    end = time.time() + 20
    while time.time() < end:
        if cond():
            return
        time.sleep(0.1)
    print("TIMEOUT waiting for " + what, file=sys.stderr)


def run(click, paste, evaluate):
    for step in ("copy", "writeText", "writeHtml", "setData"):
        evaluate("(window.step = %r, window.done = '', 1)" % step)
        click(50, 25)
        wait(lambda: evaluate("window.done") == step, step)
        time.sleep(1.2)
        click(100, 85)
        paste()
        wait(lambda: evaluate("window.pasted") == step, "paste " + step)
        evaluate("(window.pasted = '', ed.innerHTML = '', 1)")
        click(410, 20)
        paste()
        wait(lambda: evaluate("window.pasted") == step, "editor paste " + step)


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    if sys.argv[1] == "ours":
        from invisible_playwright import InvisiblePlaywright
        with InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=True) as browser:
            page = browser.new_page()
            page.goto(url)
            run(page.mouse.click, lambda: page.keyboard.press("Control+V"), lambda e: page.evaluate("() => (%s)" % e))
            page.evaluate("() => { const s = getSelection(); s.removeAllRanges(); s.selectAllChildren(document.getElementById('src')); }")
            page.mouse.move(30, 160)
            page.mouse.down()
            page.mouse.move(250, 90, steps=10)
            page.mouse.up()
            for target in ((500, 180), (500, 60)):
                page.evaluate("() => { ed.innerHTML = ''; window.step = 'drop'; const s = getSelection(); s.removeAllRanges(); s.selectAllChildren(document.getElementById('src')); }")
                page.mouse.move(30, 160)
                page.mouse.down()
                page.mouse.move(*target, steps=20)
                page.mouse.up()
                time.sleep(1.0)
            page.evaluate("() => { window.r.editor_drop = ed.innerHTML; }")
            result = page.evaluate("() => window.r")
    else:
        from _retail_reference import RetailDriver, RetailSession, retail_executable
        with RetailSession(retail_executable(), 1.0) as session:
            d = RetailDriver(session)
            d.goto(url)

            def paste():
                keys = [{"type": "keyDown", "value": "\ue009"}, {"type": "keyDown", "value": "v"}, {"type": "keyUp", "value": "v"}, {"type": "keyUp", "value": "\ue009"}]
                session.call("content", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "k", "actions": keys}]})

            run(d.click, paste, d.eval)
            d.eval("(getSelection().removeAllRanges(), getSelection().selectAllChildren(document.getElementById('src')), 1)")
            actions = [{"type": "pointerMove", "duration": 0, "x": 30, "y": 160}, {"type": "pointerDown", "button": 0},
                       {"type": "pause", "duration": 200}, {"type": "pointerMove", "duration": 500, "x": 250, "y": 90}, {"type": "pointerUp", "button": 0}]
            session.call("content", "WebDriver:PerformActions", {"actions": [{"type": "pointer", "id": "m", "parameters": {"pointerType": "mouse"}, "actions": actions}]})
            time.sleep(1.0)
            for x, y in ((500, 180), (500, 60)):
                d.eval("(ed.innerHTML = '', window.step = 'drop', getSelection().removeAllRanges(), getSelection().selectAllChildren(document.getElementById('src')), 1)")
                acts = [dict(a) for a in actions]
                acts[3].update(x=x, y=y)
                session.call("content", "WebDriver:PerformActions", {"actions": [{"type": "pointer", "id": "m", "parameters": {"pointerType": "mouse"}, "actions": acts}]})
                time.sleep(1.0)
            d.eval("(window.r.editor_drop = ed.innerHTML, 1)")
            result = d.eval("window.r")
    for key, value in sorted(result.items()):
        print("RESULT %s %s %s" % (sys.argv[1], key, json.dumps(value, sort_keys=True)))


main()
