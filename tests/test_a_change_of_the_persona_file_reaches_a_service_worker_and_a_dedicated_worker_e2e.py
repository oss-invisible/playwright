"""A change of the persona file reaches the workers of a page as it reaches the page: one ``languagechange`` per new list, and a GPU that is never half of two.

The file is ``persona.json`` of the profile of the session (`invisible_core.persona_file`); the browser looks at it every second and applies a change of the
values a person may change while it runs. These two tests read the change from the pages' side only, in the places a site reads it.

1. ``languagechange`` in a service worker. Retail Firefox tells every worker of every process when ``intl.accept_languages`` changes
   (``RuntimeService::UpdateAllWorkerLanguages``), service workers included: the worker's ``navigator.languages`` has the new list and its
   ``languagechange`` fires ONCE, and the page's ``window`` hears ONE too. A change that moves no language (the zone) fires none. A second new list is a
   second event, never more. The page reads the worker's list and its count of events through a ``MessageChannel`` it opens for each question; the marker
   that a zone change is applied is the zone the page itself reads, and only then is the count read.
2. The GPU a dedicated worker reads across a change. A worker draws on an ``OffscreenCanvas('webgl')`` made BEFORE the change and reads, over and over,
   the unmasked renderer, the unmasked vendor, ten integer limits and the renderer once more; each read is one JS turn and the next is a task of a
   ``MessageChannel`` (no clock). The change of the file gives the GPU of ANOTHER machine of the pool, whole. The reads that a change does not cut (the
   renderer at their start and at their end is the same) are exactly the old GPU's or exactly the new one's, never a name with the limits of the other;
   a read that began on one GPU and ended on the other is cut by the change, and every one of its values still belongs to one of the two, the old ones
   first. No whole read of the old GPU comes after a whole read of the new one. A worker born after the change reads the new GPU whole, and it is the one
   the first worker settled on.
3. The same GPU on retail Firefox in the same window of time. Retail Firefox 159 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip) runs the same page and the same worker while the file of ours
   changes: at the start of the window it reads the GPU of its machine (a worker born then, and a worker that loops), at the end of the window it reads it again, and a retail Firefox has no file to
   change, so every one of its reads is the same: ONE value. Ours reads TWO, the old GPU and then the new one. The declared difference from retail (the decision wrapper-18) is exactly that, and
   the test is red when ours reads one (the difference is gone) and when retail reads two (the reference is broken: no finding about ours).
   stock-test: tests/test_a_change_of_the_persona_file_reaches_a_service_worker_and_a_dedicated_worker_e2e.py::test_the_gpu_a_dedicated_worker_reads_is_never_half_of_two_across_a_change_of_the_file
"""
from __future__ import annotations

import json

import pytest

import _retail_reference as retail
from _persona_live import DEADLINE_S, LIMITS, another_gpu, edit, launched_values, other_than_born, serving
from _session_end import EndingPlaywright
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: A machine that has another GPU of the pool to change to live: the core refuses one whose device does not decode AV1 as its own does, and the
#: machine of seed 43 (a card without AV1) had none of another vendor.
SEED = 44

#: The values the file may name, in the order they are tried: the first two that are not the ones the launch wrote are used (``other_than_born``).
LISTS = (("it-IT", "it", "en-US", "en"), ("fr-FR", "fr", "en-US", "en"), ("de-DE", "de", "en-US", "en"), ("es-ES", "es", "en-US", "en"))
ZONE_CANDIDATES = ("Asia/Tokyo", "Pacific/Auckland", "America/Chicago", "Europe/Berlin")

SERVICE_WORKER_PAGE = b"""<!doctype html><title>service worker</title>
<script>
window.__changes = 0;
window.addEventListener('languagechange', () => { window.__changes++; });
window.__ready = navigator.serviceWorker.register('/sw.js')
  .then(() => navigator.serviceWorker.ready)
  .then(registration => { window.__registration = registration; return true; });
function askTheServiceWorker() {
  return new Promise(resolve => {
    const channel = new MessageChannel();
    channel.port1.onmessage = event => resolve(event.data);
    window.__registration.active.postMessage({cmd: 'report'}, [channel.port2]);
  });
}
</script>"""

