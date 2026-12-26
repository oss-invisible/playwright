"""PROBE, never merged: one browser of the product for readings.py. A line of stdin is an ask, a line of stdout that starts with ``ARM `` is its answer."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

import _lab_egress
from _retail_reference import PlaywrightDriver
from _window_origin import launch_case
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _load


class _Address:
    def __init__(self, url):
        self._url = url

    def url(self, path):
        return self._url


def answer(record):
    print("ARM " + json.dumps(record), flush=True)


def main():
    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))
    try:
        with launch_case(os.environ["STEALTHFOX_E2E_BINARY"], CASE) as browser:
            long_driver = PlaywrightDriver(browser.new_context().new_page(), None)
            page = browser.new_context().new_page()
            answer({"ready": True})
            for line in sys.stdin:
                ask = json.loads(line)
                if ask["what"] == "long":
                    answer(_load(_Address(ask["url"]), long_driver, ask["same_page"], False)["times"])
                else:
                    page.goto(ask["url"])
                    deadline = time.monotonic() + 120
                    while not page.evaluate("window.out.done"):
                        assert time.monotonic() < deadline, "the page did not finish"
                        time.sleep(0.5)
                    out = page.evaluate("window.out")
                    page.goto("about:blank")
                    answer(out)
    finally:
        patch.undo()


if __name__ == "__main__":
    main()
