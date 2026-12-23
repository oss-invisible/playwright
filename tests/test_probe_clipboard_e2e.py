"""Probe, never merged: what a contenteditable holds when the clipboard has the Windows envelope as text/html and no nativehtml (an engine without the two read hooks)."""
import http.server
import threading

import pytest

pytestmark = pytest.mark.e2e

PAGE = r"""<!doctype html><meta charset=utf-8><body>
<button id=b style="position:fixed;left:10px;top:10px;width:80px;height:30px">go</button>
<div id=src style="position:fixed;left:10px;top:140px">s</div>
<div id=ed contenteditable style="position:fixed;left:400px;top:10px;width:300px;height:100px;border:1px solid"></div>
<script>
const ed = document.getElementById('ed');
addEventListener('copy', e => {
  e.clipboardData.setData('text/html', window.html);
  e.clipboardData.setData('text/plain', 'q\nr');
  e.preventDefault();
});
document.getElementById('b').onclick = () => { getSelection().selectAllChildren(document.getElementById('src')); document.execCommand('copy'); window.done = true; };
</script>"""


def _envelope(fragment):
    return "<html><body>\n<!--StartFragment-->" + fragment + "<!--EndFragment-->\n</body>\n</html>"


class _Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode())


def test_probe_editor(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    got = {}
    try:
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            page.goto("http://127.0.0.1:%d/" % server.server_address[1])
            for name, fragment in (("q", "<i>q\nr</i>"), ("pre", '<pre draggable="false" style="margin:0">alpha\nbeta</pre><div>one</div><div>two</div>')):
                page.evaluate("h => { window.html = h; window.done = false; ed.innerHTML = ''; }", _envelope(fragment))
                page.mouse.click(50, 25)
                page.wait_for_function("() => window.done")
                page.mouse.click(410, 20)
                page.keyboard.press("Control+V")
                page.wait_for_function("() => ed.innerHTML !== ''")
                got[name] = page.evaluate("() => ed.innerHTML")
    finally:
        server.shutdown()
        server.server_close()
    pytest.fail("PROBE %r" % (got,))
