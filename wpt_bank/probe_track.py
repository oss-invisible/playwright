"""Temporary study, never merged: track-mode-disabled.html ten times in one living browser, per way of opening the next pass."""
import contextlib, json, shutil, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run  # noqa: E402

ORIGINAL = "/html/semantics/embedded-content/media-elements/track/track-element/track-mode-disabled.html"


class RetailWindow(run.Retail):
    def go(self, url):
        self.call("chrome", "WebDriver:ExecuteScript", {"script": "Services.cookies.removeAll();", "args": []})
        window = self.call("content", "WebDriver:NewWindow", {"type": "window", "focus": True})["handle"]
        self.call("content", "WebDriver:CloseWindow", {})
        self.call("content", "WebDriver:SwitchToWindow", {"handle": window, "focus": True})
        self.call("content", "WebDriver:Navigate", {"url": url})


@contextlib.contextmanager
def retail_window(trust, dpr):
    with RetailWindow(run.retail.retail_executable(), dpr, trust) as session:
        yield session.go


@contextlib.contextmanager
def ours_same_page(trust, dpr):
    from invisible_playwright import InvisiblePlaywright

    profile = Path(tempfile.mkdtemp(prefix="invpw-ours-profile-"))
    try:
        run.cells.copy_trust_model(trust, profile)
        with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, humanize=False, show_cursor=False, profile_dir=profile, timezone=run.ZONE, locale=run.LANGUAGE) as context:
            page = context.pages[0] if context.pages else context.new_page()

            def go(url):
                context.clear_cookies()
                page.goto(url, wait_until="commit", timeout=30000)

            yield go
    finally:
        shutil.rmtree(profile, ignore_errors=True)


ARMS = {"A-retail-tab": run.real, "B-retail-window": retail_window, "C-ours-window": run.ours, "D-ours-same-page": ours_same_page}


@contextlib.contextmanager
def ours_dpr():
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, timezone=run.ZONE, locale=run.LANGUAGE) as browser:
        value = browser.new_page().evaluate("devicePixelRatio")
    yield value


def main():
    root, venv, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), Path(sys.argv[3])
    job, cycles = int(sys.argv[4]), int(sys.argv[5])
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-probe-"))
    reports = work / "reports"
    reports.mkdir()
    trust = work / "trust"
    run.cells.prepare_trust_model(run.retail.retail_executable(), str(root / "tools" / "certs" / "cacert.pem"), trust)
    names = list(ARMS)
    with ours_dpr() as dpr, run.server(root, venv, reports, out / "server.log"):
        address = run.address(ORIGINAL)
        report = reports / (run.collect.key_of(address) + ".json")
        for cycle in range(cycles):
            first = (job + cycle) % len(names)
            for side in names[first:] + names[:first]:
                with ARMS[side](trust, dpr) as go:
                    for number in range(1, 11):
                        report.unlink(missing_ok=True)
                        started = time.monotonic()
                        go(address)
                        while time.monotonic() < started + 14 and not report.exists():
                            time.sleep(0.02)
                        got = json.loads(run.written(report)) if report.exists() else None
                        ok = bool(got) and got["harness"][0] == 0 and all(row[1] == 0 for row in got["tests"])
                        print(f"RESULT {side} {number} {'OK' if ok else 'BAD'} {time.monotonic() - started:.1f}", flush=True)


if __name__ == "__main__":
    main()
