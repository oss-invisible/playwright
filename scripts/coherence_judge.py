"""The verdicts of the coherence bench for Linux, against the retail Firefox of Windows of the same round.

    python scripts/coherence_judge.py <folder of the artifacts> [--all-values]

`--all-values` judges the seeds of the blocks (SEEDS_OF_ALL_VALUES) in place of the three of every round.

The e2e of the coherence bench (tests/test_every_road_reads_one_value_e2e.py) writes its readings under invpw-evidence/coherence:
`retail-windows-<seed>.json` (the retail at the scale of that seed) by the Windows leg, `ours-linux-<seed>.json` by the Linux one, with
`expected-linux-<seed>.json` beside it (what its engine is declared to read unlike the retail). A missing file is red: nothing was compared.
stock-test: tests/test_every_road_reads_one_value_e2e.py::test_every_road_reads_one_value_as_the_retail_does
Where a re-run left the same file twice, the one of the last attempt is judged.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from _coherence import SEEDS, SEEDS_OF_ALL_VALUES, unread, verdicts  # noqa: E402


def _attempt(path: Path) -> int:
    """The attempt of the run in the name of the artifact the file came in (0 for a file that is in none)."""
    for part in path.parts:
        # the parts of the e2e (invpw-evidence-<os>-<part>-<run>-<attempt>) and the parts of a row (invpw-evidence-rows-<os>-<row>-<part>-<run>-<attempt>)
        match = re.match(r"invpw-evidence-(?:rows-)?(?:linux|windows)-(?:[\w.]+-)?\d+-\d+-(\d+)", part)
        if match:
            return int(match.group(1))
    return 0


def _latest(folder: Path, name: str):
    """The reading ``name`` of the last attempt, or None."""
    found = sorted(folder.rglob(name), key=_attempt)
    return found[-1] if found else None


def judge(folder: Path, seeds: tuple = SEEDS) -> list:
    """The lines of the red; empty is green."""
    wanted = [name % seed for seed, _ in seeds for name in ("retail-windows-%d.json", "ours-linux-%d.json", "expected-linux-%d.json")]
    paths = {name: _latest(folder, name) for name in wanted}
    missing = [name for name, path in paths.items() if path is None]
    if missing:
        return ["no comparison, missing under %s: %s" % (folder, ", ".join(missing))]
    reads = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in paths.items()}
    found = []
    for seed, _ in seeds:
        stem, ref_stem = "ours-linux-%d" % seed, "retail-windows-%d" % seed
        mine, reference = reads[stem + ".json"], reads[ref_stem + ".json"]
        found += ["%s: not read: %s in %s" % (stem, what, road) for road, what in unread(mine)]
        found += ["%s: %s" % (stem, line) for line in verdicts(mine, reference, reads["expected-linux-%d.json" % seed])]
        found += ["%s: not read: %s in %s" % (ref_stem, what, road) for road, what in unread(reference)]
    return found


if __name__ == "__main__":
    lines = judge(Path(sys.argv[1]), SEEDS_OF_ALL_VALUES if sys.argv[2:] == ["--all-values"] else SEEDS)
    print("\n".join(lines) or "Linux reads every value as the retail Firefox of Windows does, road by road")
    sys.exit(1 if lines else 0)
