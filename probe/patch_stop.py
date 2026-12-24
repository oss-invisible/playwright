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


FILES = {"modules/juggler/protocol/PageHandler.js": "PageHandler.js",
         "modules/juggler/TargetRegistry.js": "TargetRegistry.js"}
HERE = pathlib.Path(__file__).parent
done = set()
for omni in pathlib.Path(sys.argv[1]).rglob("omni.ja"):
    found = entries(omni)
    if not any(n in FILES for n, _ in found):
        continue
    new = str(omni) + ".new"
    with zipfile.ZipFile(new, "w", zipfile.ZIP_STORED) as z:
        for name, data in found:
            if name.startswith("jsloader") and "juggler" in name:
                continue
            if name in FILES:
                base = (HERE / "base" / FILES[name]).read_bytes().replace(b"\r\n", b"\n")
                if data.replace(b"\r\n", b"\n") != base:
                    print("engine file differs from the base:", name, len(data), len(base))
                    sys.exit(1)
                data = (HERE / "new" / FILES[name]).read_bytes()
                done.add(name)
            z.writestr(name, data)
    os.replace(new, omni)
    print("patched", omni)
sys.exit(0 if done == set(FILES) else "not patched")
