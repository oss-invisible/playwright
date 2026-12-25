"""One job of the web-platform-tests bank: the testharness tests of some folders, run by ours and by retail Firefox.

Every page runs in a tab of its own, once on each side, retail first. Ours does not run a page that gave nothing in the retail run it is judged against (judge.py sees it).
The pages whose outcomes differ then run three more times on each side, alternating which side goes first.
The pages of muted.tsv (for the suite and the retail of this round) and of not_comparable.tsv do not run, or do not run
in retail: judge.skipped says which.
Pages are dealt to the jobs by the time they took (durations.json). A new browser and profile for every pass, every result written as one JSON line as it comes.
The only clock here is a guard against a page that never reports: it ends as NO_RESULT, an outcome like any other, and the browser is started again.
"""
from __future__ import annotations

import argparse
import configparser
import contextlib
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tests"))
sys.path.insert(0, str(HERE))

from typing import Self

import _dualstack_cells as cells
import _retail_reference as retail
import collect
import folders
import judge
import webfont_probe
from _stock_twin import MARIONETTE_ARGS, OwnDisplay

SEED = 1
REPEATS = 3
UNKNOWN_S = 0.3
ZONE = "America/Los_Angeles"  # the time zone ours declares; the workflow sets the runner to it, so retail reads the same
LANGUAGE = "en-US"  # the language of the retail build, and the one ours declares
# the engine of the round (.github/actions/engine): on a round of a line it is the candidate, which nothing can download
ENGINE = os.environ.get("INVPW_BINARY_PATH") or None


class Retail(retail.RetailSession):
    """Retail Firefox as a user has it (no recommended prefs of Marionette), with the CA of the test server in its profile."""

    def __init__(self, executable: str, dpr: float, trust_model: Path) -> None:
        super().__init__(executable, dpr)
        self.trust_model = trust_model

    def __exit__(self, *exc) -> None:
        keep = os.environ.get("INVPW_KEEP_LOG")
        if keep and self._profile:
            with contextlib.suppress(OSError):
                shutil.copyfile(webfont_probe.launch_log_path(self._profile), os.path.join(keep, f"retail-{time.monotonic_ns()}.log"))
        super().__exit__(*exc)

    def go(self, url: str) -> None:
        """The page in a tab of its own, with no cookie of an earlier page: what a page leaves behind (history, session storage, focus,
        cookies) does not reach the next one. The order of the pages differs between the two systems, so a leftover would be a difference."""
        self.call("chrome", "WebDriver:ExecuteScript", {"script": "Services.cookies.removeAll();", "args": []})
        tab = self.call("content", "WebDriver:NewWindow", {"type": "tab", "focus": True})["handle"]
        self.call("content", "WebDriver:CloseWindow", {})
        self.call("content", "WebDriver:SwitchToWindow", {"handle": tab, "focus": True})
        self.call("content", "WebDriver:Navigate", {"url": url})

    def __enter__(self) -> Self:
        try:
            self._profile = tempfile.mkdtemp(prefix="invpw-retail-")
            prefs = dict(retail.PROFILE_PREFS)
            prefs.update({"remote.prefs.recommended": False, "layout.css.devPixelsPerPx": str(self.dpr)})
            # A runner has no camera and no microphone, and our browser declares both, as a real PC has them: retail gets fake ones.
            prefs["media.navigator.streams.fake"] = True
            # A runner has no sound device either, and retail then takes 44100 for the default rate of an AudioContext, where a PC has a
            # device at 48000, the rate ours declares. This pref is the rate Firefox reads before it asks the device (CubebUtils.cpp).
            prefs["media.cubeb.force_sample_rate"] = 48000
            Path(self._profile, "user.js").write_text(retail._user_js(prefs), encoding="utf-8")
            cells.copy_trust_model(self.trust_model, Path(self._profile))
            self._display = OwnDisplay().__enter__()
            env = self._display.environ(dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1", MOZ_CRASHREPORTER_DISABLE="1"))
            log = webfont_probe.open_launch_log(self._profile, self.executable, env)
            try:
                self._process = subprocess.Popen([self.executable, "-no-remote", "-profile", self._profile] + MARIONETTE_ARGS + ["about:blank"], env=env, stdout=log, stderr=log)
            finally:
                log.close()
            port = webfont_probe.marionette_active_port(Path(self._profile), timeout=120)
            self._marionette = webfont_probe._Marionette(port)
            self._marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"pageLoadStrategy": "none"}}})
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self


