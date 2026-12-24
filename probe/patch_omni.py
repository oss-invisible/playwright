"""Diagnostic only: replaces files of the Juggler of an unpacked engine (never of a repository)."""
import pathlib, subprocess, sys, tempfile, zipfile

HERE = pathlib.Path(__file__).parent
FILES = {"modules/juggler/TargetRegistry.js": "TargetRegistry.js", "modules/juggler/FrameNavigations.js": "FrameNavigations.js",
         "modules/juggler/protocol/PageHandler.js": "PageHandler.js"}
done = set()
for omni in pathlib.Path(sys.argv[1]).rglob("omni.ja"):
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        try:
            with zipfile.ZipFile(omni) as z:
                z.extractall(root)
        except zipfile.BadZipFile:
            if subprocess.run(["unzip", "-q", "-o", str(omni), "-d", tmp]).returncode > 2:
                sys.exit("unzip failed on %s" % omni)
        hits = [n for n in FILES if (root / n).is_file()]
        if not hits:
            continue
        for name in hits:
            (root / name).write_bytes((HERE / FILES[name]).read_bytes().replace(b"\r\n", b"\n"))
            done.add(name)
        stale = [p for p in root.rglob("*") if p.is_file() and "juggler" in p.as_posix() and p.relative_to(root).parts[0].startswith("jsloader")]
        for p in stale:
            p.unlink()
        files = [p for p in root.rglob("*") if p.is_file()]
        omni.unlink()
        with zipfile.ZipFile(omni, "w", zipfile.ZIP_STORED) as z:
            for p in files:
                z.write(p, p.relative_to(root).as_posix())
        print("patched", omni, hits, "cache entries removed", len(stale))
if done != set(FILES):
    sys.exit("not patched: %s" % sorted(set(FILES) - done))
