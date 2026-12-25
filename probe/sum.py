import collections, glob, json, sys
rows = collections.defaultdict(list)
errs = collections.Counter()
for f in glob.glob(sys.argv[1] + "/*/*.jsonl"):
    system = ("windows" if "windows" in f else "linux") + (" ff77" if "ff77" in f else " d1one" if "d1one" in f else "")
    for line in open(f):
        r = json.loads(line)
        rows[system, r["side"], "cold" if r["cold"] else "warm"] += [x for x in r["out"] if "diff" in x]
        if r["err"]:
            errs[system, r["side"], r["err"][:100]] += 1


def q(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(p * len(values)))]


for key, v in sorted(rows.items()):
    if not v:
        print(key, "no rows")
        continue
    part = lambda f: "%.1f/%.1f/%.1f" % (q([f(x) for x in v], .1), q([f(x) for x in v], .5), q([f(x) for x in v], .9))
    mean = lambda f: sum(f(x) for x in v) / len(v)
    print("%-8s %-6s %-4s n=%d msg-before-load=%.1f%% load-msg p10/50/90=%s mean=%.2f" % (*key, len(v), 100 * sum(x["early"] for x in v) / len(v), part(lambda x: x["diff"]), mean(lambda x: x["diff"])))
    for name, f in (("src->msg", lambda x: x["tmsg"]), ("src->load", lambda x: x["tload"]), ("re->script", lambda x: x["run"] - x["re"]),
                    ("re->dcl", lambda x: x["dcl"] - x["re"]), ("re->interact", lambda x: x["di"] - x["re"]), ("dcl->load", lambda x: x["le"] - x["dcl"])):
        print("      %-11s p10/50/90=%s mean=%.2f" % (name, part(f), mean(f)))
print(dict(errs))