@contextlib.contextmanager
def ours(trust_model: Path, dpr: float):
    from invisible_playwright import InvisiblePlaywright

    profile = Path(tempfile.mkdtemp(prefix="invpw-ours-profile-"))
    try:
        cells.copy_trust_model(trust_model, profile)
        with InvisiblePlaywright(seed=SEED, binary_path=ENGINE, headless=True, humanize=False, show_cursor=False, profile_dir=profile, timezone=ZONE, locale=LANGUAGE) as context:
            open_page = context.pages[0] if context.pages else context.new_page()

            def go(url):
                nonlocal open_page
                context.clear_cookies()
                page = context.new_page()
                open_page.close()
                open_page = page
                page.goto(url, wait_until="commit", timeout=30000)

            yield go
    finally:
        shutil.rmtree(profile, ignore_errors=True)


@contextlib.contextmanager
def real(trust_model: Path, dpr: float):
    with Retail(retail.retail_executable(), dpr, trust_model) as session:
        yield session.go


# The python of the environment that holds the published version, set by --published.
PUBLISHED = None


def published_environment() -> dict:
    """The environment of the job without the engine of the round: the published version runs its own."""
    return {name: value for name, value in os.environ.items() if name not in ("INVPW_BINARY_PATH", "INVISIBLE_SEAL_FILE")}


