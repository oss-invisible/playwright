"""TEMPORARY probe: the table of a folder of <pid>.jsonl files."""
import collections
import json
import pathlib
import sys


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else None


def main(folder):
    ack_ms, waits, never, lost = [], collections.defaultdict(list), [], []
    outcomes = collections.Counter()
    for path in pathlib.Path(folder).rglob("*.jsonl"):
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        sends, acks, chrome = {}, {}, set()
        for r in rows:
            if r["k"] == "send" and r["id"]:
                sends[r["id"]] = r
            elif r["k"] == "ack":
                acks.setdefault(r["id"], r["t"])
            elif r["k"] == "chrome":
                chrome.add(r["id"])
            elif r["k"] in ("wait", "composited", "firstPaint"):
                key = r["k"] if r["k"] != "wait" else "wait:" + ("event" if r["what"].startswith("mouse event") else r["what"])
                waits[key].append(r["ms"])
                outcomes[(key, str(r.get("outcome", r.get("result"))), r.get("answer", ""))] += 1
                if r["k"] == "wait" and r["what"].startswith("mouse event") and r["outcome"] != "done":
                    lost.append((path.name, r))
        for i, s in sends.items():
            if i in acks:
                ack_ms.append(acks[i] - s["t"])
            elif i not in chrome:
                never.append((path.name, s))
    print("send->ack ms: n=%d median=%s p99=%s max=%s over5s=%d" % (len(ack_ms), pct(ack_ms, .5), pct(ack_ms, .99), pct(ack_ms, 1), sum(m > 5000 for m in ack_ms)))
    print("sent with no ack at all: %d; types: %s" % (len(never), dict(collections.Counter(s["type"] for _, s in never))))
    for key, v in sorted(waits.items()):
        print("%s: n=%d median=%s p99=%s max=%s over5s=%d" % (key, len(v), pct(v, .5), pct(v, .99), pct(v, 1), sum(m > 5000 for m in v)))
    print("outcomes:", sorted(outcomes.items(), key=str))
    for name, r in lost[:20]:
        rows = [json.loads(x) for x in next(pathlib.Path(folder).rglob(name)).read_text(encoding="utf-8").splitlines()]
        ident = int(r["what"].split()[-1])
        sent = [x for x in rows if x["k"] == "send" and x["id"] == ident]
        print("NOT DONE", name, r["outcome"], r["ms"], "send:", sent, "acked:", any(x["k"] == "ack" and x["id"] == ident for x in rows))
        if sent:
            for x in [x for x in rows if x.get("page") == sent[0].get("page") or x["k"] == "close"]:
                if sent[0]["t"] - 15000 <= x["t"] <= sent[0]["t"] + 2000:
                    print("    ", json.dumps(x))


if __name__ == "__main__":
    main(sys.argv[1])