SERVICE_WORKER = b"""
const instance = Math.random().toString(36).slice(2);
let changes = 0;
self.addEventListener('install', event => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(clients.claim()));
self.addEventListener('languagechange', () => { changes++; });
self.addEventListener('message', event => {
  event.ports[0].postMessage({instance, languages: Array.from(navigator.languages), language: navigator.language, changes});
});
"""

PAGE_STATE = "() => ({languages: Array.from(navigator.languages), changes: window.__changes})"
ZONE = "() => Intl.DateTimeFormat().resolvedOptions().timeZone"


def _persona(launch_dir, firefox_binary):
    return EndingPlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False,
                                profile_dir=launch_dir)


def test_a_service_worker_hears_one_languagechange_for_each_new_list_and_none_for_a_zone(firefox_binary, tmp_path):
    profile = tmp_path / "profile"
    routes = {"/": ("text/html", SERVICE_WORKER_PAGE), "/sw.js": ("application/javascript", SERVICE_WORKER)}
    with serving(routes) as base, _persona(profile, firefox_binary) as context:
        page = context.new_page()
        page.goto(base + "/", timeout=30_000)
        page.wait_for_function("() => window.__ready", timeout=DEADLINE_S * 1000)
        def pump():
            page.wait_for_timeout(50)       # lets the events of the client be read; the deadline is the only clock

        seen = {}

        def look():
            seen["page"] = page.evaluate(PAGE_STATE)
            seen["worker"] = page.evaluate("() => askTheServiceWorker()")
            return seen

        def same_worker():
            assert seen["worker"]["instance"] == first_instance, (
                "the service worker was stopped and started again between two reads (its count of events begins again): %r" % (seen,))

        def has_the_list(languages, events):
            """The page and the worker read this list, and each has heard the events a retail Firefox gives them by now."""
            look()
            return all(seen[who]["languages"] == list(languages) and seen[who]["changes"] >= events for who in ("page", "worker"))

        def has_the_zone(zone):
            return page.evaluate(ZONE) == zone

        before = launched_values(profile)
        # THE LAUNCH'S OWN VALUES ARE NOT KNOWN IN ADVANCE: with no ``timezone=`` the zone is the one of the exit the launch measures (``_geo.prepare_session_geo``), and the
        # language lists come from the session. The values the file is about to name are chosen among candidates, none of them the one the launch wrote, and that is
        # asserted (with the two values in the message) before the first change: a change to the value already there would move nothing.
        first = other_than_born("language list", before.languages, LISTS)
        second = other_than_born("language list", before.languages, LISTS, apart=(first,))
        zone_one = other_than_born("zone", before.timezone, ZONE_CANDIDATES)
        zones = (zone_one, other_than_born("zone", before.timezone, ZONE_CANDIDATES, apart=(zone_one,)))
        look()
        first_instance = seen["worker"]["instance"]
        assert seen["page"] == {"languages": list(before.languages), "changes": 0}, seen
        assert (seen["worker"]["languages"], seen["worker"]["changes"]) == (list(before.languages), 0), seen

        edit(profile, languages=first)
        assert wait_until(lambda: has_the_list(first, 1), DEADLINE_S, pump), (
            "the page and its service worker did not both read the new list and hear a languagechange: last read %r" % (seen,))
        same_worker()
        assert (seen["page"]["changes"], seen["worker"]["changes"]) == (1, 1), "a new list is ONE languagechange in the page and ONE in the worker: %r" % (seen,)
        assert seen["worker"]["language"] == first[0], seen

        edit(profile, timezone=zones[0])           # no language moves: no event, in the page or in the worker
        assert wait_until(lambda: has_the_zone(zones[0]), DEADLINE_S, pump), "the page did not read the zone of the file: %s" % page.evaluate(ZONE)
        look()
        same_worker()
        assert (seen["page"]["languages"], seen["worker"]["languages"]) == (list(first), list(first)), seen
        assert (seen["page"]["changes"], seen["worker"]["changes"]) == (1, 1), "a change of the zone is no languagechange: %r" % (seen,)

        edit(profile, languages=second)
        assert wait_until(lambda: has_the_list(second, 2), DEADLINE_S, pump), (
            "the page and its service worker did not both read the second list and hear a second languagechange: last read %r" % (seen,))
        same_worker()
        assert (seen["page"]["changes"], seen["worker"]["changes"]) == (2, 2), "a second list is a SECOND languagechange, never more: %r" % (seen,)

        edit(profile, timezone=zones[1])           # the last change of the file: what was sent before it has been heard by now
        assert wait_until(lambda: has_the_zone(zones[1]), DEADLINE_S, pump), "the page did not read the second zone of the file: %s" % page.evaluate(ZONE)
        look()
        same_worker()
        assert (seen["page"]["changes"], seen["worker"]["changes"]) == (2, 2), "an event came after the lists were settled: %r" % (seen,)


