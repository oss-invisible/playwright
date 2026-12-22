"""One job of the web-platform-tests bank: the testharness tests of some folders, run by ours and by retail Firefox.

Every page runs once on each side. The pages whose outcomes differ then run three more times on each side, alternating which side goes first.
The pages of timeouts.json never report in retail: only retail runs them, once, so that merge.py sees when one starts to report.
Pages are dealt to the jobs by the time they took (durations.json). One tab, a new browser and profile for every pass, every result written as one JSON line as it comes.
The only clock here is a guard against a page that never reports: it ends as NO_RESULT, an outcome like any other, and the browser is started again.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tests"))
sys.path.insert(0, str(HERE))

import _dualstack_cells as cells  # noqa: E402
import _retail_reference as retail  # noqa: E402
import collect  # noqa: E402
import folders  # noqa: E402
import merge  # noqa: E402
import webfont_probe  # noqa: E402
from _stock_twin import MARIONETTE_ARGS, OwnDisplay  # noqa: E402

SEED = 1
REPEATS = 3
UNKNOWN_S = 0.3
GUARD_S = {None: 30.0, "long": 90.0}
OPENING = {"url": "/_invpw/opening.https.html", "timeout": "long"}  # our own page, in the first job


class Retail(retail.RetailSession):
    """Retail Firefox as a user has it (no recommended prefs of Marionette), with the CA of the test server in its profile."""

    def __init__(self, executable: str, dpr: float, trust_model: Path) -> None:
        super().__init__(executable, dpr)
        self.trust_model = trust_model

    def __enter__(self) -> "Retail":
        try:
            self._profile = tempfile.mkdtemp(prefix="invpw-retail-")
            prefs = dict(retail.PROFILE_PREFS)
            prefs.update({"remote.prefs.recommended": False, "layout.css.devPixelsPerPx": str(self.dpr)})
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
        with InvisiblePlaywright(seed=SEED, headless=True, humanize=False, show_cursor=False, profile_dir=profile) as context:
            page = context.pages[0] if context.pages else context.new_page()
            yield lambda url: page.goto(url, wait_until="commit", timeout=30000)
    finally:
        shutil.rmtree(profile, ignore_errors=True)


@contextlib.contextmanager
def real(trust_model: Path, dpr: float):
    with Retail(retail.retail_executable(), dpr, trust_model) as session:
        yield lambda url: session.call("content", "WebDriver:Navigate", {"url": url})


SIDES = {"ours": ours, "retail": real}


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
        return "https://%s:9000%s" % (host, url)
    if "https" in flags or "serviceworker" in flags or "serviceworker-module" in flags:
        return "https://%s:8443%s" % (host, url)
    return "http://%s:8000%s" % (host, url)


@contextlib.contextmanager
def server(root: Path, venv: Path, reports: Path, log_path: Path):
    shutil.copyfile(HERE / "report.js", root / "resources" / "testharnessreport.js")
    (root / "_invpw").mkdir(exist_ok=True)
    shutil.copyfile(HERE / "collect.py", root / "_invpw" / "collect.py")
    shutil.copyfile(HERE / "opening.https.html", root / "_invpw" / "opening.https.html")
    env = dict(os.environ, INVPW_WPT_REPORTS=str(reports))
    with open(log_path, "wb") as log:
        process = subprocess.Popen([sys.executable, "wpt", "--skip-venv-setup", "--venv", str(venv), "serve"], cwd=root, env=env, stdout=log, stderr=log, start_new_session=True)
        try:
            end = time.monotonic() + 120
            while True:
                try:
                    urllib.request.urlopen("http://web-platform.test:8000/resources/testharness.js", timeout=10).read()
                    break
                except OSError:
                    if process.poll() is not None or time.monotonic() > end:
                        log.flush()
                        raise RuntimeError("the test server did not start:\n" + log_path.read_text(errors="replace")[-4000:])
                    time.sleep(0.5)
            yield
        finally:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
            process.wait(30)


def one_pass(side: str, tests: list, trust_model: Path, dpr: float, reports: Path, record) -> None:
    rest = list(tests)
    while rest:
        with contextlib.ExitStack() as stack:
            go = stack.enter_context(SIDES[side](trust_model, dpr))
            while rest:
                test = rest.pop(0)
                report = reports / (collect.key_of(address(test["url"])) + ".json")
                report.unlink(missing_ok=True)
                started = time.monotonic()
                outcome = None
                try:
                    go(address(test["url"]))
                    end = started + GUARD_S[test["timeout"]]
                    while time.monotonic() < end and not report.exists():
                        time.sleep(0.02)
                except Exception as failure:  # noqa: BLE001  the failure of one page is its outcome
                    outcome = "%s: %s" % (type(failure).__name__, str(failure)[:300])
                if report.exists():
                    record(test["url"], time.monotonic() - started, json.loads(report.read_bytes()), None)
                    continue
                record(test["url"], time.monotonic() - started, None, outcome or "NO_RESULT")
                break  # a new browser for what is left
        # leaving the stack closed the browser


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--shards", required=True, type=int)
    parser.add_argument("--only", choices=["retail"], help="a measurement: this side once, ours only on our own opening page")
    args = parser.parse_args()
    started = time.monotonic()
    args.out.mkdir(parents=True, exist_ok=True)
    system = platform.system().lower()
    tag = "%s-%d" % (system, args.shard)
    tests, left_out = manifest_tests(json.loads(args.manifest.read_text(encoding="utf-8")), folders.run_folders())
    silent = json.loads((HERE / "timeouts.json").read_text(encoding="utf-8")).get(system, {})
    costs = dict(json.loads((HERE / "durations.json").read_text(encoding="utf-8")).get(system, {}))
    costs.update({url: costs.get(url, UNKNOWN_S) / 2 for url in silent})
    mine = deal(tests, costs, args.shards)[args.shard]
    if args.shard == 0:
        mine.insert(0, OPENING)
    listed = [test["url"] for test in mine if test["url"] in silent]
    listing = {"system": system, "repeats": REPEATS, "tests": [t["url"] for t in mine], "silent": listed, "left_out": left_out}
    (args.out / ("list-%s.json" % tag)).write_text(json.dumps(listing), encoding="utf-8")
    print("%d tests in the folders, %d in this job, %d of them only on retail" % (len(tests), len(mine), len(listed)), flush=True)

    work = Path(tempfile.mkdtemp(prefix="invpw-wpt-"))
    reports = work / "reports"
    reports.mkdir()
    trust_model = work / "trust"
    cells.prepare_trust_model(retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    with server(args.wpt.resolve(), args.venv, reports, args.out / ("server-%s.log" % tag)), open(args.out / ("results-%s.jsonl" % tag), "w", encoding="utf-8") as results:
        # retail is given the scale ours declares
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=SEED, headless=True) as browser:
            page = browser.new_page()
            dpr = page.evaluate("devicePixelRatio")
        print("device pixel ratio of ours: %s" % dpr, flush=True)
        seen: dict = {}

        def run(side, number, pages):
            if not pages:
                return
            begun = time.monotonic()

            def record(url, seconds, report, outcome):
                line = {"system": system, "side": side, "pass": number, "url": url, "seconds": round(seconds, 2), "report": report, "outcome": outcome}
                results.write(json.dumps(line) + "\n")
                results.flush()
                if number == 0:
                    seen[side, url] = {name: status for name, (status, _) in merge.outcomes(line).items()}

            one_pass(side, pages, trust_model, dpr, reports, record)
            print("pass %d %s: %d pages, %.0f s" % (number, side, len(pages), time.monotonic() - begun), flush=True)

        both = [test for test in mine if test["url"] not in silent]
        run("ours", 0, [test for test in both if args.only is None or test is OPENING])
        run("retail", 0, mine)
        again = [] if args.only else [test for test in both if seen.get(("ours", test["url"])) != seen.get(("retail", test["url"]))]
        (args.out / ("again-%s.json" % tag)).write_text(json.dumps({"system": system, "tests": [t["url"] for t in again]}), encoding="utf-8")
        for number in range(1, REPEATS + 1):
            for side in ("retail", "ours") if number % 2 else ("ours", "retail"):
                run(side, number, again)
    (args.out / ("time-%s.json" % tag)).write_text(json.dumps({"job": tag, "seconds": round(time.monotonic() - started)}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
