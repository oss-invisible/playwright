"""``report.py <junit.xml> <label>``: outcome and seconds of every test of a junit, and of a failure only the lines of the
test files it passed through and the lines of its message that are words of the client or of the test. Nothing that names
a file of the engine leaves the machine."""
import re
import sys
import xml.etree.ElementTree as ET

HIDDEN = re.compile(r"juggler|chrome://|resource://|\.js:|\.mjs|\.sys\b|tk1\.|omni", re.I)
TOLD = re.compile(r"Timeout|timed out|waiting (for|until)|Call log|assert|Error\b|Error:|Exception|crashed|errors of the clients|clicks,|has been closed|not found|refused", re.I)


def main(path, label):
    root = ET.parse(path).getroot()
    for suite in ([root] if root.tag == "testsuite" else root.findall("testsuite")):
        print("SUITE %s seconds=%s tests=%s failures=%s errors=%s skipped=%s" % (
            label, suite.get("time"), suite.get("tests"), suite.get("failures"), suite.get("errors"), suite.get("skipped")))
    for case in root.iter("testcase"):
        name = "%s::%s" % (case.get("classname"), case.get("name"))
        bad = [child for child in case if child.tag in ("failure", "error", "skipped")]
        outcome = bad[0].tag if bad else "passed"
        seconds = float(case.get("time") or 0)
        if outcome != "passed" or seconds > 20 or "load_of_many" in name or "first_click" in name:
            print("TEST %s %s %.1fs %s" % (label, outcome, seconds, name))
        if outcome in ("failure", "error"):
            text = (bad[0].get("message") or "") + "\n" + (bad[0].text or "")
            at = re.findall(r"tests[\\/]([A-Za-z0-9_]+\.py):(\d+)", text)
            print("AT %s %s" % (label, " ".join("%s:%s" % hit for hit in list(dict.fromkeys(at))[:8])))
            shown = set()
            for line in text.splitlines():
                line = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:PORT", line.strip())
                if line and TOLD.search(line) and not HIDDEN.search(line) and line not in shown:
                    shown.add(line)
                    print("SAID %s %s" % (label, line[:400]))
                if len(shown) >= 30:
                    break


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
