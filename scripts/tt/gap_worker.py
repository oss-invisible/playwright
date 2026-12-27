"""TEMPORARY probe, never merged: the product behind JSON lines on stdin/stdout, the page opened first and navigated after (so the window can be sized in between)."""
import json
import sys

from invisible_playwright import InvisiblePlaywright

binary, port, headless = sys.argv[1], int(sys.argv[2]), sys.argv[3] == "hidden"
prefs = {"marionette.port": port, "remote.prefs.recommended": False, "widget.windows.window_occlusion_tracking.enabled": False}
pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
with InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=headless, humanize=False,
                         extra_args=["-marionette", "-remote-allow-system-access"], extra_prefs=prefs) as opened:
    context = opened.new_context(no_viewport=True)
    pages = [context.new_page()]
    print(json.dumps("ready"), flush=True)
    for line in sys.stdin:
        cmd = json.loads(line)
        out = None
        if cmd["do"] == "new":
            pages.append(context.new_page())
        elif cmd["do"] == "goto":
            pages[-1].goto(cmd["url"], wait_until="load", timeout=30000)
        elif cmd["do"] == "read":
            out = pages[-1].evaluate("() => " + cmd["read"])
        elif cmd["do"] == "close":
            pages.pop().close()
        elif cmd["do"] == "quit":
            break
        print(json.dumps(out), flush=True)
