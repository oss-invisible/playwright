"""One browser of our own in a process of its own: it loads the long page it is asked for and answers the times of the load.

``tests/test_the_times_of_a_long_page_e2e.py`` reads the same page on three or four browsers in turn. Two of them are Playwright's and need a driver each, and the published package needs an
environment of its own, so each browser of ours runs in a process: ``python _two_looks_arm.py <firefox>``, with ``-`` for the engine of the package the process imports.

A line of stdin is ``{"url": ..., "same_page": ...}``; the answer is a line of stdout that starts with ``ARM `` and holds ``{"times": {...}, "snapshots": n, "inner": [w, h]}``. The first ``ARM `` line says
the browser is up, with the versions, the place of the package and the size of its page. The load is ``_load`` of the long page, the same gesture as on the other browsers: a page of its own, closed
at its end. A line ``{"scripts": url, "listening": ...}`` is one load of the page of a hundred scripts (``tests/_hundred_scripts.py``), answered with what that load read, and a line
``{"nodes": url}`` one load of its page of a thousand nodes, and ``{"stroke": url}`` one load of the page of the stroked sentence (``tests/_stroked_sentence.py``).
"""
from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

#: How long a browser of an arm may take to say it is up or to answer one load, in seconds: more than the deadlines the load itself has, so this one speaks only for a hung process.
ANSWER_S = 300


class Arm:
    """A browser of the product in its own process. ``python`` is the interpreter of the environment whose package it runs."""

    def __init__(self, name: str, python: str, firefox: Optional[str], env: Mapping[str, str], cwd: Path) -> None:
        self.name = name
        self.process = subprocess.Popen([python, "-u", str(Path(__file__).resolve()), firefox or "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                        encoding="utf-8", errors="replace", env=dict(env), cwd=str(cwd))
        self._lines: "queue.Queue[Optional[str]]" = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.ready: Dict[str, Any] = self._answer()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _answer(self) -> Dict[str, Any]:
        while True:
            try:
                line = self._lines.get(timeout=ANSWER_S)
            except queue.Empty:
                self.process.kill()
                raise RuntimeError("the %s browser did not answer in %d s" % (self.name, ANSWER_S)) from None
            if line is None:
                raise RuntimeError("the %s browser ended with %r (its error is above, on stderr)" % (self.name, self.process.wait(ANSWER_S)))
            if line.startswith("ARM "):
                return json.loads(line[4:])
            sys.stderr.write("%s: %s" % (self.name, line))

    def _ask(self, question: Dict[str, Any]) -> Dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(question) + "\n")
        self.process.stdin.flush()
        return self._answer()

    def load(self, url: str, same_page: bool) -> Dict[str, Any]:
        return self._ask({"url": url, "same_page": same_page})

    def scripts(self, url: str, listening: bool) -> Dict[str, Any]:
        return self._ask({"scripts": url, "listening": listening})

    def nodes(self, url: str) -> Dict[str, Any]:
        return self._ask({"nodes": url})

    def stroke(self, url: str) -> Dict[str, Any]:
        return self._ask({"stroke": url})

    def still(self, url: str) -> Dict[str, Any]:
        return self._ask({"still": url})

    def close(self) -> None:
        """Ends the process: its browser closes as stdin does, and a process that does not end is killed."""
        if self.process.poll() is not None:
            return
        assert self.process.stdin is not None
        try:
            self.process.stdin.close()
            self.process.wait(ANSWER_S)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait(ANSWER_S)


class _Address:
    """What ``_load`` asks of a site, when the server is in another process."""

    def __init__(self, url: str) -> None:
        self._url = url

    def url(self, path: str) -> str:
        return self._url


def _answer(record: Dict[str, Any]) -> None:
    print("ARM " + json.dumps(record), flush=True)


def main(firefox: str) -> None:
    import tempfile
    from importlib.metadata import version

    import invisible_playwright
    import pytest

    import _hundred_scripts
    import _lab_egress
    import _stroked_sentence
    from _retail_reference import PlaywrightDriver
    from _window_origin import launch_case
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _load

    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))       # as the tests have it (conftest): no launch asks the internet where it leaves from
    try:
        with launch_case(None if firefox == "-" else firefox, CASE) as browser:
            driver = PlaywrightDriver(browser.new_context().new_page(), None)
            _answer({"ready": True, "wrapper": version("invisible-playwright"), "core": version("invisible-core"), "package": str(Path(invisible_playwright.__file__).parent),
                     "inner": driver.eval(_hundred_scripts.PAGE_SIZE)})
            for line in sys.stdin:
                ask = json.loads(line)
                if "scripts" in ask:
                    _answer(_hundred_scripts.load(driver, ask["scripts"], ask["listening"]))
                    continue
                if "nodes" in ask:
                    _answer(_hundred_scripts.load_nodes(driver, ask["nodes"]))
                    continue
                if "stroke" in ask:
                    _answer(_stroked_sentence.load(driver, ask["stroke"]))
                    continue
                if "still" in ask:
                    _answer(_hundred_scripts.load_still(driver, ask["still"]))
                    continue
                load = _load(_Address(ask["url"]), driver, ask["same_page"], False, after_pause=True)
                _answer({"times": load["times"], "snapshots": len(load["snapshots"]), "inner": load["inner"]})
    finally:
        patch.undo()


if __name__ == "__main__":
    main(*sys.argv[1:])
