import glob
import json
import sys

rows = [json.loads(line) for path in sys.argv[1:] for line in open(path, encoding="utf-8")]
STEPS = (("client_continue", "client_close"), ("client_close", "arrive_close"), ("arrive_close", "take_close"),
         ("take_close", "submit"), ("submit", "jobstart"), ("jobstart", "opclose"), ("opclose", "write_close"),
         ("arrive_continue", "take_continue"), ("take_continue", "write_resume"), ("write_resume", "write_close"))


def ms(row, first, last, field=0, scale=1000.0):
    marks = row["marks"]
    if first not in marks or last not in marks:
        return None
    return (marks[last][field] - marks[first][field]) * scale


def one(row):
    text = " ".join("%s>%s=%.3f" % (a, b, v) for a, b in STEPS for v in [ms(row, a, b)] if v is not None)
    marks = row["marks"]
    if "client_close" in marks and "write_close" in marks:
        start, end = marks["client_close"][0], marks["write_close"][0]
        spent, opened = 0.0, None
        for phase, at in row["gc"]:
            if phase == "start":
                opened = at
            elif opened is not None:
                spent += max(0.0, min(at, end) - max(opened, start))
                opened = None
        text += " gc=%.3f cpu=%.1f machine_busy=%.1f machine_total=%.1f threads=%d>%d newthread=%d" % (
            spent * 1000, ms(row, "client_close", "write_close", 2), ms(row, "client_close", "write_close", 3),
            ms(row, "client_close", "write_close", 4), marks["client_close"][1], marks["write_close"][1], "newthread" in marks)
    return text


fails = [r for r in rows if r["ok"] == "FAIL"]
print("F261 SUMMARY runs=%d fails=%d" % (len(rows), len(fails)))
for first, last in STEPS:
    seen = sorted(v for v in (ms(r, first, last) for r in rows) if v is not None)
    if seen:
        at = lambda q: seen[min(len(seen) - 1, int(len(seen) * q))]
        print("F261 STEP %s>%s n=%d p50=%.3f p90=%.3f p99=%.3f max=%.3f" % (first, last, len(seen), at(.5), at(.9), at(.99), seen[-1]))
order = [v for v in (ms(r, "write_resume", "write_close") for r in rows) if v is not None]
print("F261 ORDER both_written=%d close_before_answer=%d" % (len(order), sum(1 for v in order if v < 0)))
for r in rows:
    gap = ms(r, "write_resume", "write_close")
    if r["ok"] == "FAIL" or (gap is not None and gap > 10):
        print("F261 SLOW %s %s %s" % (r["test"], r["ok"], one(r)))
