"""Probe (branch only, never merged): one browser of the product on one URL, kept until the file <flag> appears. Runs in the python of the arm."""
import os
import sys
import time

from invisible_playwright import InvisiblePlaywright

url, flag = sys.argv[1], sys.argv[2]
with InvisiblePlaywright(seed=4282, binary_path=os.environ["INVPW_BINARY_PATH"], headless=False) as browser:
    tab = browser.new_page()
    tab.goto(url)
    end = time.monotonic() + 120
    while not os.path.exists(flag) and time.monotonic() < end:
        tab.wait_for_timeout(500)
