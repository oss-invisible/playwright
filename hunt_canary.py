"""Hunt only: the go_back evidence really holds lines of the parent process, of the trace and of the wire on this runner."""
import os
import sys

sys.path.insert(0, "tests")
from _goback_evidence import _content_history, _parent_history, _trace, _wire, goback_evidence, told  # noqa: E402
from invisible_playwright import InvisiblePlaywright  # noqa: E402

with goback_evidence("canary") as evidence:
    with InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=True) as browser:
        page = browser.new_context().new_page()
        page.goto("data:text/html,a")
        page.goto("data:text/html,b")
        page.go_back()
    counts = [len(read(evidence.work)) for read in (_parent_history, _trace, _wire, _content_history)]
    print(told(evidence.work)[-3000:])
print("CANARY parent, trace, wire, content lines", counts)
sys.exit(0 if all(counts[:3]) else 1)
