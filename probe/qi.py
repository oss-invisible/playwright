"""Puts the QueryInterface of the frame-commit fix into the Juggler of the published engine, on the runner only."""
import pathlib, struct, sys, zipfile, zlib

ff = pathlib.Path(sys.argv[1]).parent
EDITS = [("      helper.addObserver((docShell, topic, %s) => {\n",
          "      helper.addObserver((docShell, topic, %s) => {\n        docShell.QueryInterface(Ci.nsIDocShell);\n")]
EDITS = [(old % arg, new % arg) for old, new in EDITS for arg in ("loadIdentifier", "payload")]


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


done = 0
for jar in [ff / "omni.ja", ff / "browser" / "omni.ja"]:
    entries = read_jar(jar)
    hit = False
    for entry in [e for e in entries if "juggler" in e and e.rsplit("/", 1)[-1] == "FrameTree.js"]:
        text = entries[entry].decode("utf-8").replace("\r\n", "\n")
        for old, new in EDITS:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
            done += 1
            hit = True
        entries[entry] = text.encode("utf-8")
    if hit:
        with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
            for entry, body in entries.items():
                if not (entry.startswith("jsloader/") and "juggler" in entry):
                    out.writestr(entry, body)
print("applied", done)
assert done == 2
