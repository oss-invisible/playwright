"""One line per arm from the records of the probe (all/<artifact>/*.json), then the headers of one request of each kind."""
import json
import sys
from pathlib import Path

HEADERS_OF = ("r-base", "o-product", "o-bankfixed", "o-bank", "o-ctxonly")


def ranges(numbers):
    out, i = [], 0
    while i < len(numbers):
        j = i
        while j + 1 < len(numbers) and numbers[j + 1] == numbers[j] + 1:
            j += 1
        out.append(str(numbers[i]) if i == j else "%d-%d" % (numbers[i], numbers[j]))
        i = j + 1
    return ",".join(out)


rows, headers = [], []
for path in sorted(Path(sys.argv[1]).rglob("*.json")):
    record = json.loads(path.read_text(encoding="utf-8"))
    system = "W" if record["platform"] == "win32" else "L"
    arm = record["arm"]
    log = record.get("requests", [])
    gotos = [e for e in log if e["kind"] == "goto"]
    pages = [e for e in log if e["path"] == "/page"]
    zero = pages[0]["t"] if pages else 0.0
    favicons = [e for e in log if e["kind"] == "favicon"]
    others = [e for e in log if e["kind"] == "other"]
    background = []
    for entry in (e for e in log if e["kind"] == "background"):
        low = {n.lower(): v for n, v in entry["headers"]}
        via = sorted({c["gateway"] for c in record["connects"] if c["port"] == record.get("port") and entry["t"] - 0.8 <= c["t"] <= entry["t"] + 1.5})
        text = "+%.0fs" % (entry["t"] - zero)
        if record["connects"]:
            text += " via %s" % ("+".join(via) or "DIRECT")
        if "newtab" in record.get("marks", {}):
            text += " (%.1fs after newtab)" % (entry["t"] - record["marks"]["newtab"])
        first = {n.lower(): v for n, v in pages[0]["headers"]}
        text += " cookie=%s user=%s lang=%s (page lang=%s) sameUA=%s" % ("cookie" in low, "sec-fetch-user" in low, low.get("accept-language"), first.get("accept-language"), low.get("user-agent") == first.get("user-agent"))
        background.append(text)
    last = record["states"][-1] if record["states"] else {}
    prefs = last.get("prefs", {})
    state = ""
    if last:
        state = "idle=%s feeds=%s nocapture=%s as=%s shots=%s thumbs=%s/%s" % (
            last.get("idle"), prefs.get("browser.newtabpage.activity-stream.testing.shouldInitializeFeeds"), prefs.get("browser.pagethumbnails.capturing_disabled"),
            (last.get("activityStream") or {}).get("initialized"), [r["shot"] for r in (last.get("topSites") or [])][:3], last.get("profileThumbnails"),
            last.get("localThumbnails"))
    via_all = {}
    for c in record["connects"]:
        if c["port"] == record.get("port"):
            via_all[c["gateway"]] = via_all.get(c["gateway"], 0) + 1
    rows.append("%s %-13s goto=%d fav=%d@[%s] bg=%d %s other=%d%s | %s%s" % (
        system, arm, len(gotos), len(favicons), ranges([e["visit"] for e in favicons]), len(background), "; ".join(background), len(others),
        " connects=%s" % via_all if via_all else "", state, " ERROR %s" % record["error"] if record.get("error") else ""))
    if arm in HEADERS_OF and system == "L":
        for kind in ("goto", "favicon", "background"):
            found = [e for e in log if e["kind"] == kind]
            if found:
                headers.append("%s %s %s: %s" % (system, arm, kind, " | ".join("%s: %s" % (n, v if n.lower() != "user-agent" else "UA") for n, v in found[0]["headers"])))
    if last.get("places"):
        headers.append("%s %s places: %s topSites=%s" % (system, arm, last["places"][:2], (last.get("topSites") or [])[:2]))
    for label in ("start", "visited", "waiting", "end"):
        idles = [s.get("idle") for s in record["states"] if s.get("label") == label]
        if arm in ("r-base", "o-bankfixed") and idles:
            headers.append("%s %s idle %s: %s" % (system, arm, label, idles))
    for e in others[:2]:
        headers.append("%s %s other: %s %s" % (system, arm, e["path"], [n for n, _ in e["headers"]]))

print("\n".join(rows))
print()
print("\n".join(headers))
