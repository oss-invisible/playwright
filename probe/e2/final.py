"""Probe: the engine under test as it is (``ours``), the same with the JavaScript of one branch (``pila``, a private copy
of probe/e2/variants.py) and Mozilla's release (``retail``), the same pages and the same gesture on the three.

A measurement, not a test, never merged. One scene per job:
  short-same   a short page loaded twice in the same window; after its load a script appends a frame, then a second one
  long-same    a long page loaded twice in the same window (``parts.long_page``)
  long-new     a long page in a new window (``parts.long_page``)
  f290-same    a frame of the same site (``parts.f290``, the pages of the test of the package)
  f290-new     a frame of another site, a new process each time (``parts.f290``)
  f290-warm    a frame of another site whose process is there (``parts.f290``)
  f430         the request of a popup, a new tab and a link, from the key of the system to the server (the test of the package)

Besides the times every scene records what the pages read of themselves. ``pila`` and ``ours`` must read the same values:
a reading whose values differ is a ``values`` row and the job ends red.

Rows: ``TRIAL {json}``, numbers, names of arms and what the test pages read. Times in ms.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import parts  # noqa: E402

ARMS = ("ours", "testa", "retail")
PAIRS = (("ours-retail", "ours", "retail"), ("testa-retail", "testa", "retail"), ("testa-ours", "testa", "ours"))
SCENES = ("short-same", "long-same", "long-new", "f290-same", "f290-new", "f290-warm", "f430")
parts.COPY["testa"] = "testa"
parts.UNPUBLISHED = ("testa",)
parts.NEW_ARM = "testa"
parts.ARMS_OF = {scene: ARMS for scene in SCENES}
#: Turns of each phase: (fresh, rest).
parts.TURNS = {"short-same": (12, 36), "long-same": (10, 30), "long-new": (8, 24), "f290-same": (48, 192),
               "f290-new": (24, 64), "f290-warm": (64, 256)}

SHORT_READINGS = ("request", "dom_content_loaded", "load", "first_append", "first_gap", "first_loaded",
                  "second_append", "second_gap", "second_loaded")
PAGE = """<!doctype html><meta charset="utf-8"><title>short</title><body><p>short</p><script>
window.probe = {done: false, times: {}, values: {}};
function frame(key, next) {
  const channel = new MessageChannel(), order = [];
  let last, gap = 0, end = 0;
  channel.port1.onmessage = () => {
    const now = performance.now();
    gap = Math.max(gap, now - last); last = now;
    if (now < end) return channel.port2.postMessage(0);
    probe.times[key + '_gap'] = gap;
    if (order.includes('load')) next(); else order.push('gap over');
  };
  setTimeout(() => {
    const f = document.createElement('iframe');
    let start;
    f.onload = () => {
      probe.times[key + '_loaded'] = performance.now() - start;
      probe.values[key + ' at load'] = read(f);
      const waiting = order.includes('gap over');
      order.push('load');
      probe.values[key + ' order'] = order.filter(x => x !== 'gap over');
      if (waiting) next();
    };
    f.src = '/child';
    last = start = performance.now();
    end = start + 60;
    channel.port2.postMessage(0);
    document.body.appendChild(f);
    probe.times[key + '_append'] = performance.now() - start;
    order.push('appended');
    probe.values[key + ' after appendChild'] = read(f);
  }, 100);
}
function read(f) {
  const w = f.contentWindow, d = f.contentDocument;
  return [d.URL.replace(/:\\d+/, ''), d.readyState, window.frames.length, w.name, w.innerWidth, w.innerHeight, w.history.length, w === window[window.frames.length - 1]];
}
addEventListener('load', () => frame('first', () => frame('second', () => { probe.done = true; })));
</script>"""
CHILD = """<!doctype html><title>child</title><script>
addEventListener('load', () => { parent.probe.values[window.frameElement === parent.document.querySelectorAll('iframe')[1] ? 'second child' : 'first child'] =
  [history.length, document.referrer.replace(/:\\d+/, ''), document.visibilityState, performance.getEntriesByType('navigation')[0].type, window.name]; });
</script><p>child</p>"""
READ_JS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {values: probe.values, times: Object.assign({request: n.responseStart - n.startTime,
    dom_content_loaded: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd}, probe.times)}; })()"""


