"""F255 study only: adds trace lines to juggler/content/FrameTree.js inside an omni.ja of an installation.

Usage: python -I instrument.py <installation>
Each line says for which window and document a frame made its contexts. The lines go to Juggler's own trace file
(INVISIBLE_JUGGLER_TRACE_DIR), which a page cannot read.
"""
import os
import struct
import sys
import zipfile
import zlib

SAY = """  _f255(why) {
    Promise.resolve().then(() => {
      let w, d;
      try { w = this.domWindow(); d = w?.document; } catch (e) {}
      const read = f => { try { return f(); } catch (e) { return 'n/a'; } };
      traceFrameTree('f255', why, {frameId: this._frameId, href: read(() => w.location.href),
        initial: read(() => d.isInitialDocument), uncommitted: read(() => d.isUncommittedInitialDocument),
        inner: read(() => w.windowGlobalChild.innerWindowId), fragmentRoot: !this._parentFrame,
        contexts: read(() => [...this._worldNameToContext].map(([n, c]) => n + '=' + c.id()))});
    });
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


def add(text, anchor, after="", before=""):
    assert text.count(anchor) == 1, "anchor %r found %d times" % (anchor, text.count(anchor))
    return text.replace(anchor, before + anchor + after)


def instrumented(text):
    text = add(text, "  _onGlobalCreated() {\n", after="    this._f255('window-created');\n")
    # the line is in three methods: the one of onWindowEvent is the first after its header
    anchor = "    const navigationId = frame._pendingNavigationId;\n"
    at = text.index(anchor, text.index("  onWindowEvent(event) {\n")) + len(anchor)
    text = text[:at] + "    frame._f255('DOMDocElementInserted');\n" + text[at:]
    return add(text, "  _onGlobalObjectCleared() {\n", after="    this._f255('cleared');\n", before=SAY)


def main():
    done = 0
    for jar in ("omni.ja", "browser/omni.ja"):
        path = os.path.join(sys.argv[1], jar)
        with open(path, "rb") as f:
            found = list(entries(f.read()))
        if not any(n.endswith("juggler/content/FrameTree.js") for n, _m, _b in found):
            continue
        with zipfile.ZipFile(path + ".new", "w") as out:
            for name, method, body in found:
                if name.endswith("juggler/content/FrameTree.js"):
                    body = instrumented(body.decode("utf-8")).encode("utf-8")
                    done += 1
                info = zipfile.ZipInfo(name, (2010, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED if method == 0 else zipfile.ZIP_DEFLATED
                out.writestr(info, body)
        os.replace(path + ".new", path)
    assert done == 1, "FrameTree.js found %d times" % done
    print("instrumented")


main()
