"""The lock files X servers leave in /tmp when they are killed do not stop a launch: every number but the last one of the
range is taken by a lock whose process is gone, and the launch still finds the free one."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from _lifebench import Bench

pytestmark = pytest.mark.e2e


@pytest.fixture
def bench(firefox_binary, monkeypatch, tmp_path):
    return Bench(firefox_binary, monkeypatch, tmp_path)


def test_the_locks_of_dead_x_servers_do_not_stop_a_launch(bench):
    from invisible_core import _headless

    dead = subprocess.Popen([sys.executable, "-c", ""])
    dead.wait()
    mine = []
    try:
        for number in range(_headless._FIRST_DISPLAY, _headless._LAST_DISPLAY):
            path = "/tmp/.X%d-lock" % number
            try:
                lock = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444)
            except FileExistsError:
                continue
            mine.append(path)
            os.write(lock, b"%10d\n" % dead.pid)
            os.close(lock)

        async def body():
            async with bench.launch() as browser:
                page = await browser.new_page()
                assert await page.evaluate("() => 1") == 1

        bench.cell(body)
    finally:
        for path in mine:
            os.remove(path)
