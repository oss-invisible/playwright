"""Diagnostic only: stops the frame's navigation in the parent before the load of the client, in the omni.ja of an
unpacked engine (never of a repository)."""
import os, pathlib, struct, sys, zipfile, zlib

def entries(path):
    """(name, bytes) of omni.ja: Mozilla puts the central directory at offset 4, which zipfile does not read."""
    with open(path, "rb") as fh:
        blob = fh.read()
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


NAME = "modules/juggler/protocol/PageHandler.js"
OLD = "    if (!sameDocumentNavigation)\n      this._clientNavigates = frameId;\n"
NEW = ("    if (!sameDocumentNavigation && !browsingContext.parent && this._frameNavigations.pendingNavigationId(frameId) !== undefined)\n"
       "      browsingContext.stop(Ci.nsIWebNavigation.STOP_NETWORK);\n" + OLD)
done = False
for omni in pathlib.Path(sys.argv[1]).rglob("omni.ja"):
    found = entries(omni)
    if not any(n == NAME for n, _ in found):
        continue
    new = str(omni) + ".new"
    with zipfile.ZipFile(new, "w", zipfile.ZIP_STORED) as z:
        for name, data in found:
            if name.startswith("jsloader") and "juggler" in name:
                continue
            if name == NAME:
                text = data.decode("utf-8")
                assert text.count(OLD) == 1
                data = text.replace(OLD, NEW).encode("utf-8")
                done = True
            z.writestr(name, data)
    os.replace(new, omni)
    print("patched", omni)
sys.exit(0 if done else "not patched")
