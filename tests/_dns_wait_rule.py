"""What ours may read where retail does not always read the same: the rule of the DNS phase of a connection, over several readings of each side.

A reading is ``(looked up, waiting)``: of the requests of one new name, how many read a DNS phase of a lookup and how many a wait between it and ``connectStart``.
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable, List, Sequence, Set, Tuple

Outcome = Tuple[int, int]

#: Readings of each side in one run, each of a new name.
READINGS = 5

#: The outcomes retail Firefox 159 gave in the study of 12 requests of a new name, and how often (workflow e2e-cells, branch probe/79-dns-wait, runs 51735928518 to 51736001543, 25 December 2026).
#: Windows: the one (6, 0) is run 51735982652.
STUDIED = {
    "linux": {(12, 6): 90},
    "win32": {(12, 6): 239, (6, 0): 1},
}


def _modes(outcomes: Sequence[Outcome]) -> Set[Outcome]:
    counted = Counter(outcomes)
    return {outcome for outcome, times in counted.items() if times == max(counted.values())}


def problems(ours: Sequence[Outcome], retail: Sequence[Outcome], studied: Iterable[Outcome]) -> List[str]:
    """Why the readings of ours are not the ones of retail: the most frequent outcome differs, or a reading of ours is one retail never gave, in this run or in the study."""
    found = []
    if _modes(ours) != _modes(retail):
        found.append("the most frequent outcome differs: ours %s, retail %s" % (sorted(_modes(ours)), sorted(_modes(retail))))
    unseen = sorted(set(ours) - set(retail) - set(studied))
    if unseen:
        found.append("ours read %s, which retail gave neither in this run nor in the study" % unseen)
    return found
