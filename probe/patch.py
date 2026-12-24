"""TEMPORARY probe, never merged: instrument Juggler inside omni.ja of an unpacked engine (lost first click)."""
import pathlib
import struct
import sys
import zipfile
import zlib


def entries(path):
    """(name, bytes) of omni.ja: Mozilla puts the central directory at offset 4, which zipfile does not read."""
    blob = pathlib.Path(path).read_bytes()
    if blob[4:8] != b"PK\x01\x02":
        with zipfile.ZipFile(path) as z:
            return [(i.filename, z.read(i.filename)) for i in z.infolist()]
    out, pos = [], 4
    while blob[pos:pos + 4] == b"PK\x01\x02":
        method, csize = struct.unpack_from("<H", blob, pos + 10)[0], struct.unpack_from("<I", blob, pos + 20)[0]
        n, extra, comment = struct.unpack_from("<HHH", blob, pos + 28)
        local = struct.unpack_from("<I", blob, pos + 42)[0]
        name = blob[pos + 46:pos + 46 + n].decode("utf-8")
        ln, lx = struct.unpack_from("<HH", blob, local + 26)
        data = blob[local + 30 + ln + lx:local + 30 + ln + lx + csize]
        out.append((name, zlib.decompress(data, -15) if method == 8 else data))
        pos += 46 + n + extra + comment
    return out


