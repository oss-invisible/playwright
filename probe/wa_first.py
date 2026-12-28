"""How long the cancel of a WebAuthn request takes before its dialog is up, when it is the first request of a browser session on a machine that
has already shown the dialog. Retail Firefox 162.0.2.

One warm-up on the machine (a browser session, a request left to its dialog, abort()), then one browser session per measurement: the first
request of the session is aborted MS after it is made and a new request follows in the same task, which ends with UnknownError when the cancel
is over. The same is done a second time in the same session, as the control. No input is sent to the desktop.

    python probe/wa_first.py --out FILE [--sessions 16]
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

import wa_focus as base  # noqa: E402

PAGE = base.PAGE[: base.PAGE.index("async function run(c)")] + r"""
async function run(c) {
  if (c.warm) {
    const one = new AbortController();
    const t0 = now(); let lost = null;
    const p = request("create-default", one.signal).then(() => "resolved", (e) => e.name);
    while (now() - t0 < 6000) { if (lost === null && !document.hasFocus()) lost = now() - t0; await after(25); }
    one.abort();
    return {outcome: await p, lost};
  }
  const one = new AbortController(), two = new AbortController();
  let done = null, at = 0, first = null;
  const p1 = request(c.shape, one.signal).then(() => { first = "resolved"; }, (e) => { first = e.name; });
  await after(c.ms);
  const blurredBefore = !document.hasFocus();
  const a0 = now(); one.abort();
  const p2 = request(c.shape, two.signal).then(() => { done = "resolved"; at = now(); }, (e) => { done = e.name; at = now(); });
  await Promise.race([p2, after(3000)]);
  const outcome = done || "pending", secondMs = done ? Math.round((at - a0) * 10) / 10 : null;
  two.abort(); await p2; await p1;
  return {blurredBefore, first, outcome, secondMs};
}
(async () => {
  for (;;) {
    const c = await (await fetch("/next", {cache: "no-store"})).json();
    if (!c) break;
    let row;
    try { row = await run(c); } catch (e) { row = {error: e.name + ": " + e.message}; }
    await fetch("/result", {method: "POST", body: JSON.stringify(row)});
  }
})();
</script>"""


def session(retail, executable, url: str, box, cases: list) -> list:
    box.loaded.clear()
    rows = []
    with retail.RetailSession(executable, 1.0, reads_focus=True) as browser:
        retail.RetailDriver(browser).goto(url)
        if not box.loaded.wait(90):
            raise RuntimeError("the page did not load")
        time.sleep(2)
        for case in cases:
            box.cases.put(case)
            row = box.results.get(timeout=90)
            row.update(case, dialogSeen=base.desktop()[1])
            rows.append(row)
            time.sleep(4)
        box.cases.put(None)
    time.sleep(2)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--sessions", type=int, default=16)
    args = parser.parse_args()
    base.PAGE = PAGE
    box = base.Box()
    server = base.serve(box)
    url = "http://localhost:%d/" % server.server_address[1]
    import _retail_reference as retail

    executable = retail.retail_executable()
    rows = [dict(session(retail, executable, url, box, [{"warm": True}])[0], session=-1)]
    print("WARM", rows[0], flush=True)
    for i in range(args.sessions):
        ms = (20, 70)[i % 2]
        shape = ("create-default", "get-default")[(i // 2) % 2]
        for place, row in enumerate(session(retail, executable, url, box, [{"ms": ms, "shape": shape}] * 2)):
            row.update(session=i, place=place)
            rows.append(row)
            print("CASE session=%d place=%d" % (i, place), shape, "abortAt=%d" % ms, "cancelMs=%s" % row.get("secondMs"),
                  "outcome=%s" % row.get("outcome"), "first=%s" % row.get("first"), "blurredBefore=%s" % row.get("blurredBefore"),
                  row.get("error", ""), flush=True)
    server.shutdown()
    Path(args.out).write_text(json.dumps({"rows": rows}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
