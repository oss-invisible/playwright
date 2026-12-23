"""The verdicts of the coherence bench for Linux, against the retail Firefox of Windows of the same round.

    python scripts/coherence_judge.py <folder of the artifacts>

The e2e of the coherence bench (tests/test_every_road_reads_one_value_e2e.py) writes its readings under invpw-evidence/coherence:
`retail-windows.json` by the Windows leg, `ours-linux-<seed>.json` by the Linux one. A missing file is red: nothing was compared.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from _coherence import verdicts  # noqa: E402


def judge(folder: Path) -> list:
    """The lines of the red; empty is green."""
    retail = sorted(folder.rglob("retail-windows.json"))
    ours = sorted(folder.rglob("ours-linux-*.json"))
    if not retail or not ours:
        return ["no comparison: %d readings of the retail of Windows, %d of ours on Linux under %s" % (len(retail), len(ours), folder)]
    reference = json.loads(retail[0].read_text(encoding="utf-8"))
    found = []
    for path in ours:
        found += ["%s: %s" % (path.stem, line) for line in verdicts(json.loads(path.read_text(encoding="utf-8")), reference)]
    return found


if __name__ == "__main__":
    lines = judge(Path(sys.argv[1]))
    print("\n".join(lines) or "Linux reads every value as the retail Firefox of Windows does, road by road")
    sys.exit(1 if lines else 0)
