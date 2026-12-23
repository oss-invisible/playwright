"""Writes tests/data/retail_canvas_text_windows.json from the evidence the Windows and Linux legs of the canvas text e2e keep
(invpw-evidence/canvas-text/canvas-text-{windows,linux}.json). Retail bytes come from the Windows evidence, the declared Linux pixels from
the difference between what ours read on Linux and those bytes.

    python scripts/canvas_text_reference.py canvas-text-windows.json canvas-text-linux.json --run <github run id>
"""
from __future__ import annotations

import argparse
import base64
import json
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "tests" / "data" / "retail_canvas_text_windows.json"


def build(windows: dict, linux: dict, run: str) -> dict:
    assert windows["os"] == "windows" and linux["os"] == "linux", "the first record is the Windows one, the second the Linux one"
    assert [windows[k] for k in ("width", "height", "lines")] == [linux[k] for k in ("width", "height", "lines")], "the two legs drew different things"
    retail, differs = {}, {}
    for name, _, _ in windows["lines"]:
        kept = base64.b64decode(windows["retail"][name])
        ours = base64.b64decode(linux["ours"][name])
        assert len(kept) == len(ours) == windows["width"] * windows["height"] * 4, name
        retail[name] = base64.b64encode(zlib.compress(kept, 9)).decode()
        differs[name] = [i // 4 for i in range(0, len(kept), 4) if kept[i:i + 4] != ours[i:i + 4]]
    return {"run": run, "retail_identity": windows["retail_identity"], "width": windows["width"], "height": windows["height"],
            "lines": windows["lines"], "retail": retail, "linux_differs": differs}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("windows")
    p.add_argument("linux")
    p.add_argument("--run", required=True)
    a = p.parse_args()
    record = build(*(json.loads(Path(f).read_text(encoding="utf-8")) for f in (a.windows, a.linux)), run=a.run)
    OUT.write_text(json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({n: len(v) for n, v in record["linux_differs"].items()})


if __name__ == "__main__":
    main()
