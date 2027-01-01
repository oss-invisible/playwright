"""A download the server still holds and the close of its context: where the file is while it is being written, what the
client answers after the close and how long each step takes, with the downloads of the line and with those of the form.
The same steps as ``_steps`` of tests/test_downloads_after_the_close_answer_as_stock_e2e.py, one row for each.

    python probe/d1/hang.py <arm> <how>     how = context (close the context first) | browser (close the browser at once)
                                                   | context-other (a second window stays open) | page (close the page,
                                                   no other window) | page-other (close the page, a second window open)

The cases with a second window ask whether the step waits only when the window it closes is the last one.

INVPW_BINARY_PATH and INVISIBLE_SEAL_FILE name the arm's engine. Only lines that begin with ROW are meant for the log.
"""
from __future__ import annotations

import faulthandler
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from test_download_is_intercepted_e2e import HELD_LENGTH, _serve_held  # noqa: E402

ARM, HOW = sys.argv[1], sys.argv[2]
#: A step that has not ended after this many seconds ends the process, with the stacks in the output.
STEP_SECONDS = 60


def row(text):
    print("ROW %s %s %s" % (ARM, HOW, text), flush=True)


def step(name, do):
    faulthandler.dump_traceback_later(STEP_SECONDS, exit=True)
    began = time.perf_counter()
    try:
        said = "answered %s" % type(do()).__name__
    except Exception as e:
        said = "refused %s: %s" % (type(e).__name__, str(e).strip().splitlines()[0][:120] if str(e).strip() else "")
    finally:
        faulthandler.cancel_dump_traceback_later()
    row("step=%s ms=%d %s" % (name, (time.perf_counter() - began) * 1000, said))


def parts():
    return sum(1 for _ in Path(tempfile.gettempdir()).rglob("*.part"))


def main():
    from invisible_playwright import InvisiblePlaywright

    server, url, release = _serve_held()
    # the server of the test cuts the held file when it is released: here it ends it, so that a download that goes on succeeds
    handler = server.RequestHandlerClass
    held_get = handler.do_GET

    def whole(self):
        held_get(self)
        if self.path.startswith("/slow") and release.is_set():
            try:
                self.wfile.write(b"x" * (HELD_LENGTH - 65536))
            except OSError:
                pass

    handler.do_GET = whole
    if ARM == "stock":
        # the Playwright of the pin with its own Firefox: what a client gets today from the stock product
        from playwright.sync_api import sync_playwright

        session = sync_playwright()
        browser = session.__enter__().firefox.launch(headless=True)
    else:
        session = InvisiblePlaywright(seed=4261, binary_path=os.environ["INVPW_BINARY_PATH"], headless=True)
        browser = session.__enter__()
    context = browser.new_context(accept_downloads=True)
    page = context.new_page()
    page.goto(url, timeout=30_000)
    with page.expect_download(timeout=30_000) as quick:
        page.click("#dl")
    quick = quick.value
    folder = os.path.dirname(str(quick.path()))
    with page.expect_download(timeout=30_000) as held:
        page.click("#slow")
    held = held.value
    for second in (1, 5, 15):
        page.wait_for_timeout(1000 * (second - {1: 0, 5: 1, 15: 5}[second]))
        row("after=%ds files_in_client_folder=%d parts_in_temp=%d" % (second, len(os.listdir(folder)), parts()))
    if HOW.endswith("-other"):
        browser.new_context().new_page()
    if HOW.startswith("page"):
        step("page.close", page.close)
        row("after_close parts_in_temp=%d" % parts())
        # does the download of the closed page go on: the server ends the file, and the client asks for it
        release.set()
        step("held.path", held.path)
        step("held.failure", held.failure)
        if os.path.isdir(folder):
            row("held_end files_in_client_folder=%s" % sorted(os.path.getsize(os.path.join(folder, n)) for n in os.listdir(folder)))
    if HOW.startswith("context"):
        step("context.close", context.close)
        row("after_close files_in_client_folder=%d parts_in_temp=%d" % (
            len(os.listdir(folder)) if os.path.isdir(folder) else 0, parts()))
        step("quick.path", quick.path)
        step("quick.save_as", lambda: quick.save_as(os.path.join(tempfile.mkdtemp(), "copy.bin")))
        step("quick.failure", quick.failure)
        step("held.path", held.path)
    step("browser.close", browser.close)
    step("exit", lambda: session.__exit__(None, None, None))
    row("after_exit parts_in_temp=%d" % parts())
    release.set()
    server.shutdown()


if __name__ == "__main__":
    main()
