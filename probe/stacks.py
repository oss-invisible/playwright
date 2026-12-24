"""TEMPORARY probe: the first 25 frames of the parent's main thread of every dump, grouped by equal stack."""
import json
import pathlib
import subprocess
import sys

folder, walker, symbols = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
groups = {}
for dmp in sorted(folder.glob("*.dmp")):
    run = subprocess.run([walker, "--json", "--symbols-path", symbols, "--symbols-url", "https://symbols.mozilla.org/",
                          "--symbols-cache", str(folder.parent.parent / "symcache"), str(dmp)], capture_output=True, text=True, timeout=300)
    try:
        report = json.loads(run.stdout)
    except ValueError:
        print("UNREAD", dmp.name, run.stderr[-300:])
        continue
    for index, thread in enumerate(report["threads"]):
        frames = ["%s!%s%s" % (f.get("module"), f.get("function") or f.get("module_offset"), " %s:%s" % (f["file"].split(":")[-2], f.get("line")) if f.get("file") else "")
                  for f in thread.get("frames", [])[:25]]
        thread["short"] = frames
    main = report["threads"][0]
    groups.setdefault(tuple(main["short"]), []).append(dmp.name)
    others = [(t.get("thread_name"), t["short"][:10]) for t in report["threads"][1:]
              if t.get("thread_name") in ("Renderer", "Compositor", "WRRenderBackend#1", "CanvasRenderer")]
    (folder / (dmp.stem + ".txt")).write_text(json.dumps([(t.get("thread_name"), t["short"]) for t in report["threads"]], indent=1), encoding="utf-8")
    if others and dmp.name.endswith("-a.dmp"):
        print("OTHERS", dmp.name, json.dumps(others)[:1500])
for stack, names in sorted(groups.items(), key=lambda item: -len(item[1])):
    print("STACK x%d %s" % (len(names), " ".join(names[:6])))
    for frame in stack:
        print("    " + frame)
