"""Probe: which way of asking the Focus log gives lines of the PARENT process of our browser."""
import glob
import os
import re

from invisible_playwright import InvisiblePlaywright

for name, env_value, suffix, prefs in (
        ("env", "timestamp,sync,Focus:5", "", {}),
        ("env-pid", "timestamp,sync,Focus:5", "-%PID", {}),
        ("prefs", None, "-%PID", {"logging.Focus": 5, "logging.config.sync": True, "logging.config.add_timestamp": True}),
        ("prefs-env", "timestamp,sync,Focus:5", "-%PID", {"logging.Focus": 5, "logging.config.sync": True})):
    base = os.path.abspath("canary-" + name)
    os.environ.pop("MOZ_LOG", None)
    if env_value:
        os.environ["MOZ_LOG"] = env_value
    os.environ["MOZ_LOG_FILE"] = base + suffix
    with InvisiblePlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], humanize=False, headless=True, extra_prefs=prefs) as browser:
        page = browser.new_context().new_page()
        page.set_content("<button onclick=\"window.p=window.open('about:blank','p','width=300,height=200')\">o</button>")
        page.click("button")
        page.wait_for_timeout(500)
        page.evaluate("window.p.close()")
        page.wait_for_timeout(500)
    for path in sorted(glob.glob(base + "*")):
        lines = open(path, errors="replace").read().splitlines()
        parent = [l for l in lines if "[Parent " in l]
        if parent or "child" not in path:
            print("CANARY", name, os.path.basename(path), "lines", len(lines), "parent", len(parent))
            for l in [l for l in parent if re.search("Raised|Lowered|ActivateOrDeactivate", l)][:4]:
                print("CANARY ", l[-160:])
