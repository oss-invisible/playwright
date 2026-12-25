"""Puts the two Juggler files of the change under test into the engine of the round, on the runner only.

The entry replaced is first checked to be the one of the engine's source commit (lines compared without comments and
blanks, as packaging may drop them)."""
import hashlib, pathlib, struct, sys, zipfile, zlib

ff = pathlib.Path(sys.argv[1]).parent
here = pathlib.Path(__file__).parent / "juggler"
OLD = {
    "SimpleChannel.js": "4ab71d4fabb63e65407a1df56ecbb919b243b3c945ca32f42b7cf8ce788e8a84",
    "ContentMux.js": "4ebd3bb0b0c553341e9679eb49194be2011edf113163af6a62a575aac95cd235",
}


def norm(text):
    keep = [line.strip() for line in text.replace("\r\n", "\n").split("\n")]
    return hashlib.sha256("\n".join(k for k in keep if k and not k.startswith(("//", "/*", "*"))).encode()).hexdigest()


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


done, present = [], []
for jar in [ff / "omni.ja", ff / "browser" / "omni.ja"]:
    entries = read_jar(jar)
    hit = False
    for entry in [e for e in entries if "juggler" in e and not e.startswith("jsloader/") and e.rsplit("/", 1)[-1] in OLD]:
        leaf = entry.rsplit("/", 1)[-1]
        text = entries[entry].decode("utf-8")
        new = (here / leaf).read_text(encoding="utf-8").replace("\r\n", "\n")
        if norm(text) == norm(new):
            present.append(entry)  # the engine of the round already carries the change: nothing is replaced
            continue
        assert norm(text) == OLD[leaf], f"{entry}: neither the change under test nor the file it was made from"
        entries[entry] = new.encode("utf-8")
        done.append(entry)
        hit = True
    if hit:
        with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
            for entry, body in entries.items():
                if not (entry.startswith("jsloader/") and "juggler" in entry):
                    out.writestr(entry, body)
print("replaced", done, "already present", present)
assert sorted(e.rsplit("/", 1)[-1] for e in done + present) == sorted(OLD), (done, present)
