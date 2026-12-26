"""Study only (branch probe/80-dc-close, never merged): the sub-test "many channels, datachannel" of webrtc/RTCDataChannel-close,
alone and many times, on three sides of one machine, alternated: retail; "ours", the published engine as the product starts it;
"naked", the published engine started as retail is, with no seal and no declaration of the product."""
import argparse
import collections
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "wpt_bank"))
import run as bank  # noqa: E402  the runner of the web tests: its sides, its server, its pass

PAGE = "/webrtc/RTCDataChannel-close.html"
LOOP = "/webrtc/_probe_dc_loop.html"
NAME = "Close peerconnection causes close event and error on many channels, datachannel"
SIDES = ["retail", "ours", "naked"]


@contextlib.contextmanager
def naked(trust_model: Path, dpr: float):
    with bank.Retail(os.environ["PROBE_FF"], dpr, trust_model) as session:
        yield session.go


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--blocks", type=int, default=6)
    parser.add_argument("--pages", type=int, default=40, help="loads of the page of the suite per side and block")
    parser.add_argument("--loops", type=int, default=8, help="loads of each variant of the loop page per side and block")
    parser.add_argument("--iterations", type=int, default=20)
    args = parser.parse_args()
    bank.SIDES["naked"] = naked
    args.out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-dc-"))
    reports = work / "reports"
    reports.mkdir()
    trust_model = work / "trust"
    bank.cells.prepare_trust_model(bank.retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    shutil.copyfile(HERE / "loop.html", args.wpt / "webrtc" / "_probe_dc_loop.html")
    pages = [{"url": PAGE, "timeout": "long"}] * args.pages
    pages += [{"url": f"{LOOP}?v={variant}&n={args.iterations}", "timeout": "long"} for _ in range(args.loops) for variant in "012"]
    count, patterns = collections.Counter(), collections.Counter()
    with bank.server(args.wpt.resolve(), args.venv, reports, args.out / "server.log"), open(args.out / f"results-{args.shard}.jsonl", "w", encoding="utf-8") as results:
        for block in range(args.blocks):
            for turn in range(len(SIDES)):
                side = SIDES[(args.shard + block + turn) % len(SIDES)]

                def record(url, seconds, report, outcome, side=side, block=block):
                    results.write(json.dumps({"side": side, "block": block, "url": url, "seconds": round(seconds, 2), "report": report, "outcome": outcome}) + "\n")
                    results.flush()
                    match = re.search(r"\?v=(\d)", url)
                    kind = f"loop-v{match.group(1)}" if match else "suite-page"
                    if report is None:
                        count[side, kind, "no-report"] += 1
                        patterns[side, kind, str(outcome)[:160]] += 1
                        return
                    if not count[side, kind, "loads"]:  # the first report of each side and page, whole: a broken page is seen at once
                        print(f"FIRST {side} {kind} harness={report['harness']} rows={report['tests'][:3]}".encode("ascii", "backslashreplace").decode()[:900], flush=True)
                    count[side, kind, "loads"] += 1
                    for name, status, message in report["tests"]:
                        if kind == "suite-page" and name != NAME:
                            continue
                        count[side, kind, "total"] += 1
                        if status != 0:
                            count[side, kind, "fail"] += 1
                            patterns[side, kind, message[:200]] += 1

                try:
                    bank.one_pass(side, list(pages), trust_model, 1.0, reports, record, {})
                except Exception as failure:  # noqa: BLE001  one side that does not start must not take the others with it
                    print(f"SIDE-FAILED {side} block {block}: {type(failure).__name__}: {str(failure)[:600]}", flush=True)
                    count[side, "start", "fail"] += 1
            for side in SIDES:
                for kind in ("suite-page", "loop-v0", "loop-v1", "loop-v2"):
                    print(f"SUMMARY shard={args.shard} after-block={block} {side} {kind} fail={count[side, kind, 'fail']} total={count[side, kind, 'total']} no-report={count[side, kind, 'no-report']}", flush=True)
    for (side, kind, message), number in patterns.most_common(60):
        print(f"PATTERN shard={args.shard} {side} {kind} x{number} {message}".encode("ascii", "backslashreplace").decode(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
