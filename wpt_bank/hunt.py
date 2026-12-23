"""Temporary probe (never merged): pages with a worker, loaded again and again on ours and on retail. Where a load posts no report, say
where it stopped: the requests of the page, the worker objects and their messages, the worker's own answer, the threads of the browser."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import run  # first: it puts tests/ and this folder on the path
import collect
import folders

TARGETS = [
    "/html/canvas/offscreen/text/2d.text.drawing.style.reset.fontKerning.none.worker.html",
]
SPY = """
(() => {
  const log = []; window.__invpw = log;
  const at = (what) => { log.push([Math.round(performance.now()), what]); console.log("INVPW " + Math.round(performance.now()) + " " + what); };
  const Real = window.Worker; if (!Real) return;
  window.Worker = class extends Real {
    constructor(url, options) {
      at("new Worker " + url); super(url, options);
      this.addEventListener("message", (e) => at("message from worker " + String(JSON.stringify(e.data)).slice(0, 120)));
      this.addEventListener("error", (e) => at("worker error " + e.message));
    }
    postMessage(data, ...rest) { at("postMessage to worker " + String(JSON.stringify(data)).slice(0, 120)); return super.postMessage(data, ...rest); }
    terminate() { at("terminate"); return super.terminate(); }
  };
  addEventListener("load", () => at("page load"));
})();
"""


def threads() -> str:
    """The threads of the browser processes on Linux: state, processor, where they wait."""
    if os.name == "nt":
        return ""
    out = subprocess.run("ps -eLo pid,tid,stat,pcpu,wchan:32,comm,args --cols 220 | grep -i -E 'firefox|Isolated|Web Content|DOM ' | grep -v grep", shell=True, capture_output=True, text=True).stdout
    return "\n".join(line[:200] for line in out.splitlines() if "-contentproc" in line)[:60000]


def stacks() -> str:
    """The native stacks of every thread of the content processes on Linux (frames of libxul may be bare addresses)."""
    if os.name == "nt":
        return ""
    pids = subprocess.run("pgrep -f -- '-contentproc.*-isForBrowser'", shell=True, capture_output=True, text=True).stdout.split()
    found = []
    for pid in pids[:6]:
        try:
            out = subprocess.run(["sudo", "gdb", "-batch", "-nx", "-p", pid, "-ex", "thread apply all bt 16"], capture_output=True, text=True, errors="replace", timeout=60).stdout
        except subprocess.TimeoutExpired:
            out = "gdb did not finish in 60 s"
        found.append(f"=== process {pid}\n{out[:40000]}")
    return "\n".join(found)


async def ask(awaitable, seconds: float = 10):
    try:
        return await asyncio.wait_for(awaitable, seconds)
    except asyncio.TimeoutError:
        return f"NO ANSWER in {seconds:.0f} s"
    except Exception as failure:  # noqa: BLE001  what the browser says is the reading
        return f"{type(failure).__name__}: {str(failure)[:300]}"


async def diagnose(page, requests: list, log_dir: Path) -> dict:
    found = {"requests": requests[-200:], "threads": threads(), "stacks": stacks()}
    found["page"] = await ask(page.evaluate(
        "() => ({ready: document.readyState, spy: (window.__invpw || []).slice(-40),"
        " tests: typeof tests === 'object' && tests.tests ? tests.tests.map(t => [t.name, t.phase, t.status]).slice(0, 12) : null,"
        " harness: typeof tests === 'object' ? tests.phase : null,"
        " resources: performance.getEntriesByType('resource').map(r => [r.name, Math.round(r.duration)]).slice(-20)})"))
    workers = []
    for worker in page.workers:
        workers.append({"url": worker.url, "answer": await ask(worker.evaluate(
            "() => ({at: Math.round(performance.now()), tests: typeof tests === 'object' && tests.tests ? tests.tests.map(t => [t.name, t.phase, t.status]).slice(0, 8) : null})"))})
    found["workers"] = workers
    found["url"] = page.url
    other = await ask(page.context.new_page())
    found["another_page"] = other if isinstance(other, str) else await ask(other.evaluate("() => 1"))
    found["threads_after"] = threads()
    found["stacks_after"] = stacks()
    log = []
    for path in sorted(log_dir.glob("moz*")):
        log += [f"{path.name}: {line}"[:300] for line in path.read_text(errors="replace").splitlines()[-400:]]
    found["moz_log"] = log[-2400:]
    return found


async def ours_block(urls: list, trust_model: Path, results, deadline: float, engine_name: str) -> None:
    from invisible_playwright.async_api import InvisiblePlaywright

    profile = Path(tempfile.mkdtemp(prefix="invpw-hunt-"))
    log_dir = Path(tempfile.mkdtemp(prefix="invpw-mozlog-"))
    os.environ["MOZ_LOG"] = "timestamp,sync,rotate:8,WorkerPrivate:5,WorkerThread:5,WorkerRunnable:5,WorkerScope:5,WorkerEventTarget:4,RemoteWorkerChild:5,ScriptLoader:4"
    os.environ["MOZ_LOG_FILE"] = str(log_dir / "moz.log")
    run.cells.copy_trust_model(trust_model, profile)
    async with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, humanize=False, show_cursor=False, profile_dir=profile, timezone=run.ZONE, locale=run.LANGUAGE) as context:
        await context.add_init_script(SPY)
        previous = context.pages[0] if context.pages else await context.new_page()
        for url in urls:
            if time.monotonic() > deadline:
                return
            await context.clear_cookies()
            page = await context.new_page()
            await previous.close()
            previous = page
            requests: list = []
            page.on("request", lambda r: requests.append(["request", r.url[-120:]]))
            page.on("requestfinished", lambda r: requests.append(["finished", r.url[-120:]]))
            page.on("requestfailed", lambda r: requests.append(["failed", r.url[-120:], r.failure]))
            page.on("worker", lambda w: requests.append(["worker object", w.url[-120:]]))
            page.on("console", lambda m: requests.append(["console", m.text[:200]]))
            report = Path(os.environ["INVPW_HUNT_REPORTS"]) / collect.key_of(run.address(url))
            report = report.with_name(report.name + ".json")
            report.unlink(missing_ok=True)
            started = time.monotonic()
            goto = await ask(page.goto(run.address(url), wait_until="commit", timeout=30000), 40)
            while time.monotonic() < started + 45 and not report.exists():
                await asyncio.sleep(0.02)
            line = {"side": "ours", "engine": engine_name, "url": url, "seconds": round(time.monotonic() - started, 2), "hung": not report.exists()}
            line["worker_object"] = any(entry[0] == "worker object" for entry in requests)
            line["console"] = sum(entry[0] == "console" for entry in requests)
            if line["hung"]:
                line["goto"] = goto if isinstance(goto, str) else "committed"
                line["diagnosis"] = await diagnose(page, requests, log_dir)
                print(f"HUNG ours {url}", flush=True)
            results.write(json.dumps(line) + "\n")
            results.flush()
            if line["hung"]:
                return  # a new browser


def retail_block(urls: list, trust_model: Path, dpr: float, results, deadline: float) -> None:
    with run.real(trust_model, dpr) as go:
        for url in urls:
            if time.monotonic() > deadline:
                return
            report = Path(os.environ["INVPW_HUNT_REPORTS"]) / (collect.key_of(run.address(url)) + ".json")
            report.unlink(missing_ok=True)
            started = time.monotonic()
            go(run.address(url))
            while time.monotonic() < started + 45 and not report.exists():
                time.sleep(0.02)
            hung = not report.exists()
            results.write(json.dumps({"side": "retail", "url": url, "seconds": round(time.monotonic() - started, 2), "hung": hung}) + "\n")
            results.flush()
            if hung:
                print(f"HUNG retail {url}", flush=True)
                return


def pages(manifest: Path) -> list:
    """The three pages that hung, and other testharness pages with a worker, the same list in every job."""
    tests, _ = run.manifest_tests(json.loads(manifest.read_text(encoding="utf-8")), folders.run_folders())
    others = [t["url"] for t in tests if "worker" in t["url"].lower() and not t["timeout"] and t["url"] not in TARGETS and "service" not in t["url"].lower()]
    return random.Random(1).sample(others, min(30, len(others)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--engine-name", required=True)
    parser.add_argument("--job", required=True, type=int)
    parser.add_argument("--minutes", type=float, default=60)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.minutes * 60
    work = Path(tempfile.mkdtemp(prefix="invpw-wpt-"))
    reports = work / "reports"
    reports.mkdir()
    os.environ["INVPW_HUNT_REPORTS"] = str(reports)
    trust_model = work / "trust"
    run.cells.prepare_trust_model(run.retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    others = pages(args.manifest)
    shuffle = random.Random(1000 + args.job)
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / "server.log"), open(args.out / "hunt.jsonl", "w", encoding="utf-8") as results:
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, timezone=run.ZONE, locale=run.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        block = 0
        while time.monotonic() < deadline:
            urls = TARGETS * 60
            shuffle.shuffle(urls)
            try:
                if False:
                    retail_block(urls, trust_model, dpr, results, deadline)
                else:
                    asyncio.run(ours_block(urls, trust_model, results, deadline, args.engine_name))
            except Exception as failure:  # noqa: BLE001  a block that dies is a reading, the hunt goes on
                print(f"block {block} died: {type(failure).__name__}: {str(failure)[:500]}", flush=True)
                results.write(json.dumps({"side": "block", "died": f"{type(failure).__name__}: {str(failure)[:500]}"}) + "\n")
            block += 1
    lines = [json.loads(line) for line in (args.out / "hunt.jsonl").read_text(encoding="utf-8").splitlines()]
    for side in ("ours", "retail"):
        mine = [line for line in lines if line["side"] == side]
        print(f"{side}: {len(mine)} loads, {sum(line['hung'] for line in mine)} without a report", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
