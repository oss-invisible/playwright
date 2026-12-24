"""TEMPORARY probe, never merged: instrument PageHandler.js inside omni.ja of an unpacked engine."""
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


HEAD = """const helper = new Helper();
const PROBE_DIR = Services.env.get('INVPW_PROBE_DIR');
const PROBE_PAINT_MS = +Services.env.get('INVPW_PROBE_PAINT_MS') || 5000;
let probeChain = Promise.resolve();
let probeLastClose = -1e9;
function probe(o) {
  if (!PROBE_DIR)
    return;
  o.t = Math.round(ChromeUtils.now());
  const line = JSON.stringify(o) + '\\n';
  const file = PathUtils.join(PROBE_DIR, Services.appinfo.processID + '.jsonl');
  probeChain = probeChain.then(() => IOUtils.writeUTF8(file, line, {mode: 'appendOrCreate'})).catch(e => dump('PROBE ' + e + '\\n'));
}
function probeWindow(handler) {
  const o = {};
  try {
    const win = handler._pageTarget._window;
    o.url = handler._pageTarget._linkedBrowser.currentURI.spec;
    o.page = handler._pageTarget.id();
    o.hidden = win.document.hidden;
    o.state = win.windowState;
    o.pending = win.windowUtils.isMozAfterPaintPending;
    o.sinceClose = Math.round(ChromeUtils.now() - probeLastClose);
  } catch (e) {
    o.error = String(e);
  }
  return o;
}
"""

EDITS = [
    ("const helper = new Helper();\n", HEAD),
    # every bounded wait: 60 s for the confirmation of an event, the arm's bound for the two paints
    ("    let timer;\n    const expired = new Promise(resolve => { timer = setTimeout(() => resolve('expired'), 5000); });\n    try {\n      const outcome",
     "    let timer;\n    const probeStart = ChromeUtils.now();\n    let probeOutcome = 'error';\n"
     "    const probeLimit = what.includes('paint') ? PROBE_PAINT_MS : throwOnExpiry ? 60000 : 5000;\n"
     "    const expired = new Promise(resolve => { timer = setTimeout(() => resolve('expired'), probeLimit); });\n    try {\n      const outcome"),
    ("      if (outcome === 'expired' && throwOnExpiry)\n", "      probeOutcome = outcome;\n      if (outcome === 'expired' && throwOnExpiry)\n"),
    ("      clearTimeout(timer);\n      helper.removeListeners(offs);\n",
     "      probe({k: 'wait', what, ms: Math.round(ChromeUtils.now() - probeStart), outcome: probeOutcome, ...probeWindow(this)});\n"
     "      clearTimeout(timer);\n      helper.removeListeners(offs);\n"),
    # first paint
    ("    if (this._paintedFrameLoaders.has(frameLoader))\n      return;\n",
     "    if (this._paintedFrameLoaders.has(frameLoader))\n      return;\n    const probeStart = ChromeUtils.now();\n    probe({k: 'paintAsk', ...probeWindow(this)});\n"),
    ("    if (outcome !== 'done' || answer !== 'painted')\n      return;\n",
     "    probe({k: 'firstPaint', ms: Math.round(ChromeUtils.now() - probeStart), outcome, answer: String(answer), ...probeWindow(this)});\n"
     "    if (outcome !== 'done' || answer !== 'painted')\n      return;\n"),
    ("    if (await this._awaitWindowComposited())\n      this._paintedFrameLoaders.add(frameLoader);\n",
     "    const probeComp = ChromeUtils.now();\n    const composedNow = await this._awaitWindowComposited();\n"
     "    probe({k: 'composited', ms: Math.round(ChromeUtils.now() - probeComp), result: composedNow, ...probeWindow(this)});\n"
     "    if (composedNow)\n      this._paintedFrameLoaders.add(frameLoader);\n"),
    # sends and acks
    ("    return this._keepOwnEventId(win.windowUtils.jugglerSendMouseEvent(...args));\n",
     "    const probeAt = probeWindow(this);\n    const id = this._keepOwnEventId(win.windowUtils.jugglerSendMouseEvent(...args));\n"
     "    probe({k: 'send', id, type: args[0], x: args[2], y: args[3], ...probeAt});\n    return id;\n"),
    ("      if (event.jugglerEventId > this._lastHitEventId)\n",
     "      probe({k: 'ack', id: event.jugglerEventId});\n      if (event.jugglerEventId > this._lastHitEventId)\n"),
    ("    this._chromeHandledEvents.add(+id);\n", "    probe({k: 'chrome', id: +id});\n    this._chromeHandledEvents.add(+id);\n"),
    ("  async dispose() {\n    this._disposed = true;\n", "  async dispose() {\n    probeLastClose = ChromeUtils.now();\n    probe({k: 'close', ...probeWindow(this)});\n    this._disposed = true;\n"),
]


def main(folder):
    done = 0
    for omni in pathlib.Path(folder).rglob("omni.ja"):
        found = entries(omni)
        if not any(n.endswith("juggler/protocol/PageHandler.js") or n.endswith("content/protocol/PageHandler.js") for n, _ in found):
            continue
        with zipfile.ZipFile(str(omni) + ".new", "w", zipfile.ZIP_STORED) as new:
            for name, data in found:
                if name.endswith("protocol/PageHandler.js") and "juggler" in name:
                    text = data.decode("utf-8").replace("\r\n", "\n")
                    for old, repl in EDITS:
                        assert text.count(old) == 1, "%d times in %s: %r" % (text.count(old), name, old)
                        text = text.replace(old, repl)
                    data = text.encode("utf-8")
                    done += 1
                    print("instrumented", omni, name)
                new.writestr(name, data)
        pathlib.Path(str(omni) + ".new").replace(omni)
    assert done == 1, "PageHandler.js instrumented %d times" % done


if __name__ == "__main__":
    main(sys.argv[1])
