"""Diagnostic only: replaces files of the Juggler of an unpacked engine (never of a repository)."""
import os, pathlib, struct, sys, zipfile, zlib

HERE = pathlib.Path(__file__).parent
FILES = {"modules/juggler/TargetRegistry.js": "TargetRegistry.js", "modules/juggler/FrameNavigations.js": "FrameNavigations.js",
         "modules/juggler/protocol/PageHandler.js": "PageHandler.js"}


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


done = set()
for omni in pathlib.Path(sys.argv[1]).rglob("omni.ja"):
    found = entries(omni)
    hits = [n for n, _ in found if n in FILES]
    if not hits:
        continue
    new = str(omni) + ".new"
    removed = 0
    with zipfile.ZipFile(new, "w", zipfile.ZIP_STORED) as z:
        for name, data in found:
            if name.startswith("jsloader") and "juggler" in name:
                removed += 1
                continue
            if name in FILES:
                data = (HERE / FILES[name]).read_bytes().replace(b"\r\n", b"\n")
                done.add(name)
            z.writestr(name, data)
    os.replace(new, omni)
    print("patched", omni, hits, "cache entries removed", removed)
if done != set(FILES):
    sys.exit("not patched: %s" % sorted(set(FILES) - done))
