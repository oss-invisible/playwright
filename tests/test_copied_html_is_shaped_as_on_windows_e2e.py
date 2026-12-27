"""Copied and dragged HTML reads as a Windows Firefox shapes it, on every host.

A Windows Firefox 162 writes CF_HTML on the clipboard (nsDataObj::BuildPlatformHTML):
the fragment inside `<html><body>` with the StartFragment/EndFragment comments.
A page reads that envelope in the paste event, in `beforeinput` and in
`clipboard.read()`, with "\n" line breaks; a contenteditable gets the fragment
alone, because its editor reads the CF_HTML itself. `dragstart` reads the
serializer's own text, with "\r\n". A Linux Firefox has no envelope and writes
"\n" in `dragstart` (hooks `fingerprint/js-surface/clipboard-html` and
`line-endings`). The serializers give "\r\n" between the nodes of a document's prolog as well.

The expected values are those retail Firefox 159 gave on Windows to this page, with the style attribute of a
copied element written as Firefox 162 serializes it again (nsHTMLContentSerializer, pref
dom.serializer.normalize_inline_style_when_copying.enabled). On Windows the tests of the editor and of the paste
types run retail of this release and hold them against it.
"""
from __future__ import annotations

import http.server
import sys
import threading

import pytest

from _waits import wait_until

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

PAGE = r"""<!doctype html><meta charset=utf-8><body>
<button id=b style="position:fixed;left:10px;top:10px;width:80px;height:30px">go</button>
<textarea id=t style="position:fixed;left:10px;top:60px;width:200px;height:50px"></textarea>
<div id=src style="position:fixed;left:10px;top:140px;width:300px;font:20px monospace"><pre draggable=false style="margin:0">alpha
beta</pre><div>one</div><div>two</div></div>
<div id=ed contenteditable style="position:fixed;left:400px;top:10px;width:300px;height:100px;border:1px solid"></div>
<script>
window.r = {};
const ed = document.getElementById('ed');
const sel = () => { const s = getSelection(); s.removeAllRanges(); s.selectAllChildren(document.getElementById('src')); };
const data = dt => { const out = {}; for (const t of dt.types) out[t] = dt.getData(t); return out; };
const read = async () => {
  const out = {};
  for (const i of await navigator.clipboard.read())
    for (const t of i.types) out[t] = await (await i.getType(t)).text();
  return out;
};
ed.addEventListener('beforeinput', e => { if (e.dataTransfer) window.r['input_' + window.step] = data(e.dataTransfer); });
addEventListener('copy', e => {
  if (window.step !== 'setData') return;
  e.clipboardData.setData('text/html', '<i>q\nr</i>');
  e.clipboardData.setData('text/plain', 'q\nr');
  e.preventDefault();
});
document.getElementById('b').addEventListener('click', async () => {
  const step = window.step;
  if (step === 'copy' || step === 'setData') { sel(); document.execCommand('copy'); }
  if (step === 'writeText') await navigator.clipboard.writeText('x\ny');
  if (step === 'writeHtml') await navigator.clipboard.write([new ClipboardItem({
    'text/html': new Blob(['<b>a\nb</b>'], {type: 'text/html'}),
    'text/plain': new Blob(['a\nb'], {type: 'text/plain'})})]);
  window.r['read_' + step] = await read();
  window.done = step;
});
addEventListener('paste', e => {
  const step = window.step;
  window.r['paste_' + step] = data(e.clipboardData);
  if (e.target.closest && e.target.closest('#ed')) {
    // The editor inserts after this listener; `input` says it did.
    ed.addEventListener('input', () => { window.r['editor_' + step] = ed.innerHTML; window.pasted = step; }, {once: true});
  } else {
    e.preventDefault();
    window.pasted = step;
  }
});
addEventListener('dragstart', e => { window.r.dragstart = data(e.dataTransfer); });
</script>"""