@contextlib.contextmanager
def published(trust_model: Path, dpr: float):
    profile = Path(tempfile.mkdtemp(prefix="invpw-published-profile-"))
    try:
        cells.copy_trust_model(trust_model, profile)
        process = subprocess.Popen([PUBLISHED, str(HERE / "published_arm.py"), str(profile), ZONE, LANGUAGE, str(SEED)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", env=published_environment())

        def answer() -> str:
            line = process.stdout.readline()
            if not line:
                raise RuntimeError(f"the published version ended with code {process.wait(30)}")
            return line.strip()

        try:
            if answer() != "ready":
                raise RuntimeError("the published version did not start")

            def go(url):
                process.stdin.write(url + "\n")
                process.stdin.flush()
                reply = answer()
                if reply != "ok":
                    raise RuntimeError(reply)

            yield go
        finally:
            with contextlib.suppress(OSError):
                process.stdin.close()
            try:
                process.wait(60)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(30)
    finally:
        shutil.rmtree(profile, ignore_errors=True)




@contextlib.contextmanager
def retail_cache(trust_model: Path, dpr: float):
    """Probe: retail with the HTTP cache preferences the core of ours sets (invisible_core/prefs/desktop.py)."""
    before = dict(retail.PROFILE_PREFS)
    retail.PROFILE_PREFS.update({"browser.cache.disk.smart_size.enabled": False, "browser.cache.disk.capacity": 1048576, "browser.cache.memory.capacity": 32768})
    try:
        with Retail(retail.retail_executable(), dpr, trust_model) as session:
            yield session.go
    finally:
        retail.PROFILE_PREFS.clear()
        retail.PROFILE_PREFS.update(before)


SIDES = {"ours": ours, "retail": real, "published": published, "retailcache": retail_cache}


def manifest_tests(manifest: dict, folders: list) -> tuple:
    """(testharness tests to run, what is left out) under the folders: a test is {url, timeout}."""
    chosen, left_out = [], {}

    def walk(tree, parts, kind):
        for name, node in sorted(tree.items()):
            path = parts + [name]
            if isinstance(node, dict):
                walk(node, path, kind)
                continue
            where = "/".join(path)
            if not any(where.startswith(folder + "/") for folder in folders):
                continue
            for entry in node[1:]:  # [url, extras]; a reftest has its references between the two
                url, extras = "/" + (entry[0] or where), entry[-1]
                reason = kind if kind != "testharness" else ("testdriver" if extras.get("testdriver") else None)
                if reason:
                    left_out.setdefault(reason, []).append(url)
                else:
                    chosen.append({"url": url, "timeout": extras.get("timeout")})

    for kind, tree in manifest["items"].items():
        if kind != "support":
            walk(tree, [], kind)
    return sorted(chosen, key=lambda test: test["url"]), left_out


def retail_version(executable: str) -> str:
    """The version of the retail build, from its application.ini."""
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(Path(executable).resolve().parent / "application.ini", encoding="utf-8")
    return ini["App"]["Version"]


def deal(tests: list, costs: dict, shards: int) -> list:
    """The tests of each job: the longest page first, always to the job with the least to do."""
    jobs, loads = [[] for _ in range(shards)], [0.0] * shards
    for test in sorted(tests, key=lambda test: (-costs.get(test["url"], UNKNOWN_S), test["url"])):
        least = loads.index(min(loads))
        jobs[least].append(test)
        loads[least] += costs.get(test["url"], UNKNOWN_S)
    return [sorted(job, key=lambda test: test["url"]) for job in jobs]


def address(url: str) -> str:
    path = url.split("?")[0].split("#")[0]
    flags = path.rsplit("/", 1)[1].split(".")[1:-1]
    host = "www.web-platform.test" if "www" in flags else "web-platform.test"
    if "h2" in flags:
        return f"https://{host}:9000{url}"
    if "https" in flags or "serviceworker" in flags or "serviceworker-module" in flags:
        return f"https://{host}:8443{url}"
    return f"http://{host}:8000{url}"


# Every port of `wpt serve`, fixed. Its own configuration leaves most of them "auto": it picks each one by binding and
# releasing it, so two servers can get the same number, and the one that loses the bind stops all of them seconds after
# the first answered. All are below the ports a system hands out on its own.
SERVE_PORTS = {
    "http": [8000, 8001],
    "http-local": [8002],
    "http-public": [8003],
    "https": [8443, 8444],
    "https-local": [8445],
    "https-public": [8446],
    "h2": [9000],
    "ws": [8004],
    "wss": [8447],
    "webtransport-h3": [11000],  # UDP
    "dns": [8053],  # not started here
}
NOT_LISTENING_ON_TCP = {"webtransport-h3", "dns"}


def listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=10):
            return True
    except OSError:
        return False


@contextlib.contextmanager
def server(root: Path, venv: Path, reports: Path, log_path: Path):
    shutil.copyfile(HERE / "report.js", root / "resources" / "testharnessreport.js")
    (root / "_invpw").mkdir(exist_ok=True)
    shutil.copyfile(HERE / "collect.py", root / "_invpw" / "collect.py")
    shutil.copyfile(HERE / "opening.https.html", root / "_invpw" / "opening.https.html")  # our own page of readings, for --pages
    (root / "_invpw" / "config.json").write_text(json.dumps({"ports": SERVE_PORTS}), encoding="utf-8")
    env = dict(os.environ, INVPW_WPT_REPORTS=str(reports))
    with open(log_path, "wb") as log:
        process = subprocess.Popen([sys.executable, "wpt", "--skip-venv-setup", "--venv", str(venv), "serve", "--webtransport-h3", "--config", str(Path("_invpw", "config.json"))], cwd=root, env=env, stdout=log, stderr=log, start_new_session=True)
        try:
            end = time.monotonic() + 120
            while True:
                try:
                    urllib.request.urlopen("http://web-platform.test:8000/resources/testharness.js", timeout=10).read()
                    if all(listening(port) for name, ports in SERVE_PORTS.items() if name not in NOT_LISTENING_ON_TCP for port in ports):
                        break
                except OSError:
                    pass
                if process.poll() is not None or time.monotonic() > end:
                    log.flush()
                    raise RuntimeError("the test server did not start:\n" + log_path.read_text(errors="replace")[-4000:])
                time.sleep(0.5)
            yield
        finally:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], check=False, capture_output=True)
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
            process.wait(30)


def written(report: Path) -> bytes:
    """The bytes of a report the server has just renamed into place: Windows can refuse the open for a moment while a scanner holds the new file."""
    end = time.monotonic() + 30
    while True:
        try:
            return report.read_bytes()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.02)


def free_memory() -> str:
    """The memory the machine has left, where the system says it in a file (Linux)."""
    try:
        lines = Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
    except OSError:
        return "unknown"
    return next((f"{int(line.split()[1]) // 1024} MiB" for line in lines if line.startswith("MemAvailable:")), "unknown")


def one_pass(side: str, tests: list, trust_model: Path, dpr: float, reports: Path, record, retail_seconds: dict) -> None:
    rest = list(tests)
    while rest:
        with contextlib.ExitStack() as stack:
            go = stack.enter_context(SIDES[side](trust_model, dpr))
            while rest:
                test = rest.pop(0)
                report = reports / (collect.key_of(address(test["url"])) + ".json")
                report.unlink(missing_ok=True)
                # written before the page opens: the last line of a job that dies names the page it was on
                print(f"{side} {address(test['url'])} free {free_memory()}".encode("ascii", "backslashreplace").decode(), flush=True)
                started = time.monotonic()
                outcome = None
                try:
                    go(address(test["url"]))
                    end = started + judge.guard(test, retail_seconds)
                    while time.monotonic() < end and not report.exists():
                        time.sleep(0.02)
                except Exception as failure:  # noqa: BLE001  the failure of one page is its outcome
                    outcome = f"{type(failure).__name__}: {str(failure)[:300]}"
                if report.exists():
                    record(test["url"], time.monotonic() - started, json.loads(written(report)), None)
                    continue
                record(test["url"], time.monotonic() - started, None, outcome or "NO_RESULT")
                break  # a new browser for what is left
        # leaving the stack closed the browser


