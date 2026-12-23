"""F183: does the flipped reading come from the page reading before the worker's implicit commit ran?

The same page and bare profile as f183_no_automation, twice: the worker posts "drawn" from the handler that drew, and
from a timer of its own (by then the commit queued by the draw has run). Only the worker's post differs between the two.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import f183_no_automation as base  # noqa: E402
import f183_segments  # noqa: E402

DIRECT = '  postMessage("drawn");\n};'
LATE = '  setTimeout(() => postMessage("drawn"), 0);\n};'


def main() -> int:
    page = base.PAGE
    assert page.count(DIRECT) == 1, "page changed: the worker's post"
    server = ThreadingHTTPServer(("127.0.0.1", 0), base.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    arms = {"retail": base._retail_reference.retail_executable(), "ours-bare": os.environ["INVPW_BINARY_PATH"]}
    out, failed = {}, []
    for post, text in (("direct", page), ("late", page.replace(DIRECT, LATE))):
        base.PAGE = text
        for name, binary in arms.items():
            key = "%s %s" % (name, post)
            try:
                launches = [base.one_launch(binary, url, base.bare_profile) for _ in range(base.LAUNCHES)]
            except Exception as error:  # the other arms are still measured; the job ends red
                failed.append(key)
                print("%s: FAILED %r" % (key, error), flush=True)
                continue
            flat = [value for launch in launches for value in launch["results"]]
            print("%s: %d readings %s, per launch flipped %s" % (
                key, len(flat), {value: flat.count(value) for value in sorted(set(flat))},
                [launch["results"].count("flipped") for launch in launches]), flush=True)
            out[key] = launches
    if "retail direct" in out and "ours-bare direct" in out:
        flipped = {name: [v for launch in out[name + " direct"] for v in launch["results"]] for name in arms}
        (a, n), (b, m) = ((flipped[name].count("flipped"), len(flipped[name])) for name in ("ours-bare", "retail"))
        print("direct post, flipped: ours-bare %d of %d, retail %d of %d, Fisher p = %.3g" % (a, n, b, m, f183_segments.fisher(a, n, b, m)), flush=True)
    server.shutdown()
    Path(os.environ.get("F125_EVIDENCE", "f183-late-post.json")).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
