"""A download the network cuts in the middle, with the downloads of the line and with those of the form: does the
browser live, does the download answer, does the next command work.

    python probe/d1/drop.py <arm> <short|chunked>

INVPW_BINARY_PATH and INVISIBLE_SEAL_FILE name the arm's engine. Only lines that begin with ROW are meant for the log.
"""
from __future__ import annotations

import faulthandler
import os
import sys
import time
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cd  # noqa: E402
import d  # noqa: E402

ARM, CASE = sys.argv[1], sys.argv[2]


def row(text):
    print("ROW drop %s %s %s" % (ARM, CASE, text), flush=True)


def alive():
    """The processes of the arm's browser, the parent among them: the parent is the one with no -contentproc."""
    exe = os.path.normcase(os.path.realpath(os.environ["INVPW_BINARY_PATH"]))
    folder = os.path.dirname(exe)
    parents = others = 0
    for process in psutil.process_iter(["exe", "cmdline"]):
        try:
            if os.path.dirname(os.path.normcase(os.path.realpath(process.info["exe"] or ""))) != folder:
                continue
            if "-contentproc" in (process.info["cmdline"] or []):
                others += 1
            else:
                parents += 1
        except (psutil.Error, OSError):
            pass
    return "parents=%d children=%d" % (parents, others)


def step(name, do):
    faulthandler.dump_traceback_later(30, exit=True)
    began = time.perf_counter()
    try:
        answer = do()
        said = "answered %r" % (answer,) if isinstance(answer, (str, int, type(None))) else "answered"
    except Exception as e:
        said = "refused %s: %s" % (type(e).__name__, (str(e).strip().splitlines() or [""])[0][:120])
    finally:
        faulthandler.cancel_dump_traceback_later()
    row("step=%s ms=%d %s | %s" % (name, (time.perf_counter() - began) * 1000, said[:160], alive()))


def main():
    server = cd.Server(("127.0.0.1", 0), d.Handler)
    cd.threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % server.server_address[1]
    session, browser = cd.start()
    context = browser.new_context(accept_downloads=True)
    page = context.new_page()
    closed = []
    page.on("close", lambda _: closed.append("page"))
    page.on("crash", lambda _: closed.append("crash"))
    browser.on("disconnected", lambda _: closed.append("disconnected"))
    page.goto(base + "page")
    row("before %s" % alive())
    with page.expect_download(timeout=20_000) as got:
        page.click("#" + CASE)
    got = got.value
    # the server cuts after one second
    time.sleep(4)
    step("evaluate", lambda: page.evaluate("1"))
    row("events=%s" % ",".join(closed or ["none"]))
    step("failure", got.failure)
    step("second_page", lambda: context.new_page().evaluate("2"))
    step("context.close", context.close)
    step("new_context", lambda: browser.new_context().new_page().evaluate("3"))
    row("events=%s" % ",".join(closed or ["none"]))
    step("browser.close", browser.close)
    step("exit", lambda: session.__exit__(None, None, None))
    server.shutdown()


if __name__ == "__main__":
    main()
