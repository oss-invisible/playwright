"""Hunt only: the focus evidence really holds lines of the parent process on this runner."""
import os
import sys

sys.path.insert(0, "tests")
from _focus_evidence import _desktop_windows, focus_evidence  # noqa: E402
from invisible_playwright import InvisiblePlaywright  # noqa: E402

with focus_evidence("canary") as focus:
    with InvisiblePlaywright(seed=42, binary_path=os.environ["FF"], headless=True) as browser:
        browser.new_context().new_page().set_content("<p>x</p>")
        windows = _desktop_windows(focus.desktops[-1]._handle)
    lines = focus.parent_log()
native = sum("WindowsEvent" in line for line in lines)
print("CANARY parent lines", len(lines), "of which window messages", native)
print("\n".join(windows))
sys.exit(0 if native and len(windows) > 1 else 1)
