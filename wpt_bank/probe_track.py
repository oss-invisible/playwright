"""Temporary study, never merged: when the events of track-mode-disabled.html come, in retail, ours and the published version."""
import contextlib, json, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8>
<script src="/resources/testharness.js"></script><script src="/resources/testharnessreport.js"></script><script src="/common/media.js"></script>
<video><track src="/html/semantics/embedded-content/media-elements/track/track-element/resources/captions-gaps.vtt" kind="captions" default></video>
<script>
var t = async_test("probe"), v = document.querySelector("video"), log = {}, done = false;
function buf() { var b = []; for (var i = 0; i < v.buffered.length; i++) b.push(v.buffered.end(i).toFixed(2)); return b.join("+"); }
["loadstart","loadedmetadata","loadeddata","suspend","canplaythrough","seeked","error"].forEach(function (e) { v.addEventListener(e, function () { if (!(e in log)) log[e] = [Math.round(performance.now() * 10) / 10, buf(), v.readyState]; }); });
v.addEventListener("progress", function () { log.progress = [Math.round(performance.now() * 10) / 10, buf(), v.readyState]; });
function end() { if (done) return; done = true; log.src = v.currentSrc.split("/").pop(); log.can = [v.canPlayType("video/mp4"), v.canPlayType("video/webm")]; log.dur = v.duration; log.preload = v.preload;
  test(function () {}, "LOG " + JSON.stringify(log)); t.done(); }
v.addEventListener("canplaythrough", function () { v.textTracks[0].mode = "showing"; v.currentTime = 1.5; }, { once: true });
v.addEventListener("seeked", end);
setTimeout(end, 8000);
v.src = getVideoURI("/media/counting");
</script>"""

ORIGINAL = "/html/semantics/embedded-content/media-elements/track/track-element/track-mode-disabled.html"
PAGES = [ORIGINAL, "/_invpw/probe.html"]
ARMS = ("retail", "ours", "published")


@contextlib.contextmanager
def ours_dpr():
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, timezone=run.ZONE, locale=run.LANGUAGE) as browser:
        value = browser.new_page().evaluate("devicePixelRatio")
    yield value


def main():
    root, venv, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), Path(sys.argv[3])
    passes, run.PUBLISHED = int(sys.argv[4]), sys.argv[5]
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-probe-"))
    reports = work / "reports"
    reports.mkdir()
    trust = work / "trust"
    run.cells.prepare_trust_model(run.retail.retail_executable(), str(root / "tools" / "certs" / "cacert.pem"), trust)
    (root / "_invpw").mkdir(exist_ok=True)
    with ours_dpr() as dpr, run.server(root, venv, reports, out / "server.log"):
        (root / "_invpw" / "probe.html").write_text(PAGE, encoding="utf-8")
        for number in range(passes):
            for side in ARMS[number % 3:] + ARMS[:number % 3]:
                with run.SIDES[side](trust, dpr) as go:
                    for url in PAGES:
                        address = run.address(url)
                        report = reports / (run.collect.key_of(address) + ".json")
                        report.unlink(missing_ok=True)
                        started = time.monotonic()
                        go(address)
                        while time.monotonic() < started + 14 and not report.exists():
                            time.sleep(0.02)
                        got = json.loads(run.written(report)) if report.exists() else None
                        ok = bool(got) and got["harness"][0] == 0 and all(row[1] == 0 for row in got["tests"])
                        log = next((row[0][4:] for row in (got or {}).get("tests", []) if row[0].startswith("LOG ")), "")
                        print(f"RESULT {side} {number} {url.rsplit('/', 1)[1]} {'OK' if ok else 'BAD'} {log}", flush=True)


if __name__ == "__main__":
    main()