# --- 2. the GPU a worker reads ---------------------------------------------------------------------------------------------------------------------------
GPU_PAGE = b"""<!doctype html><title>gpu</title>
<script>
function ask(worker, message) {
  return new Promise((resolve, reject) => {
    const hear = event => {
      if (event.data.reply !== message.cmd) return;
      worker.removeEventListener('message', hear);
      resolve(event.data);
    };
    worker.addEventListener('message', hear);
    worker.addEventListener('error', event => reject(new Error('worker error: ' + event.message)));
    worker.postMessage(message);
  });
}
// the answer of a promise, read by a driver that cannot wait for one (the retail browser is driven through Marionette, which reads a value, not a promise)
window.__take = function (promise) {
  window.__answer = null;
  promise.then(answer => { window.__answer = answer; }, error => { window.__answer = {failure: String(error)}; });
  return true;
};
window.looping = new Worker('/gpu-worker.js');
window.born = async function () {
  const worker = new Worker('/gpu-worker.js');
  try { return await ask(worker, {cmd: 'once'}); } finally { worker.terminate(); }
};
</script>"""

GPU_WORKER = """
const LIMITS = %s;
function open() {
  const gl = new OffscreenCanvas(32, 32).getContext('webgl');
  if (!gl) throw new Error('no webgl context');
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  if (!ext) throw new Error('no WEBGL_debug_renderer_info');
  return {gl, ext};
}
// one read: the renderer, the vendor, the limits, and the renderer once more (a read that a change cut says so by its two renderers)
function read(c) {
  const out = [String(c.gl.getParameter(c.ext.UNMASKED_RENDERER_WEBGL)), String(c.gl.getParameter(c.ext.UNMASKED_VENDOR_WEBGL))];
  for (const limit of LIMITS) out.push(c.gl.getParameter(limit));
  out.push(String(c.gl.getParameter(c.ext.UNMASKED_RENDERER_WEBGL)));
  return out;
}
let running = false, total = 0, failure = null;
const seen = new Map();
async function loop() {
  let c;
  try { c = open(); } catch (error) { failure = String(error); running = false; return; }
  const channel = new MessageChannel();
  const next = () => new Promise(resolve => { channel.port1.onmessage = () => resolve(); channel.port2.postMessage(0); });
  while (running) {
    const values = read(c);
    const key = JSON.stringify(values);
    const known = seen.get(key);
    if (known) { known.count++; known.last = total; } else seen.set(key, {values, count: 1, first: total, last: total});
    total++;
    await next();
  }
}
function summary(cmd) { return {reply: cmd, total, failure, seen: Array.from(seen.values())}; }
onmessage = event => {
  const cmd = event.data.cmd;
  if (cmd === 'once') {
    try { postMessage({reply: cmd, failure: null, values: read(open())}); } catch (error) { postMessage({reply: cmd, failure: String(error), values: null}); }
  } else if (cmd === 'loop') {
    running = true;
    loop();
    postMessage({reply: cmd, failure});
  } else if (cmd === 'report') {
    postMessage(summary(cmd));
  } else if (cmd === 'stop') {
    running = false;
    postMessage(summary(cmd));
  }
};
""" % json.dumps(list(LIMITS))