# The last engine whose mDNS resolver sends to 224.0.0.251 on the loopback. Windows keeps that interface in the route of the group after the
# process has ended, so every later program of the machine that names none (retail) sends there and is not answered: its ICE times out. The
# series gives the resolver a group of its own from 78 on (mdns_service/src/stealth_interface.rs).
LAST_LOOPBACK_MDNS = 77


def published_runs_last(system: str, version: str, urls: list) -> bool:
    """Whether the published version <version> runs after every pass of the other arms: it would leave the machine unfit for retail on the
    pages of /webrtc/ of this job."""
    return system == "windows" and int(version.split(".")[0]) <= LAST_LOOPBACK_MDNS and any(url.startswith("/webrtc/") for url in urls)


def frequency_order(passes, published_last=False):
    """(pass, arm) in the order a job runs them: each pass begins with the next arm, and every job begins with retail, whose time on a
    page sets the guard of all. With <published_last> the published version runs after every pass of the other two."""
    arms = ("retail", "ours") if published_last else ("retail", "ours", "published", "retailcache")
    for turn, number in enumerate(passes):
        for side in arms[turn % len(arms):] + arms[:turn % len(arms)]:
            yield number, side
    if published_last:
        for number in passes:
            yield number, "published"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--shards", required=True, type=int)
    parser.add_argument("--pages", type=Path, help="a study of these pages only, every one of them run in every pass")
    parser.add_argument("--repeats", type=int, default=REPEATS)
    parser.add_argument("--frequency", type=int, help="this job is one of the judge.FREQUENCY_JOBS that run the pages of frequency.tsv, and only them")
    parser.add_argument("--jobs", type=int, default=judge.FREQUENCY_JOBS, help="with --frequency: how many jobs share the passes")
    parser.add_argument("--settle", type=Path, help="with --frequency: the pages of this file (the second round of the judge) instead of those of frequency.tsv")
    parser.add_argument("--published", help="with --frequency: the python of the environment that holds the published version, the third arm")
    args = parser.parse_args()
    if args.frequency is not None and not args.published:
        parser.error("--frequency needs --published")
    global PUBLISHED
    PUBLISHED = args.published
    started = time.monotonic()
    judge.FREQUENCY_PASSES = 80
    args.out.mkdir(parents=True, exist_ok=True)
    system = platform.system().lower()
    tag = f"{system}-{args.shard}"
    tests, left_out = manifest_tests(json.loads(args.manifest.read_text(encoding="utf-8")), folders.run_folders())
    suite, version = (HERE / "SHA").read_text(encoding="utf-8").strip(), retail_version(retail.retail_executable())
    lists = judge.read_lists(lambda name: (HERE / name).read_text(encoding="utf-8"))
    if args.settle:
        lists["frequency"] = set(judge.settle_urls(args.settle.read_text(encoding="utf-8"), system))
        if not lists["frequency"]:
            print(f"the second round has no page of {system}: nothing to run", flush=True)
            return 0
    muted = [url for where, url in lists["muted"] if where == system] if lists["header"] == judge.header(suite, version) else []
    muted = sorted(set(muted) & {test["url"] for test in tests})
    unrun, unasked = judge.skipped(lists, system, lists["header"] == judge.header(suite, version))
    costs = json.loads((HERE / "durations.json").read_text(encoding="utf-8")).get(system, {})
    if args.pages:
        wanted = judge.pages_of(args.pages.read_text(encoding="utf-8"))
        tests = [{"url": url, "timeout": "long"} for url in wanted]
        unrun, unasked, muted = set(), set(), []
    if args.frequency is not None:
        tag = f"{system}-frequency-{args.frequency}"
        mine = [test for test in tests if test["url"] in lists["frequency"]]
        if len(mine) != len(lists["frequency"]):
            raise RuntimeError("frequency.tsv names pages that are not among the tests: " + ", ".join(sorted(lists["frequency"] - {t["url"] for t in mine})))
    else:
        unrun = unrun | (set() if args.pages else lists["frequency"])
        mine = deal([test for test in tests if test["url"] not in unrun], costs, args.shards)[args.shard]
    listing = {"system": system, "suite": suite, "retail": version, "repeats": args.repeats, "image": os.environ.get("ImageOS", ""), "tests": [] if args.frequency is not None else [t["url"] for t in mine], "muted": muted, "left_out": left_out}
    if args.published:
        listing["published"] = subprocess.run([args.published, "-c", "from importlib.metadata import version as v; print(v('invisible-playwright'), v('invisible-core'))"],
                                              check=True, capture_output=True, text=True, env=published_environment()).stdout.strip()
        print(f"published arm: {listing['published']}", flush=True)
    (args.out / (f"list-{tag}.json")).write_text(json.dumps(listing), encoding="utf-8")
    print(f"{len(tests)} tests in the folders, {len(muted)} of them muted, {len(mine)} in this job", flush=True)

    work = Path(tempfile.mkdtemp(prefix="invpw-wpt-"))
    reports = work / "reports"
    reports.mkdir()
    trust_model = work / "trust"
    cells.prepare_trust_model(retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    with server(args.wpt.resolve(), args.venv, reports, args.out / (f"server-{tag}.log")), open(args.out / (f"results-{tag}.jsonl"), "w", encoding="utf-8") as results:
        # retail is given the scale ours declares
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=SEED, binary_path=ENGINE, headless=True, timezone=ZONE, locale=LANGUAGE) as browser:
            page = browser.new_page()
            dpr = page.evaluate("devicePixelRatio")
        print(f"device pixel ratio of ours: {dpr}", flush=True)
        seen: dict = {}
        retail_seconds: dict = {}

        def run(side, number, pages):
            if not pages:
                return
            begun = time.monotonic()

            def record(url, seconds, report, outcome):
                line = {"system": system, "side": side, "pass": number, "url": url, "seconds": round(seconds, 2), "report": report, "outcome": outcome}
                results.write(json.dumps(line) + "\n")
                results.flush()
                if args.frequency is not None and side == "retail" and report is not None:
                    retail_seconds.setdefault(url, seconds)  # this job may not hold the first pass
                if number == 0:
                    seen[side, url] = judge.outcomes(line)
                    if side == "retail" and report is not None:
                        retail_seconds[url] = seconds

            one_pass(side, pages, trust_model, dpr, reports, record, retail_seconds)
            print(f"pass {number} {side}: {len(pages)} pages, {time.monotonic() - begun:.0f} s", flush=True)

        def statuses(side, url):
            return {name: status for name, (status, _) in seen.get((side, url), {}).items()}

        def answered(url):
            return ("retail", url) in seen and judge.answered(seen["retail", url])

        current = lists["header"] == judge.header(suite, version)
        listed_muted = set(lists["muted"]) if current else set()

        def borrowed(url):  # on Linux the reference is Windows retail, which another job runs
            return system == "linux" and judge.borrows(url, lists, listed_muted)

        if args.frequency is not None:
            last = published_runs_last(system, listing["published"], [test["url"] for test in mine])
            for number, side in frequency_order(judge.passes_of(args.frequency, args.jobs), last):
                run(side, number, mine)
            (args.out / (f"time-{tag}.json")).write_text(json.dumps({"job": tag, "seconds": round(time.monotonic() - started)}), encoding="utf-8")
            return 0
        run("retail", 0, [test for test in mine if test["url"] not in unasked])
        heard = [test for test in mine if args.pages or borrowed(test["url"]) or answered(test["url"])]
        run("ours", 0, heard)
        # the pages to repeat: those whose outcomes are not the ones of the retail run of this job, and those with a listed line
        listed = {url for where, url, _ in lists["differences"] if where == system}
        again = heard if args.pages else [test for test in heard if test["url"] in listed or answered(test["url"]) and statuses("ours", test["url"]) != statuses("retail", test["url"])]
        (args.out / (f"again-{tag}.json")).write_text(json.dumps({"system": system, "tests": [t["url"] for t in again]}), encoding="utf-8")
        for number in range(1, args.repeats + 1):
            for side in ("retail", "ours") if number % 2 else ("ours", "retail"):
                run(side, number, [test for test in again if side == "ours" or test["url"] not in unasked])
    (args.out / (f"time-{tag}.json")).write_text(json.dumps({"job": tag, "seconds": round(time.monotonic() - started)}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
