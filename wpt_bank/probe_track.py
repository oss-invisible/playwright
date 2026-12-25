"""Temporary study, never merged: why track-mode-disabled.html times out in retail on Windows. One arm per job."""
import json, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8>
<script src="/resources/testharness.js"></script><script src="/resources/testharnessreport.js"></script>
<video><track src="/html/semantics/embedded-content/media-elements/track/track-element/resources/captions-gaps.vtt" kind="captions" default></video>
<script>
var t = async_test("probe"), v = document.querySelector("video"), tr = document.querySelector("track"), log = [], t0 = performance.now();
function note(n) { log.push(n + "@" + Math.round(performance.now() - t0) + ":r" + v.readyState + "n" + v.networkState + "t" + tr.readyState); }
["loadstart","loadedmetadata","loadeddata","canplay","canplaythrough","seeking","seeked","stalled","suspend","waiting","abort","emptied"].forEach(function (e) { v.addEventListener(e, function () { note(e); }); });
v.onerror = function () { note("error" + (v.error && v.error.code)); };
tr.onload = function () { note("trackload"); }; tr.onerror = function () { note("trackerror"); };
v.addEventListener("canplaythrough", function () { v.textTracks[0].mode = "showing"; v.currentTime = 1.5; }, { once: true });
v.addEventListener("seeked", function () { note("END"); t.step(function () { assert_true(true); }); t.done(); });
setTimeout(function () { note("STUCK"); var b = []; for (var i = 0; i < v.buffered.length; i++) b.push(v.buffered.start(i) + "-" + v.buffered.end(i)); log.push("buf=" + b.join(",") + " dur=" + v.duration);
  t.step(function () { assert_unreached(log.join(" ")); }); t.done(); }, 8000);
v.src = new URLSearchParams(location.search).get("src");
</script>"""

ORIGINAL = "/html/semantics/embedded-content/media-elements/track/track-element/track-mode-disabled.html"
PAGES = [ORIGINAL] + ["/_invpw/probe.html?src=/media/" + name for name in ("counting.mp4", "counting.webm", "2x2-green.mp4")]


def main():
    arm, root, venv, out = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]), Path(sys.argv[4])
    passes = int(sys.argv[5])
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-probe-"))
    reports = work / "reports"
    reports.mkdir()
    trust = work / "trust"
    run.cells.prepare_trust_model(run.retail.retail_executable(), str(root / "tools" / "certs" / "cacert.pem"), trust)
    if arm == "inprocess":
        first = run.retail.PROFILE_PREFS
        first.update({"media.rdd-process.enabled": False, "media.utility-process.enabled": False, "media.gpu-process-decoder": False})
    (root / "_invpw").mkdir(exist_ok=True)

    def serve():
        context = run.server(root, venv, reports, out / f"server-{arm}-{time.monotonic_ns()}.log")
        (root / "_invpw" / "probe.html").write_text(PAGE, encoding="utf-8")
        return context

    def visit(session, number):
        for url in PAGES:
            address = run.address(url)
            report = reports / (run.collect.key_of(address) + ".json")
            report.unlink(missing_ok=True)
            started = time.monotonic()
            session.go(address)
            while time.monotonic() < started + 14 and not report.exists():
                time.sleep(0.02)
            got = json.loads(run.written(report)) if report.exists() else None
            ok = bool(got) and got["harness"][0] == 0 and all(row[1] == 0 for row in got["tests"])
            message = "" if ok or not got else " | ".join(row[2] for row in got["tests"])
            print(f"RESULT {arm} pass {number} {url.rsplit('/', 1)[1]} {'OK' if ok else 'BAD'} {time.monotonic() - started:.2f} {message}", flush=True)

    def browser():
        return run.Retail(run.retail.retail_executable(), 1.0, trust)

    if arm == "server":
        for number in range(passes):
            with serve(), browser() as session:
                visit(session, number)
    elif arm == "onebrowser":
        with serve(), browser() as session:
            for number in range(passes):
                visit(session, number)
    else:
        with serve():
            for number in range(passes):
                with browser() as session:
                    visit(session, number)


if __name__ == "__main__":
    main()
