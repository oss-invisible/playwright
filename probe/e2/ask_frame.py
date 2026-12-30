"""The client of the measured line, with one change for the copies where a frame has no agent until the client asks: a
wait for the DOMContentLoaded of a frame below, which only the client knows of, asks the frame a question first, so that
its agent is born and can say it. Only with ``E2_ASK_FRAME`` set in the environment; unset, the client is as published.

    python probe/e2/ask_frame.py <checkout of the package>
"""
from __future__ import annotations

import sys
from pathlib import Path

WHAT = """                    "loadstate",
                    handle_load_state_event,
                )
"""
ASK = """                if __import__("os").environ.get("E2_ASK_FRAME") and state == "domcontentloaded" and self._parent_frame:
                    asyncio.create_task(self.evaluate("1")).add_done_callback(
                        lambda task: task.cancelled() or task.exception()
                    )
"""


def main():
    path = Path(sys.argv[1]) / "src" / "invisible_playwright" / "_pw" / "_impl" / "_frame.py"
    text = path.read_text("utf-8")
    if text.count(WHAT) != 1:
        sys.exit("ask_frame: the wait is there %d times" % text.count(WHAT))
    path.write_text(text.replace(WHAT, WHAT + ASK), "utf-8")
    print("ask_frame: written")


if __name__ == "__main__":
    main()
