"""Adds a probe of a page command that waits to the Juggler inside the engine's omni.ja, on the runner only."""
import pathlib, struct, sys, zipfile, zlib

ff, strict = pathlib.Path(sys.argv[1]).parent, sys.argv[2] == "strict"
# Parent: a page command pending for 3 s writes what the parent holds of the page and what its content process answers.
PARENT = '''const lockProbe = (session, method, id) => {
  const handler = session._handler, target = handler?._pageTarget, out = Services.env.get('LOCKPROBE_OUT');
  if (!target || !out)
    return () => {};
  const {setTimeout, clearTimeout} = ChromeUtils.importESModule('resource://gre/modules/Timer.sys.mjs');
  const say = object => {
    const line = JSON.stringify({time: new Date().toISOString(), method, id, ...object}) + '\\n';
    const file = Cc['@mozilla.org/file/local;1'].createInstance(Ci.nsIFile);
    file.initWithPath(out);
    const stream = Cc['@mozilla.org/network/file-output-stream;1'].createInstance(Ci.nsIFileOutputStream);
    stream.init(file, 0x02 | 0x08 | 0x10, 0o644, 0);
    stream.write(line, line.length);
    stream.close();
  };
  const start = Date.now();
  let timer = null, over = false;
  const sample = async () => {
    const waited = Date.now() - start;
    try {
      const browser = target._linkedBrowser, win = target._window, gBrowser = target._gBrowser, switcher = gBrowser._switcher;
      const parent = {docShellIsActive: browser.docShellIsActive, renderLayers: browser.renderLayers, hasLayers: browser.hasLayers,
        bcActive: browser.browsingContext?.isActive, winHidden: win.document.hidden, windowState: win.windowState,
        selected: gBrowser.selectedBrowser === browser, tabs: gBrowser.tabs.length,
        switcher: switcher ? {requestedIsThis: switcher.requestedTab === target._tab, loading: !!switcher.loadingTab,
          visibleIsThis: switcher.visibleTab === target._tab} : null,
        pid: browser.browsingContext?.currentWindowGlobal?.osPid,
        hangMonitor: Services.prefs.getBoolPref('dom.ipc.processHangMonitor', true)};
      const content = await Promise.race([handler._contentPage.send('lockProbe').catch(e => ({error: String(e)})),
        new Promise(resolve => setTimeout(() => resolve({error: 'no answer in 2s'}), 2000))]);
      say({waited, parent, content});
    } catch (e) {
      say({waited, error: String(e)});
    }
    if (!over)
      timer = setTimeout(sample, 4000);
  };
  timer = setTimeout(sample, 3000);
  return () => {
    over = true;
    clearTimeout(timer);
    if (Date.now() - start >= 3000)
      say({end: Date.now() - start});
  };
};
'''
EDITS = {
    "Dispatcher.js": [
        ("class ProtocolSession {", PARENT + "\nclass ProtocolSession {"),
        ("      const result = await session.dispatch(method, params);\n",
         "      const probeEnd = lockProbe(session, method, id);\n"
         "      let result;\n"
         "      try {\n"
         "        result = await session.dispatch(method, params);\n"
         "      } finally {\n"
         "        probeEnd();\n"
         "      }\n"),
    ],
    "PageAgent.js": [
        ("      browserChannel.register('page', {\n",
         "      browserChannel.register('page', {\n"
         "        lockProbe: () => {\n"
         "          const w = this._frameTree.mainFrame().domWindow();\n"
         "          return {pid: Services.appinfo.processID, isActive: w.browsingContext.isActive, hidden: w.document.hidden, url: w.location.pathname};\n"
         "        },\n"),
    ],
}
def read_jar(jar):
    """Entries of Mozilla's optimized jar: the central directory comes first, so zipfile refuses it."""
    data = jar.read_bytes()
    end = data.rfind(b"PK\x05\x06")
    count, _, at = struct.unpack_from("<HII", data, end + 10)
    entries = {}
    for _ in range(count):
        method, = struct.unpack_from("<H", data, at + 10)
        size, = struct.unpack_from("<I", data, at + 20)
        n, extra, comment = struct.unpack_from("<HHH", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        name = data[at + 46:at + 46 + n].decode("utf-8")
        ln, le = struct.unpack_from("<HH", data, local + 26)
        raw = data[local + 30 + ln + le:local + 30 + ln + le + size]
        entries[name] = zlib.decompress(raw, -15) if method == 8 else raw
        at += 46 + n + extra + comment
    return entries


done = {}
for jar in [ff / "omni.ja", ff / "browser" / "omni.ja"]:
    entries = read_jar(jar)
    print(jar.parent.name, len(entries), "entries")
    hit = False
    for name, edits in EDITS.items():
        for entry in [e for e in entries if "juggler" in e and e.rsplit("/", 1)[-1] == name]:
            text = entries[entry].decode("utf-8").replace("\r\n", "\n")
            for old, new in edits:
                n = text.count(old)
                print(entry, "anchor", done.get(name, 0), "count", n)
                if n == 1:
                    text = text.replace(old, new)
                    done[name] = done.get(name, 0) + 1
                    hit = True
            entries[entry] = text.encode("utf-8")
    if hit:
        with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
            for entry, body in entries.items():
                if not (entry.startswith("jsloader/") and "juggler" in entry):
                    out.writestr(entry, body)
want = {k: len(v) for k, v in EDITS.items()}
print("applied", done, "of", want)
if strict and done != want:
    sys.exit("anchors do not match the published juggler")
