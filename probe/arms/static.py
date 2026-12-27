"""Probe (branch only, never merged): retail Firefox and the engine of the build run side by side, from the files of the two installs: files of one side only, the build
configuration each browser shows at about:buildconfig, and the default prefs each ships.

    python probe/arms/static.py <out.txt>      with FF=<engine executable>, INVPW_RETAIL_FIREFOX
"""
import difflib
import html
import os
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
sys.path.insert(0, str(HERE))

PREF = re.compile(r'^\s*(?:sticky_)?pref\(\s*"([^"]+)"\s*,\s*(.*?)\)\s*;', re.M)


def files(root):
    return {os.path.relpath(os.path.join(where, name), root).replace("\\", "/"): os.path.getsize(os.path.join(where, name)) for where, _, names in os.walk(root) for name in names}


def sections(path):
    """{section name: size in the file} of an ELF64 or PE binary."""
    data = Path(path).read_bytes()
    if data[:4] == b"\x7fELF":
        table, entry, count, names = struct.unpack_from("<Q", data, 0x28)[0], *struct.unpack_from("<3H", data, 0x3A)
        rows = [struct.unpack_from("<IIQQQQ", data, table + i * entry) for i in range(count)]
        text = rows[names][4]
        return {data[text + r[0]:data.index(b"\0", text + r[0])].decode(): r[5] for r in rows[1:]}
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    count, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    rows = [struct.unpack_from("<8sIIII", data, pe + 24 + optional + i * 40) for i in range(count)]
    return {r[0].rstrip(b"\0").decode(): r[1] for r in rows}


def shipped(root, entries):
    """(build configuration as lines, {default pref: value}) of an install."""
    config, prefs = [], {}
    for jar in ("omni.ja", "browser/omni.ja"):
        for name, data in entries(os.path.join(root, jar)):
            if name.endswith("content/global/buildconfig.html"):
                text = re.sub(r"<(?:/tr|/p|/h\d|br)[^>]*>", "\n", data.decode("utf-8"))
                config = [line for line in (" ".join(html.unescape(re.sub(r"<[^>]+>", " ", raw)).split()) for raw in text.split("\n")) if line]
            elif name.endswith(".js") and (name == "greprefs.js" or name.startswith(("defaults/pref/", "defaults/preferences/"))):
                prefs.update(PREF.findall(data.decode("utf-8", "replace")))
    for where in ("defaults/pref", "browser/defaults/preferences"):
        for path in sorted(Path(root, where).glob("*.js")):
            prefs.update(PREF.findall(path.read_text(encoding="utf-8", errors="replace")))
    return config, prefs


def main(out_path):
    import omni
    from _retail_reference import retail_executable

    retail, ours = os.path.dirname(os.path.abspath(retail_executable())), os.path.dirname(os.path.abspath(os.environ["FF"]))
    out = ["retail %s" % retail, "ours %s" % ours]
    theirs_files, our_files = files(retail), files(ours)
    for title, only, sizes in (("only ours", set(our_files) - set(theirs_files), our_files), ("only retail", set(theirs_files) - set(our_files), theirs_files)):
        out.append("== files %s: %d, %.1f MB" % (title, len(only), sum(sizes[n] for n in only) / 1e6))
        out += ["%10d %s" % (sizes[n], n) for n in sorted(only)]
    out.append("== files of both sides over 1 MB (retail, ours)")
    out += ["%10d %10d %s" % (theirs_files[n], our_files[n], n) for n in sorted(set(our_files) & set(theirs_files)) if theirs_files[n] > 1e6]
    for name in sorted(set(our_files) & set(theirs_files)):
        if theirs_files[name] > 5e5 and name.rsplit("/", 1)[-1].rsplit(".", 1)[-1] in ("so", "dll", "exe"):
            a, b = sections(os.path.join(retail, name)), sections(os.path.join(ours, name))
            out.append("== sections of %s (retail, ours, ours-retail)" % name)
            out += ["%10d %10d %+10d %s" % (a.get(s, 0), b.get(s, 0), b.get(s, 0) - a.get(s, 0), s) for s in sorted(set(a) | set(b))]
    (their_config, their_prefs), (our_config, our_prefs) =shipped(retail, omni.entries), shipped(ours, omni.entries)
    if not their_config or not our_config or len(their_prefs) < 100 or len(our_prefs) < 100:
        raise SystemExit("FAIL read: config %d and %d lines, prefs %d and %d" % (len(their_config), len(our_config), len(their_prefs), len(our_prefs)))
    out.append("== build configuration: retail against ours")
    out += list(difflib.unified_diff(their_config, our_config, "retail", "ours", lineterm="", n=0))
    for title, names in (("only ours", set(our_prefs) - set(their_prefs)), ("only retail", set(their_prefs) - set(our_prefs)),
                         ("other value", {n for n in set(our_prefs) & set(their_prefs) if our_prefs[n] != their_prefs[n]})):
        out.append("== default prefs %s: %d" % (title, len(names)))
        out += ["%s retail=%s ours=%s" % (n, their_prefs.get(n, "-"), our_prefs.get(n, "-")) for n in sorted(names)]
    Path(out_path).write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out[:2000]))


if __name__ == "__main__":
    main(sys.argv[1])