PH = [
    ('const helper = new Helper();\n',
     "const helper = new Helper();\nconst PROBE_DIR = Services.env.get('INVPW_PROBE_DIR');\nlet probeChain = Promise.resolve();\nif (PROBE_DIR) {\n  const beatFile = PathUtils.join(PROBE_DIR, Services.appinfo.processID + '.beat');\n  const beat = () => { IOUtils.writeUTF8(beatFile, String(Date.now())).catch(() => {}); setTimeout(beat, 250); };\n  beat();\n}\nfunction probe(o) {\n  if (!PROBE_DIR)\n    return;\n  o.t = Math.round(ChromeUtils.now());\n  o.w = Date.now();\n  const line = JSON.stringify(o) + '\\n';\n  const file = PathUtils.join(PROBE_DIR, Services.appinfo.processID + '.jsonl');\n  probeChain = probeChain.then(() => IOUtils.writeUTF8(file, line, {mode: 'appendOrCreate'})).catch(e => dump('PROBE ' + e + '\\n'));\n}\n// Every ack any content process gets from PresShell, whether or not a root actor still listens (FrameTree.js sends it).\ntry {\n  Services.ppmm.addMessageListener('invpw-probe', message => probe({k: 'content', ...message.data}));\n} catch (e) {\n  probe({k: 'noppmm', e: String(e)});\n}\nfunction probeWindow(handler) {\n  const o = {};\n  try {\n    const target = handler._pageTarget;\n    const browser = target._linkedBrowser;\n    const win = target._window;\n    o.page = target.id();\n    o.win = win.docShell.outerWindowID;\n    o.url = browser.currentURI.spec;\n    o.cpid = browser.browsingContext.currentWindowGlobal?.osPid;\n    o.active = browser.browsingContext.isActive;\n    o.hidden = win.document.hidden;\n    o.state = win.windowState;\n    o.pending = win.windowUtils.isMozAfterPaintPending;\n    o.tx = win.windowUtils.lastTransactionId;\n  } catch (e) {\n    o.error = String(e);\n  }\n  return o;\n}\n"),
    ("    let timer;\n    const expired = new Promise(resolve => { timer = setTimeout(() => resolve('expired'), ms); });\n",
     "    let timer;\n    const probeStart = ChromeUtils.now();\n    let probeOutcome = 'error';\n    const expired = new Promise(resolve => { timer = setTimeout(() => resolve('expired'), ms); });\n"),
    ("      if (outcome === 'expired' && throwOnExpiry)\n",
     "      probeOutcome = outcome;\n      if (outcome === 'expired' && throwOnExpiry)\n"),
    ('      clearTimeout(timer);\n      helper.removeListeners(offs);\n      this._closeWaiters.delete(close);\n',
     "      probe({k: 'wait', what, ms: Math.round(ChromeUtils.now() - probeStart), outcome: probeOutcome, ...probeWindow(this)});\n      clearTimeout(timer);\n      helper.removeListeners(offs);\n      this._closeWaiters.delete(close);\n"),
    ('    if (this._paintedFrameLoaders.has(frameLoader))\n      return;\n    let answer;\n',
     "    if (this._paintedFrameLoaders.has(frameLoader)) {\n      probe({k: 'paintSeen', ...probeWindow(this)});\n      return;\n    }\n    probe({k: 'paintAsk', ...probeWindow(this)});\n    let answer;\n"),
    ("    if (outcome !== 'done' || answer !== 'painted')\n      return;\n",
     "    probe({k: 'firstPaint', outcome, answer: String(answer), ...probeWindow(this)});\n    if (outcome !== 'done' || answer !== 'painted')\n      return;\n"),
    ('    if (await this._awaitWindowComposited())\n      this._paintedFrameLoaders.add(frameLoader);\n',
     "    const composedNow = await this._awaitWindowComposited();\n    probe({k: 'composited', result: composedNow, ...probeWindow(this)});\n    if (composedNow)\n      this._paintedFrameLoaders.add(frameLoader);\n"),
    ('    if (win.document.hidden || win.windowState === win.STATE_MINIMIZED)\n      return false;\n',
     "    if (win.document.hidden || win.windowState === win.STATE_MINIMIZED) {\n      probe({k: 'compositeExit', exit: 'hidden', ...probeWindow(this)});\n      return false;\n    }\n"),
    ('      if (!utils.isMozAfterPaintPending)\n        return resolve();\n',
     "      if (!utils.isMozAfterPaintPending) {\n        probe({k: 'compositeExit', exit: 'nopending', ...probeWindow(this)});\n        return resolve();\n      }\n"),
    ('        if (event.transactionId > last || !utils.isMozAfterPaintPending)\n          resolve();\n',
     "        if (event.transactionId > last || !utils.isMozAfterPaintPending) {\n          probe({k: 'compositeExit', exit: 'mozafterpaint', tid: event.transactionId, last, ...probeWindow(this)});\n          resolve();\n        }\n"),
    ('    return this._keepOwnEventId(win.windowUtils.jugglerSendMouseEvent(...args));\n',
     "    const probeAt = probeWindow(this);\n    const id = this._keepOwnEventId(win.windowUtils.jugglerSendMouseEvent(...args));\n    probe({k: 'send', id, type: args[0], nums: args.filter(a => typeof a === 'number').slice(0, 2), ...probeAt});\n    return id;\n"),
    ('    this._ackedEvents = this._ackedEvents || new Map();\n',
     "    if (event.jugglerEventId) {\n      probe({k: 'ack', id: event.jugglerEventId, type: event.type, pid: event.pid, rootId, mainRoot: rootId === this._contentChannel.mainRootId(),\n             own: this._ownEventIds.has(event.jugglerEventId), page: this._pageTarget.id()});\n    }\n    this._ackedEvents = this._ackedEvents || new Map();\n"),
    ("    const [, id, what] = String(info).split(' ');\n    if (what !== 'chrome' || !(+id > 0))\n",
     "    const [, id, what] = String(info).split(' ');\n    probe({k: 'parent', id: +id, what: what || '', page: this._pageTarget.id()});\n    if (what !== 'chrome' || !(+id > 0))\n"),
    ("      const outcome = await this._awaitBounded(this._whenInputHit(eventId, owner), 'mouse event ' + eventId);\n",
     "      let probeAcked = false;\n      const probeHit = this._whenInputHit(eventId, owner);\n      probeHit.then(() => { probeAcked = true; }, () => {});\n      const probeLate = setTimeout(async () => {\n        if (probeAcked)\n          return;\n        probe({k: 'late5', id: eventId, type, ...probeWindow(this)});\n        try {\n          const state = await this._contentPage.send('probeState');\n          probe({k: 'state', id: eventId, ackedMeanwhile: probeAcked, ...state});\n          const frame = await this._contentPage.send('probeRaf');\n          await new Promise(resolve => setTimeout(resolve, 500));\n          probe({k: 'raf', id: eventId, ackedAfter: probeAcked, ...frame});\n        } catch (e) {\n          probe({k: 'diagError', id: eventId, e: String(e)});\n        }\n      }, 5000);\n      let outcome;\n      try {\n        outcome = await this._awaitBounded(probeHit, 'mouse event ' + eventId);\n      } finally {\n        clearTimeout(probeLate);\n      }\n"),
]

