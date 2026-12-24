"""TEMPORARY probe: totals, and for every event late by 5 s or lost its lines."""
import json
import pathlib
import sys

base = pathlib.Path(sys.argv[1])
reps = sends = late = lost = 0
for f in base.glob("counts-*.txt"):
    for line in f.read_text().split("\n"):
        if line:
            _, s, l, x = map(int, line.split())
            reps, sends, late, lost = reps + 1, sends + s, late + l, lost + x
print("TOTAL reps=%d sends=%d late5=%d lost_reps=%d" % (reps, sends, late, lost))
dog = base / "watchdog" / "watchdog.jsonl"
if dog.exists():
    for line in dog.read_text(encoding="utf-8").split("\n"):
        if line and '"k": "start"' not in line:
            print("DOG", line[:1500])
for folder in sorted(base.glob("rep-*")):
    if (folder / "lost.json").exists():
        print("LOST", folder.name, (folder / "lost.json").read_text()[:1500])
    for log in folder.glob("*.jsonl"):
        rows = []
        for line in log.read_text(encoding="utf-8", errors="replace").split("\n"):
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
        for slow in [r for r in rows if r["k"] == "late5"]:
            event, page = slow["id"], slow.get("page")
            print("LATE", folder.name, log.name, "id", event, slow.get("type"), "page", page)
            sent = next((i for i, r in enumerate(rows) if r["k"] == "send" and r["id"] == event), 0)
            before = [r for r in rows[:sent] if r.get("page") == page and r["k"] in ("paintAsk", "paintSeen", "firstPaint", "compositeExit", "composited")][-6:]
            mine = [r for r in rows[sent:] if r.get("id") == event or str(r.get("info", "")).split(" ")[1:2] == [str(event)] or r.get("what") == "mouse event %d" % event]
            for r in before + mine[:30]:
                print("   ", json.dumps(r)[:600])
