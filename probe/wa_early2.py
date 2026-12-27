"""Retail Firefox 162.0.2 on Windows: abort() of a WebAuthn request before its dialog, when it is NOT the first request of the session.

One browser per measurement: a first request is left to its dialog and aborted, then the measured one is aborted
MS after it is made, a new request follows in the same task, and another one 4 s later.

    python probe/wa_early2.py --label NAME --out FILE [--sessions 16]
"""
from __future__ import annotations

import argparse
import json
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
  return {kind, ms, focused, warmBlurred, refocused, blurredBefore, outcome, nextMs, focusedAfter, third: thirdOut, events};
}
(async () => {
  const record = {ua: navigator.userAgent, rows: [await early("%KIND%", %MS%)]};
  await fetch("/record", {method: "POST", body: JSON.stringify(record)});
})();
</script>"""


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
        server = base.serve(box, 1)
        try:
            with retail.RetailSession(retail.retail_executable(), 1.0, reads_focus=True) as session:
                retail.RetailDriver(session).goto("http://localhost:%d/" % server.server_address[1])
                deadline = time.time() + 60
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
        print("   ", " ".join("%s@%.0f" % (n, t) for n, t in row.get("events", [])), flush=True)
    Path(args.out).write_text(json.dumps({"label": args.label, "rows": rows}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
