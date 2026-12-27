"""What one machine reads of the start of a video: the names of the record a leg keeps and the reading of its visits, shared by the test that measures
(tests/test_the_start_of_a_video_e2e.py) and the judge of all the machines (scripts/ci_video_start_judge.py)."""
from __future__ import annotations

import statistics
from typing import Dict, List, Tuple

#: The name of the record a leg saves.
RECORD = "the-start-of-a-video.json"
#: ``GROUP`` consecutive visits are added before the median: the page's clock moves in steps of 1 ms and these times are a few steps long.
GROUP = 10
PHASES = ("parse", "loaded")
TIMES = ("metadata", "data")
BROWSERS = ("ours", "retail")
KEYS = tuple("%s_%s" % (phase, time_name) for phase in PHASES for time_name in TIMES)


def of_a_machine(visits: Dict[str, List[Dict[str, float]]]) -> Dict[str, Tuple[float, float]]:
    """What one machine reads: for each key, the milliseconds of a visit of ours and of retail."""
    def read(values: List[float]) -> float:
        return statistics.median(sum(values[at:at + GROUP]) for at in range(0, len(values) - GROUP + 1, GROUP)) / GROUP

    return {key: tuple(read([times[key] for times in visits[name]]) for name in BROWSERS) for key in KEYS}
