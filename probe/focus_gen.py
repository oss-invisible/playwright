"""Probe, never merged. Writes into the checked-out suite a copy of one upstream test, run 30 times, that records when each
page stops drawing (covered) and when its content receives the mouse."""
import pathlib

NAME = "test_should_not_affect_mouse_event_target_page"
suite = pathlib.Path("suite/tests/async")
source = (suite / "test_emulation_focus.py").read_text(encoding="utf-8")
body = source[source.index("async def " + NAME):]
body = body[:body.index("\nasync def test_", 10)]

REC = '''() => {
  const T = () => performance.timeOrigin + performance.now();
  const t = window.__t = {log: [], last: T()};
  for (const n of ['visibilitychange', 'focus', 'blur', 'mousemove', 'mousedown', 'mouseup', 'click'])
    addEventListener(n, () => t.log.push([n, T(), document.visibilityState]), true);
  const frame = () => { const now = T(); if (now - t.last > 100) t.log.push(['frames stopped', t.last, now]); t.last = now;
                        requestAnimationFrame(frame); };
  requestAnimationFrame(frame);
}'''


def sub(old, new):
    global body
    assert body.count(old) == 1, old
    body = body.replace(old, new)


sub("page: Page, server: Server\n", "page: Page, server: Server, n: int\n")
sub("    page2 = await page.context.new_page()\n",
    "    page2 = await page.context.new_page()\n    await asyncio.gather(page.evaluate(REC), page2.evaluate(REC))\n")
sub("""    await asyncio.gather(
        page.mouse.click(1, 1),
        page2.mouse.click(1, 1),
    )
""", """    marks = []

    async def click(p, who):
        marks.append([who, "call", time.time() * 1000])
        try:
            await p.mouse.click(1, 1)
            marks.append([who, "done", time.time() * 1000])
        except Exception as error:
            marks.append([who, "error " + str(error).splitlines()[0], time.time() * 1000])
            raise

    outcome = "failed"
    try:
        await asyncio.gather(click(page, 1), click(page2, 2))
        outcome = "passed"
    finally:
        seen = {}
        for who, p in ((1, page), (2, page2)):
            seen[who] = await p.evaluate("() => ({now: performance.timeOrigin + performance.now(), last: __t.last, log: __t.log})")
        t0 = marks[0][2]
        rel = lambda v: round(v - t0)
        print("PROBE", json.dumps({"n": n, "outcome": outcome, "python": [[w, what, rel(at)] for w, what, at in marks],
              "pages": {w: {"now": rel(s["now"]), "last_frame": rel(s["last"]),
                            "log": [[e[0], rel(e[1]), rel(e[2]) if e[0] == "frames stopped" else e[2]] for e in s["log"]]}
                        for w, s in seen.items()}}), flush=True)
""")
head = """import asyncio
import json
import time

import pytest

from playwright.async_api import Page
from tests.server import Server

REC = REC_TEXT


@pytest.mark.parametrize('n', range(30))
""".replace("REC_TEXT", repr(REC))
(suite / "test_zz_probe_focus.py").write_text(head + body, encoding="utf-8")