def _whole(values):
    return values[0] == values[-1]


def _problems(entries, old, new):
    """What is wrong with the reads of a worker that lived across the change from ``old`` to ``new`` (each a list: the renderer, the vendor, the limits,
    the renderer again). A read that was not cut is exactly one of the two; a read that was cut has each value from one of the two, the old ones first."""
    problems = []
    for entry in entries:
        values = entry["values"]
        if _whole(values):
            if values not in (old, new):
                problems.append("a whole read that is neither GPU (renderer, vendor, limits, renderer): %r, read %d times" % (values, entry["count"]))
            continue
        classes = []
        for index, value in enumerate(values):
            if old[index] == new[index]:
                continue
            if value == old[index]:
                classes.append("old")
            elif value == new[index]:
                classes.append("new")
            else:
                problems.append("a read cut by the change has a value of neither GPU at place %d: %r" % (index, values))
        if "new" in classes and "old" in classes[classes.index("new"):]:
            problems.append("a read cut by the change has an old value after a new one: %r" % (values,))
    olds = [e for e in entries if e["values"] == old]
    news = [e for e in entries if e["values"] == new]
    if not olds or not news:
        problems.append("the loop did not read both GPUs whole: old %d new %d" % (len(olds), len(news)))
    elif max(e["last"] for e in olds) > min(e["first"] for e in news):
        problems.append("the old GPU was read whole again after the new one (last old read %d, first new read %d)" % (
            max(e["last"] for e in olds), min(e["first"] for e in news)))
    return problems


#: THE DECLARED DIFFERENCE (decision wrapper-18): what a page reads of the GPU across a change of the persona file, ours and retail's. Ours reads two values (the old GPU, then the new one), retail has no file and reads one.
#: stock-test: tests/test_a_change_of_the_persona_file_reaches_a_service_worker_and_a_dedicated_worker_e2e.py::test_the_gpu_a_dedicated_worker_reads_is_never_half_of_two_across_a_change_of_the_file
TWO, ONE = "two values", "one value"
DECLARED = {"ours": TWO, "retail": ONE}


