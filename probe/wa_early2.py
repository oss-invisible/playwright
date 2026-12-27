"""Retail Firefox 162.0.2 on Windows: abort() of a WebAuthn request before its dialog, when it is NOT the first request of the session.

One browser per measurement: a first request is left to its dialog and aborted, then the measured one is aborted
MS after it is made, a new request follows in the same task, and another one 4 s later.

    python probe/wa_early2.py --label NAME --out FILE [--sessions 16]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tests"))

import wa_times as base  # noqa: E402

PAGE = base.PAGE.split("// abort() and a new request")[0] + r"""
async function early(kind, ms) {
  const events = [];
  let t0 = now();
  const note = (name) => events.push([name, now() - t0]);
  addEventListener("blur", (e) => { if (e.target === window) note("blur"); });
  addEventListener("focus", (e) => { if (e.target === window) note("focus"); });
  const focused = await focus();
  const warm = new AbortController();
  t0 = now(); note("warm");
  const w = request(kind, warm.signal).then(() => note("warm:resolved"), (e) => note("warm:" + e.name));
  while (document.hasFocus() && now() - t0 < 6000) await after(25);
  const warmBlurred = !document.hasFocus();
  await after(300); note("warm:abort"); warm.abort(); await w;
  await after(1500);
  const refocused = await focus();
  const a = new AbortController(), b = new AbortController(), c = new AbortController();
  let done = null, at = 0, third = null;
  t0 = now(); note("measured");
  const p1 = request(kind, a.signal).then(() => note("first:resolved"), (e) => note("first:" + e.name));
  await after(ms);
  const blurredBefore = !document.hasFocus();
  const a0 = now() - t0; note("abort"); a.abort();
  const p2 = request(kind, b.signal).then(() => { done = "resolved"; at = now() - t0; },
    (e) => { done = e.name; at = now() - t0; note("next:" + e.name); });
  await after(4000);
  const outcome = done || "pending", nextMs = done ? at - a0 : null, focusedAfter = document.hasFocus();
  const c0 = now();
  const p3 = request(kind, c.signal).then(() => { third = ["resolved", now() - c0]; }, (e) => { third = [e.name, now() - c0]; });
  await after(2000);
  const thirdOut = third || ["pending", null];
  b.abort(); c.abort(); await Promise.race([Promise.all([p1, p2, p3]), after(3000)]);
  await after(1000);
  // the dialog which stayed up is closed as a person closes it: the real mouse on its Cancel button
  const stuck = !document.hasFocus();
  let closed = null, backMs = null;
  if (stuck) {
    const c1 = now(); note("close");
    closed = await fetch("/close", {cache: "no-store"}).then((r) => r.text());
    while (!document.hasFocus() && now() - c1 < 20000) await after(50);
    backMs = document.hasFocus() ? now() - c1 : null;
    await after(1500);
  }
  const d = new AbortController();
  let fourth = null;
  const d0 = now(); note("fourth");
  const p4 = request(kind, d.signal).then(() => { fourth = ["resolved", now() - d0]; }, (e) => { fourth = [e.name, now() - d0]; });
  await after(3000);
  const fourthOut = fourth || ["pending", null], fourthBlurred = !document.hasFocus();
  note("fourth:abort"); d.abort(); await Promise.race([p4, after(3000)]);
  await after(1500);
  return {kind, ms, focused, warmBlurred, refocused, blurredBefore, outcome, nextMs, focusedAfter, third: thirdOut, stuck, closed, backMs,
          fourth: fourthOut, fourthBlurred, finalFocus: document.hasFocus(), events};
}
(async () => {
  const record = {ua: navigator.userAgent, rows: [await early("%KIND%", %MS%)]};
  await fetch("/record", {method: "POST", body: JSON.stringify(record)});
})();
</script>"""


FIND = r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::RootElement
$yes = [System.Windows.Automation.Condition]::TrueCondition
$cancel = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, "Cancel")
foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $yes)) {
  "W|" + $w.Current.ClassName + "|" + $w.Current.Name
  foreach ($b in $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cancel)) {
    $r = $b.Current.BoundingRectangle
    "B|" + $w.Current.ClassName + "|" + [int]($r.X + $r.Width / 2) + "|" + [int]($r.Y + $r.Height / 2)
  }
}
"""


def close_dialog() -> str:
    """The Cancel button of the dialog on the desktop of the runner, pressed with the mouse."""
    import ctypes

    out = subprocess.run(["powershell", "-NoProfile", "-Command", FIND], capture_output=True, text=True, timeout=60).stdout
    print(out, flush=True)
    buttons = [line.split("|") for line in out.splitlines() if line.startswith("B|")]
    if not buttons:
        return "no Cancel button"
    u32 = ctypes.windll.user32
    u32.SetProcessDPIAware()
    u32.SetCursorPos(int(buttons[0][2]), int(buttons[0][3]))
    time.sleep(0.2)
    u32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.08)
    u32.mouse_event(0x0004, 0, 0, 0, 0)
    return "pressed in " + buttons[0][1]


def with_close(server):
    handler = server.RequestHandlerClass
    plain = handler.do_GET

    def do_GET(self) -> None:
        if self.path == "/close":
            try:
                self._send(close_dialog().encode(), "text/plain")
            except Exception as error:   # the record says what failed
                self._send(repr(error).encode(), "text/plain")
        else:
            plain(self)

    handler.do_GET = do_GET
    return server


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--sessions", type=int, default=16)
    args = parser.parse_args()
    import _retail_reference as retail

    rows = []
    for i in range(args.sessions):
        kind, ms = ("create", "get")[i % 2], (20, 70)[(i // 2) % 2]
        base.PAGE = PAGE.replace("%KIND%", kind).replace("%MS%", str(ms))
        box = base.Box()
        server = with_close(base.serve(box, 1))
        try:
            with retail.RetailSession(retail.retail_executable(), 1.0, reads_focus=True) as session:
                retail.RetailDriver(session).goto("http://localhost:%d/" % server.server_address[1])
                deadline = time.time() + 120
                while not box.done.is_set() and time.time() < deadline:
                    if box.want_focus.is_set():
                        box.want_focus.clear()
                        base.bring_to_front()
                        box.focused.set()
                    time.sleep(0.02)
        finally:
            server.shutdown()
        row = box.record["rows"][0] if box.record else {"kind": kind, "ms": ms, "outcome": "NO RECORD"}
        rows.append(row)
        print(i, kind, ms, "warm", row.get("warmBlurred"), "focused", row.get("refocused"), "next", row.get("outcome"),
              row.get("nextMs"), "focusedAfter", row.get("focusedAfter"), "third", row.get("third"), flush=True)
        print("    stuck", row.get("stuck"), row.get("closed"), "back", row.get("backMs"), "fourth", row.get("fourth"),
              row.get("fourthBlurred"), "final", row.get("finalFocus"), flush=True)
        print("   ", " ".join("%s@%.0f" % (n, t) for n, t in row.get("events", [])), flush=True)
    Path(args.out).write_text(json.dumps({"label": args.label, "rows": rows}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
