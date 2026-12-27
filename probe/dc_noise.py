"""Two copies of the same browser through the comparison of the data channel test (``_compare``: race case counted by rounds): retail against retail and ours
against ours must stay green; ours against retail is judged by the same function.

    python probe/dc_noise.py --out FILE [--pairs 2]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import test_a_data_channel_closes_as_on_retail_e2e as case  # noqa: E402
from _fission_frames import Sites  # noqa: E402
from _retail_reference import retail_executable  # noqa: E402


def summary(record: dict) -> str:
    return ", ".join("%s %d channels in %d rounds" % (entry["said"]["stateOfMineAfterClose"], entry["channels"], entry["rounds"]) for entry in record["ten"][case.RACE])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--pairs", type=int, default=2)
    args = parser.parse_args()
    executable = retail_executable()
    records, reds, judged = {}, [], 0
    with Sites() as sites:
        sites.route("A", "/page", case.PAGE.replace("__ROUNDS__", json.dumps(case.ROUNDS)))
        url = sites.url("A", "/page")
        for pair in range(args.pairs):
            for arm in ("retail", "ours"):
                for copy in (1, 2):
                    started = time.time()
                    record = case._retail(executable, url) if arm == "retail" else case._ours(os.environ["INVPW_BINARY_PATH"], url)
                    records["%s %d.%d" % (arm, pair, copy)] = record
                    Path(args.out).write_text(json.dumps(records), encoding="utf-8")
                    print(arm, pair, copy, round(time.time() - started, 1), "s |", summary(record) if "failed" not in record else record, flush=True)
                    if arm == "retail":
                        case._control(record)
            one = {name: records["%s %d.%s" % (name[0], pair, name[1])] for name in (("retail", "1"), ("retail", "2"), ("ours", "1"), ("ours", "2"))}
            for name, ours, retail in (("retail against retail", one["retail", "2"], one["retail", "1"]), ("ours against ours", one["ours", "2"], one["ours", "1"]),
                                       ("ours against retail", one["ours", "1"], one["retail", "1"])):
                judged += 1
                try:
                    case._compare(ours, retail)
                    print("GREEN", pair, name, flush=True)
                except AssertionError as error:
                    reds.append("%d %s" % (pair, name))
                    print("RED", pair, name, str(error)[:600], flush=True)
    print("judged %d, red %d %s" % (judged, len(reds), reds))
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main())
