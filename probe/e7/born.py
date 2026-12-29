"""Probe: what is born in a new tab on a click, and in the page that opens it, with a copy of the engine that says so.
A count, not a test, never merged. The openings are those of opening.py (a click of the system's mouse, ``window.open`` and a
link with ``target=_blank``). The copy ``bt`` sends a line for each thing it makes; this prints only numbers: a code, the kind
of the document (1 about:blank, 2 the new page, 3 the opener, 0 or 4 other), whether it is the opener's context, the codes of
the callers and of the method, how many times per opening, in which part of the opening (before the time origin of the new
document; until its DOMContentLoaded; the 30 ms after; later), the median start from the time origin and the median duration.
Twice: in a new context of the client, and in the default context (a persistent profile).
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import statistics
import sys
import tempfile
import threading
from pathlib import Path

import opening

TRACE = Path("/tmp/e7a.jsonl")
opening.PER_FORM, opening.WARMUP = 8, 4
opening.COPY["bt"] = "bt"


class Default(opening.Ours):
    """The same, in the default context: a persistent profile, whose context the launch returns."""

    async def __aenter__(self):
        from invisible_playwright.async_api import InvisiblePlaywright
        from _waits import GESTURE_NEVER_EXPIRES

        copies = Path(os.environ["VARIANTS_DIR"])
        os.environ["INVISIBLE_SEAL_FILE"] = str(copies / "bt.seal.json")
        self.profile = tempfile.mkdtemp(prefix="born-profile-")
        self.session = InvisiblePlaywright(seed=42, pin=opening.PIN, binary_path=str(copies / "bt" / "firefox"),
                                           humanize=False, headless=False, extra_prefs=GESTURE_NEVER_EXPIRES,
                                           profile_dir=self.profile)
        context = await self.session.__aenter__()
        self.page = context.pages[0] if context.pages else await context.new_page()
        await self.page.goto(self.url)
        return self

    async def __aexit__(self, *exc):
        await self.session.__aexit__(*exc)
        shutil.rmtree(self.profile, ignore_errors=True)


def count(mode, run):
    events = []
    for line in TRACE.read_text("utf-8", "replace").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass
    openers = {e[2] for e in events if e[1] == 3}
    total = opening.WARMUP + opening.PER_FORM * len(opening.FORMS)
    cells, openings = {}, {form: 0 for form in opening.FORMS}
    for seq in range(opening.WARMUP, total):
        if (run, seq) not in opening.ARRIVED or (run, seq) not in opening.PAGES:
            continue
        form = opening.FORMS[seq % len(opening.FORMS)]
        at = opening.ARRIVED[(run, seq)][1]
        page = opening.PAGES[(run, seq)]
        origin, dcl = page["origin"], page["dcl"]
        after = opening.ARRIVED.get((run, seq + 1))
        end = after[1] - 5 if after else origin + dcl + 250
        openings[form] += 1
        for code, kind, context, t, ms, callers, method in events:
            start = t - max(ms, 0)
            if not at - 5 <= start < end:
                continue
            key = (form, code, kind, int(context in openers), tuple(callers[:4]), method)
            part = 0 if start < origin else 1 if start < origin + dcl else 2 if start < origin + dcl + 30 else 3
            cell = cells.setdefault(key, {"parts": [0, 0, 0, 0], "starts": [], "ms": []})
            cell["parts"][part] += 1
            cell["starts"].append(start - origin)
            if ms >= 0:
                cell["ms"].append(ms)
    for form in opening.FORMS:
        rows = sorted((statistics.median(c["starts"]), key, c) for key, c in cells.items() if key[0] == form)
        number = openings[form]
        opening.row(kind="openings", mode=mode, form=form, n=number, events=len(events))
        for start, (_, code, kind, opener, callers, method), cell in rows:
            opening.row(kind="born", mode=mode, form=form, c=code, k=kind, o=opener, w=list(callers), m=method,
                        n=round(sum(cell["parts"]) / number, 2), ph=[round(p / number, 2) for p in cell["parts"]],
                        dt=round(start, 1), ms=round(statistics.median(cell["ms"]), 2) if cell["ms"] else -1)


async def measure(mouse):
    from _servers import LocalServer

    server = LocalServer(("127.0.0.1", 0), opening.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/o?run=" % server.server_address[1]
    failed = 0
    try:
        for mode in ("ctx", "def"):
            run = mode + "-bt"
            TRACE.unlink(missing_ok=True)
            try:
                browser = Default(url + run, "bt", None) if mode == "def" else opening.Ours(url + run, "bt", None)
                times, _, lost = await opening.block(browser, mouse, run)
                opening.row(kind="note", mode=mode, lost=lost, **{
                    "%s_%s" % (form, reading): round(opening.middle(values), 2)
                    for form, readings in times.items() for reading, values in readings.items()
                    if reading in ("origin", "dcl")})
                count(mode, run)
            except Exception as error:  # noqa: BLE001
                failed += 1
                opening.row(kind="error", mode=mode, error=opening.told(error))
    finally:
        server.shutdown()
        server.server_close()
    return failed


def main():
    wrapper = Path(os.environ.get("WRAPPER_DIR") or "wrapper").resolve()
    sys.path[:0] = [str(wrapper / "tests"), str(wrapper / "scripts")]
    failed = 1
    try:
        import pytest
        from _os_focus import a_display_of_its_own
        from _x_window_frame import a_window_manager

        with pytest.MonkeyPatch.context() as patch, a_display_of_its_own(patch, "%dx%dx24" % opening.SCREEN) as display, \
                a_window_manager(display):
            mouse = opening.XMouse()
            try:
                failed = asyncio.run(measure(mouse))
            finally:
                mouse.close()
    except BaseException as error:  # noqa: BLE001
        opening.row(kind="error", mode="all", error=opening.told(error))
    sys.stdout.flush()
    os._exit(1 if failed else 0)


if __name__ == "__main__":
    main()
