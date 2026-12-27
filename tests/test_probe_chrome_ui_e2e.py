"""Probe, never merged: the height of what stands above the page in the browser window, per scale and kind of window.

A copy of the engine answers one command of the client with the measure of its own window in place of the usual reply. Each case prints one line per window
and fails on purpose, so that the lines are in the log.
"""
import json
import os
import shutil
import struct
import zipfile
import zlib

import pytest

from invisible_playwright import InvisiblePlaywright

HANDLER_OLD = "  async ['Page.goForward']({}) {\n"
HANDLER_NEW = """  _probeUi() {
    try {
      const browser = this._pageTarget.linkedBrowser();
      const win = browser.documentGlobal;
      const doc = win.document;
      const rect = browser.getBoundingClientRect();
      const toolbox = doc.getElementById('navigator-toolbox');
      const notifications = doc.getElementById('notifications-toolbar');
      const pref = name => Services.prefs.getIntPref('zoom.stealth.screen.' + name, -1);
      return JSON.stringify({
        cdpr: win.devicePixelRatio,
        rect: [rect.x, rect.y, rect.width, rect.height],
        toolbox: toolbox ? toolbox.getBoundingClientRect().height : null,
        notif: notifications ? notifications.getBoundingClientRect().height : null,
        density: doc.documentElement.getAttribute('uidensity'),
        hidden: doc.documentElement.getAttribute('chromehidden'),
        state: win.windowState,
        fs: {fullScreen: win.fullScreen, element: doc.fullscreenElement ? doc.fullscreenElement.localName : null,
             active: Services.focus.activeWindow === win, browserActive: browser.docShellIsActive,
             domFs: doc.documentElement.getAttribute('inDOMFullscreen'), inFs: doc.documentElement.getAttribute('inFullscreen'),
             sizemode: doc.documentElement.getAttribute('sizemode')},
        win: [win.innerWidth, win.innerHeight, win.outerWidth, win.outerHeight],
        ui: {max: pref('maximized_ui'), normal: pref('normal_ui'), compact: pref('compact_ui'), popup: pref('popup_ui'),
             popupClientTop: pref('popup_client_top'), border: pref('frame_border')},
      });
    } catch (e) {
      return JSON.stringify({error: String(e)});
    }
  }

  async ['Page.goForward']({}) {
    if (this._pageTarget)
      throw new Error('PROBE ' + this._probeUi() + ' PROBEEND');
"""

PAGE_READ = """() => ({dpr: devicePixelRatio, inner: [innerWidth, innerHeight], outer: [outerWidth, outerHeight],
    screen: [screenX, screenY], moz: [mozInnerScreenX, mozInnerScreenY]})"""

OPENER = ("data:text/html,<body style='margin:0'><button id=b "
          "onclick=\"window.open('about:blank','_blank','width=420,height=320')\">open</button>")

PANELS = [(1.0, 2560, 1440), (1.25, 2560, 1440), (1.5, 2560, 1440), (1.25, 1366, 768), (1.5, 1920, 1080)]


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


@pytest.fixture(scope="module")
def probed_engine(firefox_binary, tmp_path_factory):
    folder = str(tmp_path_factory.mktemp("probe") / "engine")
    shutil.copytree(os.path.dirname(firefox_binary), folder, symlinks=True)
    jar = os.path.join(folder, "omni.ja")
    with open(jar, "rb") as handle:
        kept = [(name, body) for name, body in entries(handle.read())
                if not name.endswith("/") and not ("jsloader" in name and "juggler" in name)]
    found = [i for i, (name, _) in enumerate(kept) if name.endswith("PageHandler.js") and "juggler" in name]
    assert len(found) == 1, found
    name, body = kept[found[0]]
    text = body.decode("utf-8")
    assert text.count(HANDLER_OLD) == 1, text.count(HANDLER_OLD)
    kept[found[0]] = (name, text.replace(HANDLER_OLD, HANDLER_NEW).encode("utf-8"))
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as target:
        for name, body in kept:
            target.writestr(name, body)
    return os.path.join(folder, os.path.basename(firefox_binary))


def _measure(page, kind, restored):
    """One line: the height of the real chrome above the page against the declared one, both in device pixels."""
    try:
        page.go_forward()
    except Exception as error:
        text = str(error)
    else:
        return "%s: the engine did not answer the probe" % kind
    if "PROBE " not in text:
        return "%s: no probe in %r" % (kind, text[:200])
    chrome = json.loads(text.split("PROBE ", 1)[1].split(" PROBEEND", 1)[0])
    if "error" in chrome:
        return "%s: %s" % (kind, chrome["error"])
    seen = page.evaluate(PAGE_READ)
    ui = chrome["ui"]
    if kind.startswith("popup"):
        declared, client_top = ui["popup"] - ui["popupClientTop"], ui["popupClientTop"]
    elif restored:
        declared, client_top = ui["compact"] if chrome["density"] == "compact" else ui["normal"], 0
    else:
        declared, client_top = ui["max"], ui["border"]
    real = chrome["rect"][1] * chrome["cdpr"]
    # The same height as the page reads it: the content below the top of the window, less where the client area starts in the window.
    read = (seen["moz"][1] - seen["screen"][1]) * seen["dpr"] - client_top
    return "%s: realDev=%.3f declaredDev=%d delta=%.3f pageDev=%.3f notif=%s density=%s chrome=%s page=%s" % (
        kind, real, declared, real - declared, read, chrome["notif"], chrome["density"], json.dumps(chrome), json.dumps(seen))


@pytest.mark.e2e
@pytest.mark.parametrize("headless", [True, False], ids=["headless", "headed"])
@pytest.mark.parametrize("scale,width,height", PANELS, ids=["%sx%s@%s" % (w, h, s) for s, w, h in PANELS])
def test_probe_chrome_ui(probed_engine, scale, width, height, headless):
    pin = {"screen.width": width, "screen.height": height, "screen.dpr": scale}
    lines = []
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=probed_engine, headless=headless, humanize=False) as browser:
        page = browser.new_page()
        page.goto(OPENER)
        page.wait_for_timeout(1500)
        lines.append(_measure(page, "maximized", False))
        try:
            with page.expect_popup() as info:
                page.click("#b")
            popup = info.value
            popup.wait_for_timeout(1500)
            lines.append(_measure(popup, "popup", False))
            popup.close()
        except Exception as error:
            lines.append("popup: %s" % str(error)[:200])
        for kind, size in (("restored-small", (800, 420)), ("restored-large", (900, 680))):
            try:
                page.set_viewport_size({"width": size[0], "height": size[1]})
                page.wait_for_timeout(1500)
                lines.append(_measure(page, kind, True))
            except Exception as error:
                lines.append("%s: %s" % (kind, str(error)[:200]))
    pytest.fail("\n".join("PROBEUI %s@%s headless=%s %s" % ("%sx%s" % (width, height), scale, headless, line) for line in lines))
