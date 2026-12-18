#!/usr/bin/env python3
"""The single entry of the fake web (ci-release-18): our engine and Playwright's own Firefox on the same offline pages,
same client, same job. Red when our engine does not idle where stock does, and red as a broken control when stock does not
do what tests/fakeweb/pages.json declares.

    python scripts/run_fakeweb.py --binary PATH [--profile p2|p4] [--patterns a,b] [--repetitions N] [--trace] [--out FILE]

Profile P2: one reused page loads hard pages (tests/fakeweb/sites.py, two origins on 127.0.0.1, every response finite);
red when our engine does not idle where stock does. Profile P4: a user journey of 17 steps over a small multi-page site
(tests/fakeweb/journey_site.py); stock Firefox runs first, then our engine, and the verdict compares every step field by
field (ok, url, title, marker, cookies, history length, open pages, idle, the step's own values). --repetitions is the
number of walks (P4: default 1). The stock client drives both. Each leg of P4 keeps, per round, the evidence of who starts a navigation: the
client's driver log and the engine's navigation log (`profile_p4.CLIENT_LOG`, `NAVIGATION_LOG`), beside --out or under --moz-log-dir.
A step declared idle on which stock lost its networkidle event (judged by profile_p4.judge, the function the report reader calls too) is
printed as `stock lost its networkidle event` and is not red; ours is compared with the declared state in every round.

A P2 load has no time of its own: it is decided by what the client hears and what the fake server saw (profile_p2.navigate), and its only time
is the hang guard (profile_p2.HANG_GUARD_MS). A load is idle when the client reports networkidle. A stock cell that does not idle is, by
pages.json `stock_firefox_may_lose` (a request the page itself aborts, which stock may never report the end of), stock unsettled when
the only request open is one that entry names, the server saw the browser close its connection and the client heard the end of every other
request the server closed: not red, and ours is then judged against the outcome the page declares. A load that is neither is hung (the guard
was reached, or a wait failed), and red: a stock cell that hung is a broken control, one of ours is a fail, each with what the client heard and
the server saw. The report keeps `stock_unsettled`, `platform` and the `stock_unsettled_rate` per pattern, so the rate per platform can be
followed across runs from the artifacts.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from fakeweb import journey_site, profile_p2, profile_p4, sites  # noqa: E402

# The patterns that took a routed, reused page to `networkidle` never: a request whose end the page never gets.
HARD = ["leaving_beacons_subframe", "leaving_beacons", "cancel_among_beacons"]


def step_evidence(keys, steps, client_log, site_records):
    """For each (round, step) of `keys`: the step's record with its moments (`m_*`, time.perf_counter() of this process) and what
    the client counted in flight, then what the client heard and what the site saw between the start of the step and the end of
    its idle wait. Kept for a step that differs or whose control broke, so the report says where an open request stopped: never sent,
    never answered, or answered and never heard. Never compared."""
    out = []
    for rec in steps:
        if (rec["round"], rec["n"]) not in keys or not all(isinstance(rec.get(k), (int, float)) for k in ("m_step_start", "m_idle_end")):
            continue
        lo, hi = rec["m_step_start"], rec["m_idle_end"]
        def within(e, *, lo=lo, hi=hi):
            return any(isinstance(v, (int, float)) and lo <= v <= hi for k, v in e.items() if k.startswith("m"))
        out.append({"round": rec["round"], "n": rec["n"], "step": {k: v for k, v in rec.items() if k.startswith(("m_", "t_", "in_flight"))},
                    "client": [e for e in client_log if within(e)], "site": [e for e in site_records if within(e)]})
    return out


def run_p4(args, sync_playwright, not_idle_steps):
    rounds = args.repetitions or 1
    kw = {"trace": args.trace}
    logs = {"stock": ([], []), "candidate": ([], [])}       # (client_log, step_log) of each browser, for the evidence of a red
    # and the same engine input log for both legs (profile_p4.INPUT_LOG), side by side under --moz-log-dir
    evidence_dir = args.moz_log_dir or (str(pathlib.Path(args.out).with_suffix("")) + "-evidence" if args.out else None)
    origin_a, origin_o, stop = journey_site.start((0, 0))
    try:     # stock first, then ours: the same invocation, one browser at a time
        stock = [] if args.no_stock else profile_p4.run_on_stock(
            sync_playwright, origin_a, origin_o, rounds, client_log=logs["stock"][0], step_log=logs["stock"][1],
            moz_log_dir=args.moz_log_dir, evidence_dir=evidence_dir, **kw)
        candidate = profile_p4.run_on_candidate(
            sync_playwright, args.binary, origin_a, origin_o, rounds, client_log=logs["candidate"][0], step_log=logs["candidate"][1],
            moz_log_dir=args.moz_log_dir, evidence_dir=evidence_dir, **kw)
    finally:
        stop()
        if evidence_dir:
            for side in logs:
                if os.path.isdir(os.path.join(evidence_dir, side)):
                    profile_p4.split_by_round(os.path.join(evidence_dir, side), logs[side][1])
            print("evidence of who starts each navigation (client and engine logs, one file per round): %s" % evidence_dir)
    if args.no_stock:       # stock is what pages.json says it is
        stock = profile_p4.synthesize_stock(candidate, not_idle_steps)
    return finish_p4(args, rounds, candidate, stock, logs, list(stop.state.records), not_idle_steps)


def finish_p4(args, rounds, candidate, stock, logs, site_records, not_idle_steps, quiet_s=None):
    """The verdict of a P4 run (`profile_p4.judge`, the one the report reader calls too), the report written to --out, the lines
    printed, and the exit code: 1 on a fail, a broken control or an engine not as declared. The evidence of the steps that need it is
    kept first and then judged (a lost networkidle event of stock is proven by it). `quiet_s`: how long the stock client waits for
    networkidle, default read from the installed client."""
    if quiet_s is None:
        quiet_s = profile_p4.read_stock_idle_quiet_s()
    first = profile_p4.judge(candidate, stock, not_idle_steps)
    keys = {(r, n) for r, n, *_ in first["fails"] + first["broken_control"] + first["ours_off_declared"]}
    evidence = {side: step_evidence(keys, logs[side][1], logs[side][0], site_records) for side in logs} if keys else None
    result = profile_p4.judge(candidate, stock, not_idle_steps, evidence, quiet_s)
    fails, broken, off, lost = result["fails"], result["broken_control"], result["ours_off_declared"], result["stock_lost_idle"]
    report = {"profile": "p4", "rounds": rounds, "candidate": candidate, "stock": stock, "not_idle_steps": list(not_idle_steps),
              "stock_idle_quiet_s": quiet_s, "fails": fails, "broken_control": broken, "ours_off_declared": off,
              "stock_lost_idle": lost, "stock_lost_idle_count": len(lost)}
    if evidence:
        report["evidence"] = evidence
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("%-5s %-42s %-6s %-6s %s" % ("step", "name", "stock", "ours", "idle (stock/ours)"))
    stock_by = {(s["round"], s["n"]): s for s in stock}
    lost_keys = {(row["round"], row["n"]) for row in lost}
    for c in candidate:
        s = stock_by.get((c["round"], c["n"]), {})
        key = (c["round"], c["n"])
        diff = [f for r, n, f, _a, _b in fails if (r, n) == key]
        print("%-5s %-42s %-6s %-6s %s/%s%s%s" % (
            "%d.%d" % key, c["name"][:42], "ok" if s.get("ok") else "FAIL", "ok" if c["ok"] else "FAIL",
            profile_p4.outcome_word(s), profile_p4.outcome_word(c),
            ("   DIFF: " + ",".join(diff)) if diff else "", "   STOCK LOST NETWORKIDLE" if key in lost_keys else ""))
    for r, n, field, want, got in fails:
        print("FAIL  round %d step %d %s: stock=%r candidate=%r" % (r, n, field, want, got))
    for r, n, declared, got in off:
        print("FAIL  round %d step %d idle: declared=%r ours=%r" % (r, n, declared, got))
    for r, n, field, err in broken:
        print("BROKEN CONTROL  stock step %d round %d (%s): %s" % (n, r, field, err))
    for row in lost:
        print(profile_p4.lost_line(row))
    print("steps: %d, fails: %d, ours not as declared: %d, broken controls: %d, stock lost its networkidle event: %d" % (
        len(candidate), len(fails), len(off), len(broken), len(lost)))
    return 1 if (fails or broken or off) else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", required=True)
    ap.add_argument("--profile", default="p2", choices=["p2", "p4"])
    ap.add_argument("--patterns", default=",".join(HARD), help="comma separated; 'all' for every page")
    ap.add_argument("--repetitions", type=int, default=None, help="p2: loads per page (default 10); p4: walks (default 1)")
    ap.add_argument("--no-stock", action="store_true", help="candidate only (the verdict then reads pages.json alone)")
    ap.add_argument("--trace", action="store_true",
                    help="p4: keep per step the request events the client reported and the hits the server saw (report only)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--moz-log-dir", default=None,
                    help="p4: the engine's input log of BOTH legs (profile_p4.INPUT_LOG) is added to the evidence of who starts each navigation, which then goes "
                         "to DIR/stock/ and DIR/candidate/, one file per process and round; without it the evidence goes beside --out (<out>-evidence/)")
    args = ap.parse_args(argv)

    import importlib

    sync_playwright = importlib.import_module("playwright.sync_api").sync_playwright   # the stock client, by name

    pages = json.loads((ROOT / "tests" / "fakeweb" / "pages.json").read_text(encoding="utf-8"))
    declared = pages["stock_firefox"]
    if args.profile == "p4":
        return run_p4(args, sync_playwright, pages["journey_p4"]["not_idle_steps"])
    if args.repetitions is None:
        args.repetitions = 10
    patterns = [p for p in sites.PATTERNS if p != "quiet"] if args.patterns == "all" else args.patterns.split(",")
    unknown = [p for p in patterns if p not in sites.PATTERNS]
    if unknown:
        ap.error("unknown patterns: %s" % unknown)

    may_lose = pages.get("stock_firefox_may_lose", {})
    origin_a, _origin_o, stop = sites.start((0, 0))
    try:
        kw = {"may_lose": may_lose, "state": stop.state}
        # stock first, then ours: one browser at a time, the same invocation (ci-release-18)
        stock = [] if args.no_stock else profile_p2.run_on_stock(sync_playwright, origin_a, patterns, args.repetitions, **kw)
        candidate = profile_p2.run_on_candidate(sync_playwright, args.binary, origin_a, patterns, args.repetitions, **kw)
    finally:
        stop()

    if args.no_stock:       # stock is what pages.json says it is
        stock = [dict(c, idle=declared.get(c["pattern"], "idle") == "idle", hung=None) for c in candidate]
    fails, broken, unsettled = profile_p2.verdict(candidate, stock, declared, may_lose)
    return finish_p2(args, patterns, candidate, stock, fails, broken, unsettled, may_lose)


def finish_p2(args, patterns, candidate, stock, fails, broken, unsettled, may_lose):
    """The report of a P2 run (written to --out), the lines printed, and the exit code: 1 on a fail or a broken control, never on unsettled alone."""
    by_key = {(c["round"], c["pattern"], c["canary"], c["after"]): c for c in stock}
    unsettled_cells = [{"round": key[0], "pattern": key[1], "in_flight": [r.get("url") for r in by_key[key].get("in_flight") or []]}
                       for key, _err in unsettled]
    rate = {pattern: {"unsettled": sum(1 for u in unsettled_cells if u["pattern"] == pattern),
                      "rounds": sum(1 for c in stock if c["pattern"] == pattern and not c["canary"])}
            for pattern in may_lose}
    report = {"profile": args.profile, "patterns": patterns, "repetitions": args.repetitions, "platform": sys.platform,
              "candidate": candidate, "stock": stock, "fails": fails, "broken_control": broken,
              "stock_unsettled": unsettled_cells, "stock_unsettled_rate": rate}
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")

    def hung_lines(cells, key):
        """The lines after the first of the message of a cell that hung, indented under its row: what the client heard and the site saw."""
        cell = next((c for c in cells if (c["round"], c["pattern"], c["canary"], c["after"]) == key), None)
        return ["    " + line for line in (cell.get("hung") or "").splitlines()[1:]] if cell else []

    for key, err in fails:
        print("FAIL  round %d  %s%s: %s" % (key[0], key[1], " (canary after %s)" % key[3] if key[2] else "", err))
        for line in hung_lines(candidate, key):
            print(line)
    for key, err in broken:
        print("BROKEN CONTROL  stock did not idle on %s round %d: %s" % (key[1], key[0], err))
        for line in hung_lines(stock, key):
            print(line)
    for cell in unsettled_cells:
        print("STOCK UNSETTLED  %s round %d: %s (pages.json stock_firefox_may_lose)" % (cell["pattern"], cell["round"], ", ".join(map(str, cell["in_flight"]))))
    print("cells: %d, fails: %d, broken controls: %d, stock unsettled: %d" % (len(candidate), len(fails), len(broken), len(unsettled_cells)))
    return 1 if (fails or broken) else 0


if __name__ == "__main__":
    sys.exit(main())
