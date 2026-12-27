"""Probe, never merged: what the chrome window holds when the engine says it took a press of the page itself.

The copy of the engine tells, in place of its usual words, the point of the event in the window, the elements of the
window at that point and every popup of the window that is not closed.
"""
import os
import shutil
import struct
import zipfile
import zlib

import pytest

from invisible_playwright import InvisiblePlaywright

SEND_OLD = "    return this._keepOwnEventId(win.windowUtils.jugglerSendMouseEvent(...args));\n"
SEND_NEW = (
    "    const probeId = win.windowUtils.jugglerSendMouseEvent(...args);\n"
    "    (this._probeSent || (this._probeSent = new Map())).set(+probeId,\n"
    "      {type: args[0], fromBrowser: !!args[1], x: args[2], y: args[3]});\n"
    "    return this._keepOwnEventId(probeId);\n"
)
ON_OLD = "on: 'handled by the browser window (a popup)'"
ON_NEW = "on: 'PROBE ' + this._probeChrome(eventId)"
METHOD_OLD = "  _sendMouseEvent(win, ...args) {\n"
METHOD_NEW = """  _probeChrome(id) {
    try {
      const browser = this._pageTarget.linkedBrowser();
      const win = browser.documentGlobal;
      const doc = win.document;
      const rect = browser.getBoundingClientRect();
      const sent = (this._probeSent && this._probeSent.get(+id)) || {};
      const x = rect.x + (sent.x || 0), y = rect.y + (sent.y || 0);
      const name = e => e.localName + (e.id ? '#' + e.id : '');
      const at = [...doc.elementsFromPoint(x, y)].slice(0, 6).map(name);
      const popups = [...doc.querySelectorAll('menupopup, panel, tooltip')].filter(p => p.state !== 'closed').map(p => {
        const r = p.getOuterScreenRect();
        return name(p) + ':' + p.state + '@' + [r.x, r.y, r.width, r.height].join(',');
      });
      const above = [...doc.elementsFromPoint(500, rect.y - 20)].slice(0, 8).map(name);
      const bars = [...doc.querySelectorAll('notification-message, notification, infobar')].map(n => {
        const r = n.getBoundingClientRect();
        const s = (n.shadowRoot ? n.shadowRoot.textContent + ' ' : '') + n.textContent;
        return [name(n), n.getAttribute('value'), r.y, r.height, s.replace(/\\s+/g, ' ').trim().slice(0, 200),
          n.messageL10nId || (n.messageText && n.messageText.getAttribute && n.messageText.getAttribute('data-l10n-id')) || null];
      });
      return JSON.stringify({above, bars, sent, point: [x, y], browser: [rect.x, rect.y, rect.width, rect.height],
        inner: [win.innerWidth, win.innerHeight], at, popups,
        window: [win.screenX, win.screenY, win.outerWidth, win.outerHeight, win.mozInnerScreenX, win.mozInnerScreenY]});
    } catch (e) {
      return 'probe failed: ' + e;
    }
  }

  _sendMouseEvent(win, ...args) {
"""


def entries(data):
    end = data.rfind(b"PK\x05\x06")
    count, _, offset = struct.unpack_from("<HII", data, end + 10)
    for _ in range(count):
        assert data[offset:offset + 4] == b"PK\x01\x02"
        method, = struct.unpack_from("<H", data, offset + 10)
        size, = struct.unpack_from("<I", data, offset + 20)
        lengths = struct.unpack_from("<HHH", data, offset + 28)
        local, = struct.unpack_from("<I", data, offset + 42)
        name = data[offset + 46:offset + 46 + lengths[0]].decode()
        start = local + 30 + sum(struct.unpack_from("<HH", data, local + 26))
        body = data[start:start + size]
        yield name, body if method == 0 else zlib.decompress(body, -15)
        offset += 46 + sum(lengths)


def patched_copy(exe, folder):
    shutil.copytree(os.path.dirname(exe), folder, symlinks=True)
    jar = os.path.join(folder, "omni.ja")
    with open(jar, "rb") as handle:
        kept = [(name, body) for name, body in entries(handle.read())
                if not name.endswith("/") and not ("jsloader" in name and "juggler" in name)]
    found = [i for i, (name, _) in enumerate(kept) if name.endswith("PageHandler.js") and "juggler" in name]
    assert len(found) == 1, found
    name, body = kept[found[0]]
    text = body.decode("utf-8")
    for old, new in ((SEND_OLD, SEND_NEW), (METHOD_OLD, METHOD_NEW), (ON_OLD, ON_NEW)):
        # SEND_OLD is replaced before METHOD_OLD puts a second _sendMouseEvent header in front
        assert text.count(old) == 1, (old, text.count(old))
        text = text.replace(old, new)
    kept[found[0]] = (name, text.encode("utf-8"))
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as target:
        for name, body in kept:
            target.writestr(name, body)
    return os.path.join(folder, os.path.basename(exe))


@pytest.mark.e2e
def test_probe_popup(firefox_binary, tmp_path):
    exe = patched_copy(firefox_binary, str(tmp_path / "engine"))
    with InvisiblePlaywright(seed=42, binary_path=exe) as browser:
        page = browser.new_page()
        page.goto("data:text/html,<div style='height:3000px'></div>"
                  "<button id=b onclick=\"window.__c=true\">deep</button>")
        read = """() => ({y: scrollY, inner: [innerWidth, innerHeight], outer: [outerWidth, outerHeight],
            screen: [screenX, screenY], inScreen: [mozInnerScreenX, mozInnerScreenY],
            avail: [screen.availWidth, screen.availHeight], dpr: devicePixelRatio,
            button: (r => [r.x, r.y, r.width, r.height])(b.getBoundingClientRect())})"""
        print("PROBE before", page.evaluate(read))
        try:
            page.click("#b")
        except Exception as error:
            print("PROBE after", page.evaluate(read))
            print("PROBE error", str(error))
            pytest.fail("the press did not reach the page")
        print("PROBE after", page.evaluate(read), "clicked", page.evaluate("window.__c"))


@pytest.mark.e2e
def test_probe_popup_blocked(firefox_binary):
    """What a page reads after the popup blocker's bar appears: its height, its place and a press at its bottom."""
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary) as browser:
        page = browser.new_page()
        page.goto("data:text/html,<body style='margin:0'>"
                  "<div style='position:fixed;left:0;bottom:0;width:200px;height:30px;background:red'></div>"
                  "<script>window.__r=[];window.__e=[];window.__o='unset';"
                  "addEventListener('resize',()=>__r.push(innerHeight));"
                  "addEventListener('mousedown',e=>__e.push([e.clientY,e.screenY,mozInnerScreenY]));"
                  "setTimeout(()=>{window.__o=String(window.open('about:blank'))},1000)</script>")
        read = "() => ({inner: [innerWidth, innerHeight], inScreen: mozInnerScreenY, resizes: __r, open: __o, down: __e})"
        print("PROBE blocked before", page.evaluate(read))
        page.wait_for_timeout(5000)
        height = page.evaluate("innerHeight")
        for y in (100, height - 15):
            try:
                page.mouse.click(100, y)
            except Exception as error:
                print("PROBE blocked error", y, str(error)[:300])
        page.wait_for_timeout(500)
        print("PROBE blocked after", page.evaluate(read))
        pytest.fail("shown on purpose")
