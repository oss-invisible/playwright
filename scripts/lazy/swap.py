"""TEMPORARY probe, never merged: put the lazy worlds JS into the omni.ja of an engine folder, only over its exact base."""
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from probe_juggler_messages import entries  # noqa: E402

NAMES = ("Runtime.js", "FrameTree.js", "WorkerMain.js")


def read(kind, name):
    with open(os.path.join(HERE, kind, name), "rb") as fh:
        return fh.read().replace(b"\r\n", b"\n")


def swap(folder):
    path = os.path.join(folder, "omni.ja")
    done = []
    found = entries(path)
    with zipfile.ZipFile(path + ".new", "w", zipfile.ZIP_STORED) as new:
        for entry, data in found:
            for name in NAMES:
                if entry.endswith("juggler/content/" + name):
                    if data.replace(b"\r\n", b"\n") != read("base", name):
                        raise SystemExit("FAIL %s: %s of the engine is not the base of the change" % (path, entry))
                    data = read("new", name)
                    done.append(name)
            new.writestr(entry, data)
    if sorted(done) != sorted(NAMES):
        raise SystemExit("FAIL %s: replaced %s, expected %s" % (path, done, NAMES))
    os.replace(path + ".new", path)
    print("lazy worlds: replaced %s in %s" % (", ".join(done), path))


if __name__ == "__main__":
    swap(sys.argv[1])
