"""How much retail Firefox 162.0.2 varies against itself in the race case of the data channel test (ten channels, the connection closed right after the last
announcement: how many channels of the closing side still read "connecting"), session after session and machine after machine. Ours in the same job.

    python probe/dc_noise.py --out FILE [--retail 8] [--ours 4]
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


def connecting(record: dict) -> int:
    return sum(entry["channels"] for entry in record["ten"][case.RACE] if entry["said"]["stateOfMineAfterClose"] == "connecting")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--retail", type=int, default=8)
    parser.add_argument("--ours", type=int, default=4)
    args = parser.parse_args()
    executable = retail_executable() if args.retail else None
    rows = []
    with Sites() as sites:
        sites.route("A", "/page", case.PAGE.replace("__ROUNDS__", json.dumps(case.ROUNDS)))
        url = sites.url("A", "/page")
        for arm, times in (("retail", args.retail), ("ours", args.ours)):
            for i in range(times):
                started = time.time()
                try:
                    record = case._retail(executable, url) if arm == "retail" else case._ours(os.environ["INVPW_BINARY_PATH"], url)
                    row = {"arm": arm, "i": i, "connecting": connecting(record), "of": 10 * case.ROUNDS[case.RACE], "record": record}
                except Exception as error:  # noqa: BLE001 - the probe records it and goes on
                    row = {"arm": arm, "i": i, "error": "%s: %s" % (type(error).__name__, error)}
                row["seconds"] = round(time.time() - started, 1)
                rows.append(row)
                print(arm, i, row.get("connecting", row.get("error")), "of", row.get("of"), row["seconds"], "s", flush=True)
                Path(args.out).write_text(json.dumps(rows), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
