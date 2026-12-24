"""TEMPORARY probe, never merged: put what plan.json lists into an engine folder, only over its exact base."""
import json
import os
import shutil
import struct
import sys
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))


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


def read(name):
    with open(os.path.join(HERE, name), "rb") as fh:
        return fh.read().replace(b"\r\n", b"\n")


def swap(folder):
    with open(os.path.join(HERE, "plan.json")) as fh:
        plan = json.load(fh)
    path = os.path.join(folder, "omni.ja")
    wanted = {f["entry"]: f for f in plan["files"] if f["kind"] == "omni"}
    done = set()
    found = entries(path)
    with zipfile.ZipFile(path + ".new", "w", zipfile.ZIP_STORED) as new:
        for entry, data in found:
            item = wanted.get(entry)
            if item:
                if item["base"] is None:
                    raise SystemExit("FAIL %s: %s is new in the change and the engine already has it" % (path, entry))
                if data.replace(b"\r\n", b"\n") != read(item["base"]):
                    raise SystemExit("FAIL %s: %s of the engine is not the base of the change" % (path, entry))
                done.add(entry)
                if item["new"] is None:
                    continue
                data = read(item["new"])
            new.writestr(entry, data)
        for entry, item in wanted.items():
            if item["base"] is None:
                new.writestr(entry, read(item["new"]))
                done.add(entry)
    if done != set(wanted):
        raise SystemExit("FAIL %s: not in the archive: %s" % (path, sorted(set(wanted) - done)))
    os.replace(path + ".new", path)
    for item in plan["files"]:
        if item["kind"] == "disk":
            target = os.path.join(folder, item["entry"])
            if not os.path.isfile(target):
                raise SystemExit("FAIL %s: not a file of the engine" % target)
            with open(target, "rb") as fh, open(os.path.join(HERE, item["base"]), "rb") as want:
                if fh.read().replace(b"\r\n", b"\n") != want.read().replace(b"\r\n", b"\n"):
                    raise SystemExit("FAIL %s: the file of the engine is not the base of the plan" % target)
            shutil.copyfile(os.path.join(HERE, item["new"]), target)
            done.add(item["entry"])
    print("round 6b (%s): replaced %s in %s" % (plan["head"][:12], ", ".join(sorted(done)), folder))
    if plan["not_proved_here"]:
        print("round 6b: NOT PROVED HERE (needs a build): %s" % " ".join(plan["not_proved_here"]))


if __name__ == "__main__":
    swap(sys.argv[1])
