import glob, json, sys
sys.path.insert(0, "probe")
from lab import summary
rows = [json.loads(l) for f in glob.glob(sys.argv[1] + "/**/*.jsonl", recursive=True) for l in open(f)]
print("shards", len({r["shard"] for r in rows}), "cores", sorted({r.get("cores") for r in rows if r.get("cores")}),
      "isolated", sorted({str(r.get("isolated")) for r in rows}))
print(summary(rows))