class _Pages(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = {"/short": PAGE, "/child": CHILD}.get(self.path)
        data = (body or "").encode("utf-8")
        head = "HTTP/1.1 %s\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %d\r\nCache-Control: no-store\r\n\r\n" % (
            "200 OK" if body else "404 Not Found", len(data))
        self.wfile.write(head.encode("ascii") + data)


def short_same(scene, machine, failed):
    """The gesture of ``parts.long_page`` for the same window, on a short page: ours and pila are persistent browsers
    driven by Marionette, as retail is."""
    import _marionette
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case
    from _hundred_scripts import PAGE_SIZE, SETTLE_S, size_as_page
    from _retail_reference import RetailDriver, RetailSession, retail_executable
    from _servers import LocalServer
    from _stock_twin import PRODUCT_FOCUS_PREFS, RETAIL_FOCUS_PREFS
    from _waits import wait_until
    from _window_origin import CASES, DEADLINE_S

    sites = {arm: LocalServer(("127.0.0.1", 0), _Pages) for arm in ARMS}
    for site in sites.values():
        threading.Thread(target=site.serve_forever, daemon=True).start()
    times = {phase: {reading: {arm: [] for arm in ARMS} for reading in SHORT_READINGS} for phase in ("fresh", "rest")}
    own, sessions, drivers, size = {}, {}, {}, None
    try:
        for arm in ARMS:
            try:
                if arm == "retail":
                    reference = RetailSession(retail_executable(), CASES[parts.CASE][0], prefs=dict(RETAIL_FOCUS_PREFS), hidden=True)
                    reference.__enter__()
                    sessions[arm] = reference
                    drivers[arm] = RetailDriver(reference)
                    continue
                extra = _marionette.launch(PRODUCT_FOCUS_PREFS)
                extra["profile_dir"] = parts.tempfile.mkdtemp(prefix="e2-profile-")
                own[arm] = parts.Own()
                own[arm].open(arm, **extra)
                page = own[arm].call(own[arm].browser.new_page)
                drivers[arm] = parts.attached(extra["profile_dir"])
                if size is None:
                    size = own[arm].call(lambda: page.evaluate("[innerWidth, innerHeight]"))
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        def visit(arm):
            driver = drivers[arm]
            address = "http://127.0.0.1:%d/short" % sites[arm].server_address[1]
            with case._new_window(driver) as page:
                size_as_page(page, size)
                page.wait_for_timeout(int(SETTLE_S * 1000))
                for _ in range(2):
                    page.goto(address)
                    wait_until(lambda: page.eval("window.probe.done"), DEADLINE_S, lambda: page.wait_for_timeout(100))
                    assert page.eval("window.probe.done"), "the page did not end"
                read = page.eval(READ_JS)
                parts.seen(arm, page.eval(parts.VALUES_JS))
                parts.seen(arm, read["values"], "frame ")
                parts.seen(arm, {"inner": page.eval(PAGE_SIZE)})
                return read["times"]

        def keep(phase, arm, got):
            for reading in SHORT_READINGS:
                times[phase][reading][arm].append(got[reading])

        def summarise(phase):
            for reading in SHORT_READINGS:
                parts.arm_rows(scene, machine, phase, reading, times[phase][reading])

        parts.take_turns(scene, machine, visit, failed, lambda: None, keep, summarise)
    finally:
        for arm, driver in drivers.items():
            if arm in own:
                driver.session._marionette.close()
        for reference in sessions.values():
            try:
                reference.__exit__(None, None, None)
            except Exception as error:  # noqa: BLE001
                parts.row(kind="error", scenario=scene, machine=machine, arm="close", error=type(error).__name__)
        for browser in own.values():
            browser.close()
        for site in sites.values():
            site.shutdown()
            site.server_close()
    return [arm for arm in ARMS if not times["rest"]["load"][arm]]


#: the three pieces of an opening, from the key to the server: until the new document's navigation began, from there until
#: it asked, from there until the server had it
CUTS = ("key-to-navigation", "navigation-to-request", "request-to-server")


# --- F430: the first request of a popup, a tab and a link ----------------------------------------------------------

#: blocks of each arm in each phase: the six orders of the three arms
F430_BLOCKS = 6


def plain(value):
    """A header without what changes from a block to the next: the port, the run and the number of the opening."""
    return re.sub(r"(?<=:)\d{2,5}(?=/|$)|(?<=run=)[\w-]+|(?<=down=)\d+|(?<=seq=)\d+", "N", value)


def f430(scene, machine, failed):
    import pytest

    import test_a_new_tab_and_a_popup_send_their_first_request_as_soon_as_on_retail_e2e as case
    from _servers import LocalServer

    rest_s = 2 if parts.SMOKE else parts.REST_S
    now_arm = [None]
    told = b"new BroadcastChannel('opening').postMessage(seq);"
    assert case.PAGE.count(told) == 1, "the page of the test changed"
    when = {}
    case.PAGE = case.PAGE.replace(told, b"""const nav = performance.getEntriesByType('navigation')[0];
  navigator.sendBeacon('/v', JSON.stringify({run: 'v', when: [new URLSearchParams(location.search).get('run'), seq, performance.timeOrigin,
    nav.requestStart], values: {opener: !!window.opener, name: window.name,
    referrer: document.referrer.replace(/:\\d+/, '').replace(/run=[\\w-]+/, ''), history: history.length, inner: [innerWidth, innerHeight],
    outer: [outerWidth, outerHeight], visibility: document.visibilityState, focus: document.hasFocus(), navigation: performance.getEntriesByType('navigation')[0].type}}));
  """ + told)

    class Handler(case.Handler):
        def do_GET(self):
            super().do_GET()
            if self.path.startswith("/p?"):
                form = re.search(r"form=(\w+)", self.path).group(1)
                parts.seen(now_arm[0], {"%s headers" % form: [[name, plain(value)] for name, value in self.headers.items()]})

        def do_POST(self):
            if self.path == "/v":
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                parts.seen(now_arm[0], data["values"], "opened ")
                when[data["when"][0], data["when"][1]] = data["when"][2:]
                return self._answer(204)
            return super().do_POST()

    class RestedOurs(case.Ours):
        async def __aenter__(self):
            await super().__aenter__()
            await asyncio.sleep(rest_s)
            return self

    class RestedRetail(case.Retail):
        """The retail of the test with a profile used once before, and a rest after the address."""

        async def __aenter__(self):
            import subprocess

            import third_load

            prefs = dict(third_load.USED)
            prefs.update(case.PROFILE_PREFS)
            prefs.update(case.GESTURE_NEVER_EXPIRES)
            prefs.update({"widget.windows.window_occlusion_tracking.enabled": False})
            prefs.pop("marionette.port")
            if parts.WINDOWS:
                prefs["browser.link.open_newwindow.override.external"] = 1
            release = third_load.Release(case.retail_executable(), prefs)
            await third_load.warm_up(release, prefs)
            release.write(prefs)
            self.profile = release.profile
            window = {"screenX": str(self.shape[0]), "screenY": str(self.shape[1]), "width": str(self.shape[2]),
                      "height": str(self.shape[3]), "sizemode": "normal"}
            Path(self.profile, "xulstore.json").write_text(
                json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": window}}), encoding="utf-8")
            env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1")
            firefox = [case.retail_executable(), "-profile", self.profile]
            start = firefox if parts.WINDOWS else [case.retail_executable(), "-no-remote", "-profile", self.profile, self.url]
            self.process = subprocess.Popen(start, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            start_new_session=not parts.WINDOWS)
            if parts.WINDOWS:
                await asyncio.sleep(case.HANDOVER_S)
                subprocess.run([*firefox, "-url", self.url], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            await asyncio.sleep(rest_s)
            return self

    if parts.SMOKE:
        case.PER_FORM, case.WARMUP = 1, 1
    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/o?run=" % server.server_address[1]
    square = parts.orders(list(ARMS))[: 1 if parts.SMOKE else F430_BLOCKS]
    readings = [*case.FORMS, *(form + " " + label for form in case.FORMS for label in CUTS)]
    got = {phase: {name: {arm: [] for arm in ARMS} for name in readings} for phase in ("fresh", "rest")}

    async def phase_of(phase, ours, retail, keys):
        shape = None
        for index, order in enumerate(square):
            for arm in order:
                if arm in failed.arms:
                    continue
                run = "%s-%s-%d" % (arm, phase, index)
                now_arm[0] = arm
                try:
                    if arm == "retail":
                        browser = retail(url + run, shape)
                    else:
                        copies = Path(os.environ["VARIANTS_DIR"])
                        os.environ["INVISIBLE_SEAL_FILE"] = str(copies / (parts.COPY[arm] + ".seal.json"))
                        browser = ours(url + run, parts.binary_of(parts.COPY[arm]))
                    times, where = await case.block(browser, keys, run)
                    if arm == "ours" and shape is None:
                        shape = where
                    parts.seen(arm, {"window of the opener": where})
                    cuts = {}
                    for (name, seq), (origin, asked) in list(when.items()):
                        if name != run or seq < case.WARMUP or (name, seq) not in case.ARRIVED:
                            continue
                        arrived, down = case.ARRIVED[name, seq]
                        cut = cuts.setdefault(case.FORMS[seq % len(case.FORMS)], ([], [], []))
                        for part, value in zip(cut, (origin - down, asked, arrived - origin - asked)):
                            part.append(value)
                    for form, three in cuts.items():
                        for label, values in zip(CUTS, three):
                            got[phase][form + " " + label][arm].append(case.middle(values))
                    for form, values in times.items():
                        got[phase][form][arm].append(case.middle(values))
                except Exception as error:  # noqa: BLE001  one arm that fails leaves the others
                    failed.add(arm, error)
        for form in readings:
            for arm in ARMS:
                values = got[phase][form][arm]
                if values:
                    parts.row(kind="arm", scenario=scene, machine=machine, phase=phase, arm=arm, reading=form,
                              n=len(values), middle=round(statistics.median(values), 3))
                    parts.row(kind="raw", scenario=scene, machine=machine, phase=phase, arm=arm, reading=form,
                              values=[round(v, 2) for v in values])

    def both(keys):
        asyncio.run(phase_of("fresh", case.Ours, case.Retail, keys))
        asyncio.run(phase_of("rest", RestedOurs, RestedRetail, keys))

    try:
        if parts.WINDOWS:
            both(case.WindowsKeys())
        else:
            from _os_focus import a_display_of_its_own
            from _x_window_frame import a_window_manager

            with pytest.MonkeyPatch.context() as patch, a_display_of_its_own(patch, "%dx%dx24" % case.SCREEN) as display, a_window_manager(display):
                keys = case.XKeys()
                try:
                    both(keys)
                finally:
                    keys.close()
    finally:
        server.shutdown()
        server.server_close()
    return [arm for arm in ARMS if not all(got["rest"][form][arm] for form in case.FORMS)]


# --- the table ----------------------------------------------------------------------------------------------------

#: The readings that not every arm is read on, and the arms that are.
ARMS_BY_READING = {}


def report(folder):
    cells, others = {}, []
    for path in sorted(Path(folder).rglob("probe.log")):
        for line in path.read_text("utf-8", "replace").splitlines():
            if not line.startswith("TRIAL "):
                continue
            item = json.loads(line[6:])
            if item.get("kind") == "arm":
                key = (item["scenario"], item["leg"], item["phase"], item["reading"])
                cells.setdefault(key, {}).setdefault(item["machine"], {})[item["arm"]] = item["middle"]
            elif item.get("kind") in ("error", "values", "values-check", "process", "check", "note", "heard"):
                others.append(item)
    for key, machines in sorted(cells.items()):
        arms = ARMS_BY_READING.get(key[-1], ARMS)
        whole = [m for _, m in sorted(machines.items()) if all(arm in m for arm in arms)]
        if not whole:
            continue
        base = statistics.fmean(m["retail"] for m in whole)
        texts = []
        for name, a, b in PAIRS:
            if a not in arms or b not in arms:
                continue
            difference = statistics.fmean(m[a] - m[b] for m in whole)
            same = abs(difference) < 1.0 or abs(difference) < 0.05 * abs(base)
            texts.append("%s %+.2f ms %+.1f%% %s [%s]" % (name, difference, 100 * difference / base if base else 0.0,
                                                          "uguale" if same else "DIVERSO", ", ".join("%+.2f" % (m[a] - m[b]) for m in whole)))
        print("LINE %s %s %s %s | retail %.2f | %s" % (*key, base, " | ".join(texts)))
    for item in others:
        if item.get("kind") != "note" or item.get("arms_failed") or item.get("red") or item.get("arms_without_a_number"):
            print(item["kind"], json.dumps(item, separators=(",", ":"))[:900])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=SCENES)
    parser.add_argument("--machine", type=int, default=1)
    parser.add_argument("--report", default="")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.report:
        report(args.report)
        return
    parts.SMOKE = args.smoke
    scenes = {"short-same": short_same, "f430": f430}
    run = scenes.get(args.scenario) or (parts.f290 if args.scenario.startswith("f290") else parts.long_page)
    failed = parts.Failed(args.scenario, args.machine)
    try:
        without = run(args.scenario, args.machine, failed)
    except BaseException as error:  # noqa: BLE001
        parts.row(kind="error", scenario=args.scenario, machine=args.machine, arm="all",
                  error=parts.told(error))
        without = ["all"]
    differ = parts.values_rows(args.scenario, args.machine)
    parts.row(kind="note", scenario=args.scenario, machine=args.machine, arms_without_a_number=without,
              arms_failed=sorted(failed.arms), red=parts.RED, values_differ=differ)
    sys.stdout.flush()
    broken = bool(without or failed.arms)
    os._exit(1 if broken or (not args.smoke and (parts.RED or differ)) else 0)


if __name__ == "__main__":
    main()