def _retail_ask(driver, expression, what):
    """The answer of the promise ``expression`` (JavaScript of the retail page) once the page has it: ``window.__take`` keeps it in ``window.__answer`` and the driver reads that until it is there."""
    driver.eval("window.__take(%s)" % expression)
    got = []

    def answered():
        got[:] = [driver.eval("window.__answer")]
        return got[0] is not None

    if not wait_until(answered, DEADLINE_S, lambda: driver.wait_for_timeout(50)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail page gave no answer to %s within %d s" % (what, DEADLINE_S))
    return got[0]


def test_the_gpu_a_dedicated_worker_reads_is_never_half_of_two_across_a_change_of_the_file(firefox_binary, tmp_path):
    profile = tmp_path / "profile"
    routes = {"/": ("text/html", GPU_PAGE), "/gpu-worker.js": ("application/javascript", GPU_WORKER.encode("utf-8"))}
    with serving(routes) as base, _persona(profile, firefox_binary) as context, retail.RetailSession(retail.retail_executable(), 1.0) as session:
        page = context.new_page()
        page.goto(base + "/", timeout=30_000)
        def pump():
            page.wait_for_timeout(50)

        started = page.evaluate("() => ask(window.looping, {cmd: 'loop'})")
        assert not started["failure"], "the worker could not make its WebGL context: %s" % started["failure"]
        report = lambda: page.evaluate("() => ask(window.looping, {cmd: 'report'})")

        assert wait_until(lambda: report()["total"] >= 20, DEADLINE_S, pump), "the worker made no reads: %r" % (report(),)
        before = report()
        assert not before["failure"] and len(before["seen"]) == 1 and _whole(before["seen"][0]["values"]), (
            "before the change the worker reads ONE GPU, whole: %r" % (before["seen"],))
        old = before["seen"][0]["values"]

        # Retail Firefox, on the same page and the same worker, in the same window of time: its GPU at the start of the window, while ours still has the old one and the file has not changed.
        driver = retail.RetailDriver(session)
        driver.goto(base + "/")
        retail_started = _retail_ask(driver, "window.ask(window.looping, {cmd: 'loop'})", "the start of the looping worker")
        if retail_started["failure"]:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail worker could not make its WebGL context: %s" % retail_started["failure"])
        retail_report = lambda: _retail_ask(driver, "window.ask(window.looping, {cmd: 'report'})", "the report of the looping worker")
        if not wait_until(lambda: retail_report()["total"] >= 20, DEADLINE_S, lambda: driver.wait_for_timeout(50)):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail worker made no reads: %r" % (retail_report(),))
        retail_first = _retail_ask(driver, "window.born()", "a worker born at the start of the window")

        gpu = another_gpu(launched_values(profile))
        edit(profile, gpu=gpu)

        def settled():
            return any(_whole(e["values"]) and e["values"][0] != old[0] for e in report()["seen"])

        assert wait_until(settled, DEADLINE_S, pump), "the worker never read another renderer after the file named %r: %r" % (gpu.renderer, report()["seen"])
        born = page.evaluate("() => born()")
        assert not born["failure"], "a worker born after the change could not make its WebGL context: %s" % born["failure"]
        new = born["values"]
        assert _whole(new), "a worker born after the change read two renderers in one read: %r" % (new,)
        assert new[0] != old[0] and new[1] != old[1] and new[2:-1] != old[2:-1], (
            "the file names a GPU that a page can tell from the first, and the worker born after the change reads %r where the first read %r" % (new, old))
        # The end of the window: ours has settled on the new GPU; retail reads its own again, in a worker born now and in the one that has been looping since the start.
        retail_last = _retail_ask(driver, "window.born()", "a worker born at the end of the window")
        retail_final = _retail_ask(driver, "window.ask(window.looping, {cmd: 'stop'})", "the end of the looping worker")
        final = page.evaluate("() => ask(window.looping, {cmd: 'stop'})")
        page.evaluate("() => window.looping.terminate()")
        assert not final["failure"], final["failure"]
        problems = _problems(final["seen"], old, new)
        assert not problems, "%s (reads: %d, distinct: %r)" % ("; ".join(problems), final["total"], [e["values"] for e in final["seen"]])

        # What each of the two read across the window, against the declaration.
        failure = retail_first["failure"] or retail_last["failure"] or retail_final["failure"]
        if failure:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: a retail worker could not read the GPU: %s" % failure)
        retail_reads = {tuple(retail_first["values"]), tuple(retail_last["values"])} | {tuple(e["values"]) for e in retail_final["seen"]}
        seen = {"ours": TWO if len({tuple(e["values"]) for e in final["seen"] if _whole(e["values"])}) > 1 else ONE,
                "retail": TWO if len(retail_reads) > 1 else ONE}
        assert seen["retail"] == DECLARED["retail"], (
            "BROKEN CONTROL, no finding about ours: retail Firefox read %d GPUs across the window in which the file of ours changed (a retail browser has no such file): %r" % (len(retail_reads), sorted(retail_reads)))
        assert seen["ours"] == DECLARED["ours"], (
            "the declaration is out of date: ours read %s across the change of the file where the decision wrapper-18 declares two (retail read %s); take the declaration out of the decision and of this test: %r" % (
                seen["ours"], seen["retail"], [e["values"] for e in final["seen"]]))
