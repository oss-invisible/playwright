"""Study only: adds trace lines for the mouse press to juggler inside an omni.ja of an installation (#799).

Usage: python -I instrument.py <installation>
The lines go to Juggler's own trace file (INVISIBLE_JUGGLER_TRACE_DIR), which a page cannot read.
"""
import os
import struct
import sys
import zipfile
import zlib

STATE = """  _p799(why, id) {
    const read = f => { try { return f(); } catch (e) { return 'n/a:' + e.name; } };
    const windows = [];
    for (const w of Services.wm.getEnumerator('navigator:browser')) {
      const b = read(() => w.gBrowser.selectedBrowser);
      const global = () => b.browsingContext.currentWindowGlobal;
      windows.push({
        outer: read(() => w.docShell.outerWindowID), mine: read(() => w.gBrowser === this._pageTarget._window.gBrowser),
        active: read(() => Services.focus.activeWindow === w), focused: read(() => Services.focus.focusedWindow === w),
        state: read(() => w.windowState), visibility: read(() => w.document.visibilityState),
        paintSuppressed: read(() => w.windowUtils.paintingSuppressed), afterPaintPending: read(() => w.windowUtils.isMozAfterPaintPending),
        browserActive: read(() => b.docShellIsActive), renderLayers: read(() => b.renderLayers), hasLayers: read(() => b.hasLayers),
        bc: read(() => b.browsingContext.id), inner: read(() => global().innerWindowId), osPid: read(() => global().osPid),
        url: read(() => global().documentURI.spec), initial: read(() => global().isInitialDocument),
      });
    }
    tracePageHandler('p799', why, {t: Date.now(), target: read(() => this._pageTarget.id()), id, lastHit: this._lastHitEventId,
      own: read(() => [...this._ownEventIds]), focusedBC: read(() => Services.focus.focusedContentBrowsingContext?.id), windows});
  }

"""


def entries(data):
    """Reads Mozilla's jar layout too (index first)."""
    end = data.rfind(b"PK\x05\x06")
    count, _size, at = struct.unpack_from("<HII", data, end + 10)
    for _ in range(count):
        head = struct.unpack_from("<IHHHHHHIIIHHHHHII", data, at)
        assert head[0] == 0x02014B50, "jar index not read at %d" % at
        method, packed, name_size, extra, comment, local = head[4], head[8], head[10], head[11], head[12], head[16]
        name = data[at + 46:at + 46 + name_size].decode("utf-8")
        at += 46 + name_size + extra + comment
        local_name, local_extra = struct.unpack_from("<HH", data, local + 26)
        start = local + 30 + local_name + local_extra
        raw = data[start:start + packed]
        yield name, method, raw if method == 0 else zlib.decompress(raw, -15)


def once(text, anchor, new):
    assert text.count(anchor) == 1, "anchor %r found %d times" % (anchor, text.count(anchor))
    return text.replace(anchor, new)


def page_handler(text):
    down = "await sendEvents(['mousedown']);"
    text = once(text, down, "this._p799('before-down', 0);\n        " + down + "\n        this._p799('sent-down', lastEventId);")
    throw = "throw new Error('the page did not handle ' + what + ' within 5 s');"
    text = once(text, throw, "{ this._p799('expired ' + what, 0);\n        " + throw + " }")
    keep = "return this._keepOwnEventId(win.windowUtils.jugglerSendMouseEvent(...args));"
    text = once(text, keep, "const id = this._keepOwnEventId(win.windowUtils.jugglerSendMouseEvent(...args));\n"
                "    tracePageHandler('p799', 'sent', {t: Date.now(), target: this._pageTarget.id(), type: args[0], id});\n"
                "    return id;")
    born = "    this._pageTarget = target;\n"
    text = once(text, born, born + LISTEN)
    signature = "_onPageInputEvent(event, {rootId}) {\n"
    text = once(text, signature, signature + "    tracePageHandler('p799', 'ack-parent', {t: Date.now(), target: this._pageTarget.id(), "
                "type: event.type, id: event.jugglerEventId, rootId});\n")
    return once(text, "  async _awaitBounded(promise, what) {\n", STATE + "  async _awaitBounded(promise, what) {\n")


LISTEN = """    for (const type of ['activate', 'deactivate', 'focus', 'blur', 'mousedown']) {
      target._window.addEventListener(type, e => tracePageHandler('p799', 'window-event', {t: Date.now(), target: target.id(),
          type, active: Services.focus.activeWindow === target._window, on: String(e.target?.nodeName || e.target)}), true);
    }
"""


