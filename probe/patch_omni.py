"""Probe: put the activation wait of the source branch into the omni.ja of an extracted candidate."""
import glob
import struct
import sys
import zipfile
import zlib

OLD = """        lastPageActivatedByClient = this;
        this._window.focus();
      }
"""
NEW = """        lastPageActivatedByClient = this;
        const activeWindow = Services.focus.activeWindow;
        const activated = activeWindow && activeWindow !== this._window
            ? Promise.race([helper.awaitEvent(this._window, 'activate'), helper.awaitEvent(this._window, 'unload')])
            : null;
        this._window.focus();
        await activated;
      }
"""

def entries_of(jar):
    """Firefox's omni.ja is an optimized jar (central directory at the front), which zipfile refuses: read it by its offsets."""
    data = open(jar, "rb").read()
    end = data.rfind(b"PK\x05\x06")
    count, _, at = struct.unpack_from("<HII", data, end + 10)
    for _ in range(count):
        assert data[at:at + 4] == b"PK\x01\x02"
        method, = struct.unpack_from("<H", data, at + 10)
        size, = struct.unpack_from("<I", data, at + 20)
        name_len, extra_len, comment_len = struct.unpack_from("<HHH", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        name = data[at + 46:at + 46 + name_len].decode()
        local_name, local_extra = struct.unpack_from("<HH", data, local + 26)
        start = local + 30 + local_name + local_extra
        body = data[start:start + size]
        yield name, zlib.decompress(body, -15) if method == 8 else body
        at += 46 + name_len + extra_len + comment_len


done = 0
for jar in glob.glob(sys.argv[1] + "/**/omni.ja", recursive=True):
    entries = list(entries_of(jar))
    if not any(n.endswith("TargetRegistry.js") for n, _ in entries):
        continue
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
        for name, data in entries:
            if name.endswith("TargetRegistry.js"):
                text = data.decode()
                assert text.count(OLD) == 1, "the source text is not in " + name
                data = text.replace(OLD, NEW).encode()
                done += 1
                print("patched", jar, name)
            out.writestr(name, data)
assert done == 1, done
