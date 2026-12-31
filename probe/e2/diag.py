"""What the juggler trace of a folder says about a quiet document: counts, and the records of the diagnosis.

Only names of files, lines, functions, message names and the pages of the probe leave the machine."""
import json
import sys
from collections import Counter
from pathlib import Path

kinds, rows = Counter(), Counter()
files = [p for folder in sys.argv[1:] for p in Path(folder).glob("juggler-*.jsonl")]
for path in files:
    for line in path.read_text("utf-8", "replace").splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        where, what, detail = record.get("where"), record.get("what"), record.get("detail") or {}
        kinds[where, what] += 1
        if where == "e1diag" or "why" in detail:
            shown = {k: v for k, v in detail.items() if k in ("u", "documentURI", "why", "n", "names", "k", "t", "fragmentRoot", "agents")}
            for key in ("u", "documentURI"):
                if key in shown:
                    shown[key] = str(shown[key]).split("//", 1)[-1].split("/", 1)[-1][:40]
            rows[what, json.dumps(shown, sort_keys=True)] += 1
print("DIAG files %d" % len(files))
for (where, what), times in sorted(kinds.items(), key=str):
    if where in ("e1", "e1diag", "frame-child"):
        print("DIAG count %s %s %d" % (where, what, times))
for (what, shown), times in rows.most_common(60):
    print("DIAG %s x%d %s" % (what, times, shown[:500]))
