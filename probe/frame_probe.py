import os

from invisible_playwright import InvisiblePlaywright

with InvisiblePlaywright(seed=4264, binary_path=os.environ["PROBE_BINARY"], headless=True) as browser:
    page = browser.new_page()
    page.goto("data:text/html,<body style='margin:0;background:%23ff00ff'>")
    page.wait_for_timeout(3000)
    print("CELL", page.evaluate("[innerWidth, innerHeight, outerWidth, outerHeight, screenX, screenY, mozInnerScreenX, mozInnerScreenY]"), page.viewport_size)
