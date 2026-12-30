"""How often the first script of a tab just opened reads ``history.length`` 2: today's head (b) and gp14 opened by the
client, as the product opens a tab, against retail Firefox with the blank new tab page and a typed address. The page,
the site and the drivers are those of hist.py and newtab.py. A measurement, never merged.

    python probe/e3/first.py <machine> [--smoke]

One machine does the two arms of the engine in turns of 20 tabs, then retail.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hist import Tally, serve, url_of  # noqa: E402
from newtab import BLANK_PREFS, ours, retail_session, typed, visit  # noqa: E402

TABS, TURN = 80, 20


def engine(tally, arm, site, tabs):
    def turn():
        with ours(arm) as browser:
            for _ in range(tabs):
                def run(page):
                    page.set_default_timeout(30000)
                    tag = tally.tag()
                    page.goto(url_of(site, tag))
                    tally.load(arm, "first", "1 a", tag, "a")

                tally.rep(arm, "first", lambda: visit(browser, run))

    tally.rep(arm, "launch", turn)


def retail(tally, site, tabs):
    arm = "retail blank newtab"

    def every():
        with retail_session(BLANK_PREFS) as session:
            for _ in range(tabs):
                def run():
                    tag = tally.tag()
                    typed(session, url_of(site, tag))
                    tally.load(arm, "first", "1 a", tag, "a")

                tally.rep(arm, "first", run)

    tally.rep(arm, "session", every)


def main():
    machine = int(sys.argv[1])
    smoke = "--smoke" in sys.argv
    tabs, turn = (2, 2) if smoke else (TABS, TURN)
    site = serve()
    tally = Tally("first", machine)
    for _ in range(tabs // turn):
        for arm in ("b", "gp14"):
            engine(tally, arm, site, turn)
    retail(tally, site, tabs)
    errors = sum(sum(c.values()) for (_, _, step), c in tally.rows.items() if step == "error")
    read = {key[0] for key in tally.rows if key[2] == "1 a"}
    tally.emit()
    if errors or len(read) != 3:
        sys.exit("first: %d errors, arms read %d" % (errors, len(read)))


if __name__ == "__main__":
    main()
