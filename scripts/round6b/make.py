"""TEMPORARY probe, never merged: collect what <head> changes in juggler/ over <base> (the sources of the built engine).

    python scripts/round6b/make.py <source worktree> <base> <head> [engine-relative=local ...]

Writes files/ and plan.json next to itself. The extra pairs are files of the engine folder replaced on disk (the font list)."""
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def git(src, *args):
    return subprocess.run(["git", "-C", src] + list(args), check=True, capture_output=True).stdout


def packaged(src, ref):
    """source path under juggler/ -> entry of omni.ja, read from juggler/moz.build of <ref>."""
    text = git(src, "show", ref + ":juggler/moz.build").decode("utf-8")
    out = {}
    for sub, body in re.findall(r"FINAL_TARGET_FILES\.modules\.juggler(\.\w+)?\s*\+=\s*\[(.*?)\]", text, re.S):
        for name in re.findall(r'"([^"]+)"', body):
            out["juggler/" + name] = "modules/juggler/" + (sub[1:] + "/" if sub else "") + name.split("/")[-1]
    return out


def save(src, ref, path, kind, n):
    with open(os.path.join(HERE, "files", "%02d.%s" % (n, kind)), "wb") as fh:
        fh.write(git(src, "show", "%s:%s" % (ref, path)))
    return "files/%02d.%s" % (n, kind)


def main():
    src, base, head = sys.argv[1:4]
    shutil.rmtree(os.path.join(HERE, "files"), ignore_errors=True)
    os.makedirs(os.path.join(HERE, "files"))
    before, after = packaged(src, base), packaged(src, head)
    plan, unproved = [], []
    changed = git(src, "diff", "--no-renames", "--name-status", base, head).decode("utf-8").splitlines()
    for n, line in enumerate(changed):
        status, path = line.split("\t")
        if path.startswith("juggler/tests/") or path.startswith((".github/", "scripts/")):
            continue
        entry = after.get(path) or before.get(path)
        if entry is None:
            unproved.append(path)
            continue
        plan.append({"source": path, "kind": "omni", "entry": entry,
                     "base": None if status == "A" else save(src, base, path, "base", n),
                     "new": None if status == "D" else save(src, head, path, "new", n)})
    for n, pair in enumerate(sys.argv[4:]):
        entry, local = pair.split("=", 1)
        shutil.copyfile(local, os.path.join(HERE, "files", "disk%02d.new" % n))
        plan.append({"source": local.replace("\\", "/").split("/")[-1], "kind": "disk", "entry": entry, "base": save(src, base, "browser/" + entry, "base", 90 + n), "new": "files/disk%02d.new" % n})
    head_sha = git(src, "rev-parse", head).decode().strip()
    with open(os.path.join(HERE, "plan.json"), "w", newline="\n") as fh:
        json.dump({"base": base, "head": head_sha, "files": plan, "not_proved_here": unproved}, fh, indent=1)
    for item in plan:
        print("in  %s -> %s" % (item["source"], item["entry"]))
    for path in unproved:
        print("NOT PROVED HERE (needs a build) %s" % path)


if __name__ == "__main__":
    main()
