"""F216 study only: rewrites an omni.ja with another NetworkObserver.js.

Usage: python -I swap_in_omni.py <omni.ja> <new omni.ja> <NetworkObserver.js>
Reads Mozilla's jar layout too (index first). Stops unless the file is in the jar exactly once and is the published one.
"""
import hashlib
import struct
import sys
import zipfile
import zlib

EXPECTED = "075b6dd51e6b903404de3fca324f4c2a1c4260dc2554a81bee7bece870e61867"  # firefox-77, automation/juggler/src/juggler/NetworkObserver.js


def entries(data):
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


def main():
    source, target, script = sys.argv[1:4]
    data = open(source, "rb").read()
    new = open(script, "rb").read()
    done = 0
    with zipfile.ZipFile(target, "w") as out:
        for name, method, body in entries(data):
            if name.endswith("juggler/content/NetworkObserver.js") or name.endswith("juggler/NetworkObserver.js"):
                got = hashlib.sha256(body).hexdigest()
                if got != EXPECTED:
                    sys.exit("%s in the jar is not the published one: %s" % (name, got))
                body = new
                done += 1
            info = zipfile.ZipInfo(name, (2010, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if method == 0 else zipfile.ZIP_DEFLATED
            out.writestr(info, body)
    if done != 1:
        sys.exit("NetworkObserver.js found %d times: the new jar is not valid" % done)
    print("written %s" % target)


if __name__ == "__main__":
    main()
