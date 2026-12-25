"""Temporary: the page also reports, as a last sub-test, the times of every sub-test."""
from pathlib import Path

page = Path("wpt/resource-timing/interim-response-times.html")
text = page.read_text(encoding="utf-8")
keep = "      if (origin === \"cross-origin\") {"
name = "origin + (with103 ? \" 103\" : \"\") + (with100 ? \" 100\" : \"\")"
assert text.count(keep) == 1
text = text.replace(keep, "      window.times = window.times || {};\n      window.times[" + name + "] = [entry.requestStart, entry.finalResponseHeadersStart, entry.firstInterimResponseStart];\n" + keep)
end = "</script>\n</body>"
assert text.count(end) == 1
text = text.replace(end, "  promise_test(async () => assert_unreached(JSON.stringify(window.times)), \"zz times\");\n" + end)
page.write_text(text, encoding="utf-8")