FT = [
    ('const helper = new Helper();\n\n',
     "const helper = new Helper();\ntry {\n  Services.obs.addObserver({observe(subject, topic, info) {\n    try {\n      Services.cpmm.sendAsyncMessage('invpw-probe', {info: String(info), pid: Services.appinfo.processID});\n    } catch (e) {}\n  }}, 'juggler-mouse-event-hit-renderer');\n} catch (e) {}\n\n"),
]

PA = [
    ('        firstPaint: this._firstPaint.bind(this),\n',
     '        firstPaint: this._firstPaint.bind(this),\n        probeState: this._probeState.bind(this),\n        probeRaf: this._probeRaf.bind(this),\n'),
    ('  async _firstPaint() {\n',
     '  async _probeState() {\n    const win = this._frameTree.mainFrame().domWindow();\n    const utils = win.windowUtils;\n    const read = () => ({now: win.performance.now(), timeline: win.document.timeline.currentTime});\n    const a = read();\n    await new Promise(resolve => setTimeout(resolve, 500));\n    return {a, b: read(), visibility: win.document.visibilityState, active: win.docShell.browsingContext.isActive, pending: utils.isMozAfterPaintPending,\n            tx: utils.lastTransactionId, suppressed: utils.paintingSuppressed, url: win.location.href, seen: JSON.stringify(win.wrappedJSObject.__seen || null).slice(-300),\n            pid: Services.appinfo.processID};\n  }\n\n  async _probeRaf() {\n    const win = this._frameTree.mainFrame().domWindow();\n    const start = ChromeUtils.now();\n    const fired = await Promise.race([\n      new Promise(resolve => win.requestAnimationFrame(() => resolve(true))),\n      new Promise(resolve => setTimeout(() => resolve(false), 3000)),\n    ]);\n    return {fired, ms: Math.round(ChromeUtils.now() - start)};\n  }\n\n  async _firstPaint() {\n'),
]

FILES = {"protocol/PageHandler.js": PH, "content/FrameTree.js": FT, "content/PageAgent.js": PA}


def instrument(name, text):
    text = text.replace("\r\n", "\n")
    for suffix, edits in FILES.items():
        if name.endswith(suffix):
            for old, repl in edits:
                assert text.count(old) == 1, "%d times in %s: %r" % (text.count(old), name, old)
                text = text.replace(old, repl)
    return text


def main(folder):
    done = []
    for omni in pathlib.Path(folder).rglob("omni.ja"):
        found = entries(omni)
        if not any("juggler" in n and n.endswith(s) for n, _ in found for s in FILES):
            continue
        with zipfile.ZipFile(str(omni) + ".new", "w", zipfile.ZIP_STORED) as new:
            for name, data in found:
                if "juggler" in name and name.endswith(tuple(FILES)):
                    data = instrument(name, data.decode("utf-8")).encode("utf-8")
                    done.append(name)
                    print("instrumented", omni, name)
                new.writestr(name, data)
        pathlib.Path(str(omni) + ".new").replace(omni)
    assert len(done) == len(FILES), "instrumented %r" % done


if __name__ == "__main__":
    main(sys.argv[1])