def frame_tree(text):
    emit = "\n        this.emit(FrameTree.Events.InputEvent, "
    text = once(text, emit, "\n        traceFrameTree('p799', 'ack-content', {t: Date.now(), type, id});" + emit)
    target = "const target = event.composedTarget || event.target;\n"
    return once(text, target, target + "      traceFrameTree('p799', 'dom', {t: Date.now(), type: event.type, url: target?.ownerDocument?.documentURI"
                " || target?.documentURI, inner: (target?.ownerGlobal || target?.defaultView)?.windowGlobalChild?.innerWindowId});\n")


def activation_wait(text):
    """motore-C's candidate change: after window.focus(), wait for the window's activate when another of ours is active."""
    wait = ("const activeWindow = Services.focus.activeWindow;\n"
            "      const activated = activeWindow && activeWindow !== this._window\n"
            "          ? Promise.race([helper.awaitEvent(this._window, 'activate'), helper.awaitEvent(this._window, 'unload')])\n"
            "          : null;\n"
            "      this._window.focus();\n"
            "      await activated;\n")
    assert text.count("this._window.focus();\n") == 1, "focus call found %d times" % text.count("this._window.focus();\n")
    return text.replace("this._window.focus();\n", wait)


def late_focus(text):
    """Forces the order of the red: the window is brought forward 200 ms after the press has been handed over, as when
    the system delivers the activation late. The presses of the two pages then go with no deactivation between them."""
    focus = "this._window.focus();\n"
    assert text.count(focus) == 1, "focus call found %d times" % text.count(focus)
    return text.replace(focus, "const late = this._window;\n      setTimeout(() => late.focus(), 200);\n")


def early_move(text):
    """Forces one order of two clicks (#799): the move of the second page is sent after the press of the first page, and the
    release of the first page after that move. The first page is the one whose move comes first."""
    gate = "    const activated = this._pageTarget.activateAndRun(async () => {\n"
    text = once(text, gate,
                "    const s = this._pageTarget._registry.p799 ||= (() => { const r = {}; r.down = new Promise(f => r.downSent = f); "
                "r.move = new Promise(f => r.moveSent = f); return r; })();\n"
                "    if (type === 'mousemove')\n      s.a ||= this._pageTarget;\n"
                "    if (s.a !== this._pageTarget && type === 'mousemove')\n      await s.down;\n"
                "    if ((s.a !== this._pageTarget && type === 'mousedown') || (s.a === this._pageTarget && type === 'mouseup'))\n"
                "      await s.move;\n" + gate)
    sent = "this._p799('sent-down', lastEventId);"
    text = once(text, sent, sent + "\n        if (s.a === this._pageTarget)\n          s.downSent();")
    move = "        await sendEvents(['mousemove']);\n\n        // And catch up again"
    return once(text, move, "        await sendEvents(['mousemove']);\n        if (s.a !== this._pageTarget)\n          s.moveSent();"
                "\n\n        // And catch up again")


def main():
    wanted = {"protocol/PageHandler.js": page_handler, "content/FrameTree.js": frame_tree}
    if "--early" in sys.argv[2:]:
        wanted["protocol/PageHandler.js"] = lambda text: early_move(page_handler(text))
    changes = [f for flag, f in (("--wait", activation_wait), ("--late", late_focus)) if flag in sys.argv[2:]]
    if changes:
        def registry(text):
            for change in changes:      # the wait first: it keeps the one focus call the late one replaces
                text = change(text)
            return text
        wanted["TargetRegistry.js"] = registry
    done = []
    for jar in ("omni.ja", "browser/omni.ja"):
        path = os.path.join(sys.argv[1], jar)
        with open(path, "rb") as f:
            found = list(entries(f.read()))
        if not any(n.endswith(w) and "juggler" in n for n, _m, _b in found for w in wanted):
            continue
        with zipfile.ZipFile(path + ".new", "w") as out:
            for name, method, body in found:
                for suffix, change in wanted.items():
                    if name.endswith(suffix) and "juggler" in name:
                        body = change(body.decode("utf-8")).encode("utf-8")
                        done.append(name)
                info = zipfile.ZipInfo(name, (2010, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED if method == 0 else zipfile.ZIP_DEFLATED
                out.writestr(info, body)
        os.replace(path + ".new", path)
    assert len(done) == len(wanted), "juggler files changed: %s" % done
    print("instrumented", done)


main()
