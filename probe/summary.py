import re
import sys

rows = [line.split() for line in open(sys.argv[1], encoding="utf-8")]
fails = [r for r in rows if r[1] == "FAIL"]
print("F261 SUMMARY runs=%d fails=%d" % (len(rows), len(fails)))


def value(row, name):
    for mark in row[2:]:
        key, _, number = mark.partition("=")
        if key == name:
            return float(number)
    return None


for label, group in (("pass", [r for r in rows if r[1] == "pass"]), ("FAIL", fails)):
    for name in ("close", "reply", "detach", "load"):
        seen = sorted(v for v in (value(r, name) for r in group) if v is not None)
        if seen:
            print("F261 %s %s-after-resume ms n=%d min=%.3f p50=%.3f p90=%.3f max=%.3f"
                  % (label, name, len(seen), seen[0], seen[len(seen) // 2], seen[int(len(seen) * .9)], seen[-1]))
after = [r for r in rows if None not in (value(r, "close"), value(r, "reply"))]
print("F261 close-sent-after-the-reply-of-resume %d of %d" % (sum(value(r, "close") > value(r, "reply") for r in after), len(after)))
for r in rows:
    print("F261 ROW", " ".join(r))
