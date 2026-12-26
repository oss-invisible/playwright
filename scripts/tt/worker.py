"""TEMPORARY probe, never merged: one browser of ours behind JSON lines on stdin/stdout (the candidate or a published wrapper, whichever python runs it)."""
import json
import os
import sys
import tempfile

from invisible_playwright import InvisiblePlaywright

binary, port, plain = sys.argv[1], int(sys.argv[2]), sys.argv[3] == "plain"
prefs = {"marionette.port": port}
if plain:       # the recommended prefs of Marionette off, as on the retail reference
    prefs.update({"remote.prefs.recommended": False, "widget.windows.window_occlusion_tracking.enabled": False})
READ = """() => { const n = performance.getEntriesByType('navigation')[0];
  return {dcl: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd, gap: window.probe.gap,
          long_tasks: window.probe.longTasks.reduce((a, b) => a + b, 0), request: n.responseEnd - n.requestStart, reduce: matchMedia('(prefers-reduced-motion: reduce)').matches}; }"""
prefs.update(json.loads(os.environ.get("TT_PREFS", "{}")))
pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
default = len(sys.argv) > 4 and sys.argv[4] == "default"      # the default container, as retail's new window is
extra = {"profile_dir": tempfile.mkdtemp(prefix="invpw-default-")} if default else {}
with InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=True, humanize=False,
                         extra_args=["-marionette", "-remote-allow-system-access"], extra_prefs=prefs, **extra) as opened:
    context = opened if default else opened.new_context()
    pages = {"first": context.new_page()}
    print(json.dumps("ready"), flush=True)
    for line in sys.stdin:
        cmd = json.loads(line)
        out = None
        if cmd["do"] == "open":
            pages[cmd["page"]] = context.new_page()
        if cmd["do"] in ("open", "goto"):
            pages[cmd["page"]].goto(cmd["url"], wait_until="load", timeout=30000)
        elif cmd["do"] == "read":
            out = pages[cmd["page"]].evaluate(READ)
        elif cmd["do"] == "stamps":
            out = pages[cmd["page"]].evaluate("() => { const n = performance.getEntriesByType('navigation')[0]; return [performance.timeOrigin + n.responseEnd, "
                                              "performance.timeOrigin + n.domContentLoadedEventEnd, performance.timeOrigin + n.loadEventEnd]; }")
        elif cmd["do"] == "times":
            out = pages[cmd["page"]].evaluate("() => { const n = performance.getEntriesByType('navigation')[0]; return [n.responseEnd, n.domContentLoadedEventEnd, n.loadEventEnd]; }")
        elif cmd["do"] == "close":
            pages.pop(cmd["page"]).close()
        elif cmd["do"] == "quit":
            break
        print(json.dumps(out), flush=True)