FRAGMENT = '<pre draggable="false" style="margin: 0px;">alpha\nbeta</pre><div>one</div><div>two</div>'


def _envelope(fragment):
    return "<html><body>\n<!--StartFragment-->" + fragment + "<!--EndFragment-->\n</body>\n</html>"


#: What retail Firefox 159 on Windows gave to this page, with the style as 162 writes it: per step, the `text/html`
#: of the paste, `beforeinput` and `clipboard.read()`, the `text/plain`, and what
#: a contenteditable holds after the paste.
STEPS = {
    "copy": (_envelope(FRAGMENT), "alpha\nbeta\n\none\ntwo", FRAGMENT),
    "writeText": (None, "x\ny", "x<br>y"),
    "writeHtml": (_envelope("<html><head></head><body><b>a\nb</b></body></html>"), "a\nb", "<b>a\nb</b>"),
    "setData": (_envelope("<i>q\nr</i>"), "q\nr", "<i>q\nr</i>"),
}


#: The same line break is the XML serializer's: what `XMLSerializer` gives for documents with a prolog.
XML = r"""() => {
  const s = new XMLSerializer(), p = t => s.serializeToString(new DOMParser().parseFromString(t, 'text/xml'));
  return {
    decl: p('<?xml version="1.0"?>\n<a>\n<b/></a>'),
    decl_misc: p('<?xml version="1.0"?><!--c\nd--><?pi x?><a k="e&#10;f"><![CDATA[g\nh]]></a>'),
    html_document: s.serializeToString(new DOMParser().parseFromString('<!DOCTYPE html><title>t</title><p>i\nj</p>', 'text/html')),
  };
}"""

XML_ON_WINDOWS = {
    "decl": '<?xml version="1.0" encoding="UTF-8"?>\r\n<a>\n<b/></a>',
    "decl_misc": '<?xml version="1.0" encoding="UTF-8"?>\r\n<!--c\nd-->\r\n<?pi x?>\r\n<a k="e&#xA;f"><![CDATA[g\nh]]></a>',
    "html_document": '<!DOCTYPE html>\r\n<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head><body><p>i\nj</p></body></html>',
}


class _Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def page_url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_address[1]
    server.shutdown()
    server.server_close()


def test_copied_html_is_shaped_as_on_windows(firefox_binary, engine_reaches, page_url):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(page_url)
        for step in STEPS:
            page.evaluate("step => { window.step = step; window.done = window.pasted = ''; ed.innerHTML = ''; }", step)
            page.mouse.click(50, 25)
            page.wait_for_function("() => window.done === window.step")
            page.mouse.click(100, 85)
            page.keyboard.press("Control+V")
            page.wait_for_function("() => window.pasted === window.step")
            page.evaluate("() => { window.outside = window.r['paste_' + window.step]; window.pasted = ''; }")
            page.mouse.click(410, 20)
            page.keyboard.press("Control+V")
            page.wait_for_function("() => window.pasted === window.step")
            page.evaluate("() => { window.r['outside_' + window.step] = window.outside; }")
        page.evaluate("() => { ed.innerHTML = ''; sel(); }")
        page.mouse.move(30, 160)
        page.mouse.down()
        page.mouse.move(250, 90, steps=10)
        page.mouse.up()
        page.wait_for_function("() => window.r.dragstart !== undefined")
        got = page.evaluate("() => window.r")
        xml = page.evaluate(XML)

    if not engine_reaches("firefox-78"):
        print("copied html on this engine: %r %r" % (got, xml))
        return
    assert xml == XML_ON_WINDOWS
    for step, (html, plain, editor) in STEPS.items():
        for read in ("outside_", "paste_", "read_"):
            assert got[read + step].get("text/html") == html, (step, read, got)
            assert got[read + step].get("text/plain") == plain, (step, read, got)
        if html is not None:
            assert got["input_" + step].get("text/html") == html, (step, got)
        # The editor takes the fragment alone, out of the CF_HTML.
        assert got["editor_" + step] == editor, (step, got)
    # The serializer's text, with Windows' line breaks and no envelope.
    assert got["dragstart"]["text/html"] == FRAGMENT.replace("\n", "\r\n"), got
    # Control: the plain text is the one of Windows already.
    assert got["dragstart"]["text/plain"] == "alpha\r\nbeta\r\n\r\none\r\ntwo", got


