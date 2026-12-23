"""The verdicts of the coherence bench for Linux, against the retail Firefox of Windows of the same round.

    python scripts/coherence_judge.py <folder of the artifacts>

The e2e of the coherence bench (tests/test_every_road_reads_one_value_e2e.py) writes its readings under invpw-evidence/coherence:
`retail-windows.json` by the Windows leg, `ours-linux-<seed>.json` by the Linux one. A missing file is red: nothing was compared.
Where a re-run left the same file twice, the one of the last attempt is judged.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from _coherence import SEEDS, unread, verdicts  # noqa: E402


def _attempt(path: Path) -> int:
    """The attempt of the run in the name of the artifact the file came in (0 for a file that is in none)."""
    for part in path.parts:
        match = re.match(r"invpw-evidence-(?:linux|windows)-\d+-\d+-(\d+)", part)
        if match:
            return int(match.group(1))
    return 0


def _latest(folder: Path, name: str):
    """The reading ``name`` of the last attempt, or None."""
    found = sorted(folder.rglob(name), key=_attempt)
    return found[-1] if found else None


def judge(folder: Path) -> list:
    """The lines of the red; empty is green."""
    wanted = ["retail-windows.json"] + ["ours-linux-%d.json" % seed for seed, _ in SEEDS]
    paths = {name: _latest(folder, name) for name in wanted}
    missing = [name for name, path in paths.items() if path is None]
    if missing:
        return ["no comparison, missing under %s: %s" % (folder, ", ".join(missing))]
    reads = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in paths.items()}
    reference = reads.pop("retail-windows.json")
    found = []
    for name, mine in reads.items():
        stem = name[:-len(".json")]
        found += ["%s: not read: %s in %s" % (stem, what, road) for road, what in unread(mine)]
        found += ["%s: %s" % (stem, line) for line in verdicts(mine, reference)]
    found += ["retail-windows: not read: %s in %s" % (what, road) for road, what in unread(reference)]
    return found


if __name__ == "__main__":
    lines = judge(Path(sys.argv[1]))
    print("\n".join(lines) or "Linux reads every value as the retail Firefox of Windows does, road by road")
    sys.exit(1 if lines else 0)
