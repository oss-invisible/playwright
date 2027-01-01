"""``junit_lines.py <junit.xml> <label>``: the outcome of every test, without the text of any error (the copies run texts that are not published:
of a failure only the type of the error and the lines of the test files it passed through)."""
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter

PHRASES = ("BrowserType.launch", "has been closed", "Connection closed", "seal", "GeoIP", "tracking", "certificate", "executable",
           "crashed", "Protocol error", "NS_ERROR", "timed out", "Timeout", "not found", "fixture", "security state", "profile",
           "permission", "proxy", "version", "setup", "teardown", "No module named")
found, label = Counter(), sys.argv[2]
for case in ET.parse(sys.argv[1]).getroot().iter("testcase"):
    name = "%s::%s" % (case.get("classname"), case.get("name"))
    bad = [child for child in case if child.tag in ("failure", "error", "skipped")]
    outcome = bad[0].tag if bad else "passed"
    found[outcome] += 1
    extra = ""
    if outcome in ("failure", "error"):
        text = (bad[0].get("message") or "") + "\n" + (bad[0].text or "")
        kind = re.match(r"[A-Za-z_.]*(?:Error|Exception|Timeout|Failed)", text)
        lines = sorted(set(re.findall(r"tests[\\/]([A-Za-z0-9_]+\.py):(\d+)", text)))
        # only class names, names of Python files and fixed phrases leave the machine: never the words of an error
        classes = sorted(set(re.findall(r"\b[A-Za-z_]*(?:Error|Exception|Timeout|Failed|Closed|Refused|Mismatch)\b", text)))
        files = re.findall(r"([A-Za-z0-9_]+\.py):(\d+)", text)
        said = [p for p in PHRASES if p.lower() in text.lower()]
        # names of methods of Gecko interfaces, and file and line and function of the driver: no words of a message
        sites = sorted(set(re.findall(r"nsI[A-Za-z0-9]+\.[A-Za-z]+|[A-Za-z_][A-Za-z0-9_]*@(?=chrome://juggler)|"
                                      r"(?:PageAgent|FrameTree|main|Runtime|PageHandler|SimpleChannel|ContentMux|JugglerFrameChild|Helper)"
                                      r"(?:\.sys)?\.m?js:\d+", text)))
        print("SITES %s %s %s" % (label, name.split("::")[-1][:90], ",".join(sites[:14])))
        # the codes of Gecko and the names of the calls of the protocol, which the client's own code has: nothing else
        names = sorted(set(re.findall(r"NS_ERROR_[A-Z0-9_]+|\b(?:Page|Runtime|Network|Browser|Frame|ElementHandle|Locator|BrowserContext)"
                                      r"\.[a-zA-Z_]+\b", text)))
        if not found["told"] and "BrowserType.launch" in text:
            found["told"] += 1
            # plain English words only, every other token is masked
            for line in [l for l in text.splitlines() if l.strip()][:40]:
                words = [w if re.fullmatch(r"[A-Za-z]?[a-z]+[,.:;]?|BrowserType\.launch:?|[A-Z]{2,}[,.:]?|\d{1,3}", w) else "#" for w in line.split()]
                if any(w != "#" for w in words):
                    print("SAID %s %s" % (label, " ".join(words)[:200]))
        extra = " %s %s classes=%s files=%s phrases=%s names=%s" % (kind.group(0) if kind else "?", ",".join("%s:%s" % hit for hit in lines[:6]),
                                                         ",".join(classes[:8]), ",".join("%s:%s" % hit for hit in files[-6:]), "|".join(said), ",".join(names[:8]))
    if outcome != "passed" or "right_after_goto" in name:
        print("TEST %s %s %s%s" % (label, outcome, name, extra))
    if outcome in ("failure", "error") and "--whole" in sys.argv:
        for line in [l.strip() for l in (bad[0].get("message") or "").splitlines() if l.strip()][:12]:
            if not any(at in line for at in ("Regex", "Input:", "Page.", "NS_ERROR", "assert", "Error")):
                continue
            if any(at in line for at in ("chrome://", "resource://", ".js:", ".mjs:", "tk1.")):
                line = "[withheld]"
            print("MESSAGE %s %s" % (label, re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:PORT", line)[:300]))
found.pop("told", None)
print("TEST %s total %s" % (label, dict(found)))