def _paste_after_copy(firefox_binary, page_url, at):
    """What the page read when a selection it copied was pasted at `at`."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(page_url)
        page.evaluate("() => { window.step = 'copy'; window.done = window.pasted = ''; }")
        page.mouse.click(50, 25)
        page.wait_for_function("() => window.done === 'copy'")
        page.mouse.click(*at)
        page.keyboard.press("Control+V")
        page.wait_for_function("() => window.pasted === 'copy'")
        return page.evaluate("() => window.r")


def _retail_paste_after_copy(page_url, at):
    """What the page read in retail Firefox 162 on Windows when a selection it copied was pasted at `at`."""
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        session.set_inner_size((800, 500))
        driver = RetailDriver(session)
        driver.goto(page_url)
        # Marionette may read the page through Xrays (the page's own globals are then behind wrappedJSObject) or in its own window
        driver.eval("((window.wrappedJSObject || window).step = 'copy', (window.wrappedJSObject || window).done = (window.wrappedJSObject || window).pasted = '')")
        driver.click(50, 25)
        assert wait_until(lambda: driver.eval("(window.wrappedJSObject || window).done") == "copy", 30, lambda: driver.wait_for_timeout(100)), "BROKEN CONTROL: retail never copied"
        driver.click(*at)
        driver.chrome.script('Services.wm.getMostRecentWindow("navigator:browser").goDoCommand("cmd_paste"); return "{}";')
        assert wait_until(lambda: driver.eval("(window.wrappedJSObject || window).pasted") == "copy", 30, lambda: driver.wait_for_timeout(100)), "BROKEN CONTROL: retail never pasted"
        return driver.eval("(window.wrappedJSObject || window).r")


#: `DataTransfer.types` of that paste, in order, as retail Firefox 162 on Windows gives them (measured by the test below, whose Windows leg holds the constant against retail).
TYPES_ON_WINDOWS = ["text/html", "text/plain"]


@pytest.mark.wall_clock  # the clipboard is one per system, and retail and ours use it one after the other
def test_a_contenteditable_reads_the_fragment_of_a_copy(firefox_binary, engine_reaches, monkeypatch, page_url):
    if sys.platform == "win32":
        monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
        retail = _retail_paste_after_copy(page_url, (410, 20))
        assert retail["editor_copy"] == FRAGMENT, "BROKEN CONTROL: retail gave %r" % (retail,)
    got = _paste_after_copy(firefox_binary, page_url, (410, 20))
    if not engine_reaches("firefox-78"):
        print("contenteditable on this engine: %r" % (got,))
        return
    assert got["editor_copy"] == FRAGMENT, got


@pytest.mark.wall_clock  # the clipboard is one per system, and retail and ours use it one after the other
def test_the_types_of_a_paste_after_a_copy_are_those_of_windows(firefox_binary, engine_reaches, monkeypatch, page_url):
    types, html = TYPES_ON_WINDOWS, _envelope(FRAGMENT)
    if sys.platform == "win32":
        monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
        retail = _retail_paste_after_copy(page_url, (100, 85))["paste_copy"]
        assert list(retail) == TYPES_ON_WINDOWS and retail["text/html"] == html, "BROKEN CONTROL: retail gave %r" % (retail,)
        types, html = list(retail), retail["text/html"]
    got = _paste_after_copy(firefox_binary, page_url, (100, 85))
    if not engine_reaches("firefox-78"):
        print("paste types on this engine: %r" % (got,))
        return
    assert list(got["paste_copy"]) == types, got
    assert got["paste_copy"]["text/html"] == html, got
