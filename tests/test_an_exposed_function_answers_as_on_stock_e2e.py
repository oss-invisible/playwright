"""`page.expose_function` reads its arguments and builds its answers as stock Playwright's own Firefox does, and the page-visible
differences are the ones declared here.

Ours makes the function on the privileged side (`juggler/content/ExposedFunctions.js`), so no JavaScript of the driver runs in the
page's world. What a call reads of the page's values (its getters, `toJSON`, proxy traps, in the order they run), what Python receives
of them and what the page receives of a Python result must be what stock Playwright does with the same page.

The same document runs on stock Playwright's Firefox first and on ours second, driven by the clients of each, and the two records are
compared. The document's own timer makes the calls: an evaluate of the client would leave frames and builtins of its own in them.
It runs twice: as a top document, and as a frame of another site (served from another host, in a process of its own in ours), where it
must read the same. Workers (one of the top page's site, one of the frame's) find none of the three functions, on stock and on ours:
the globals the client asks for are the documents' only.

THE DECLARED DIFFERENCES, each asserted on both sides so that it is red when it goes away or changes:
stock-test: tests/test_an_exposed_function_answers_as_on_stock_e2e.py::test_the_function_differs_from_stock_only_as_declared

* the function is a function of the browser: `name` is the exposed name (stock: ``""``) and `toString` says native code;
* a call returns a promise of the page's original `Promise` (stock: of whatever the page put on `window.Promise`);
* the error a call rejects with has no `stack` of the driver's (stock: the Python traceback).

Known-bad input: a serializer that reads a property stock does not read, or in another order, or that builds a Date, a RegExp or an
Error differently -> the two records differ.
"""
from __future__ import annotations

import datetime
import math
import re
from urllib.parse import ParseResult, urlparse

import _reference_profile
import pytest
from _fission_frames import Sites, assert_other_process, wait_frame
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

_CYCLE = [1]
_CYCLE.append(_CYCLE)

#: What `give(i)` answers, one value of each kind the client can send.
RESULTS = [
    datetime.datetime(2020, 1, 2, 3, 4, 5, 6000, tzinfo=datetime.timezone.utc),
    float("nan"), float("inf"), float("-inf"), -0.0, 2 ** 64, None, True, 1.5, "é 😀",
    [1, [2, {"a": "b"}]], {"a": [1, {"b": None}], "__proto__": 1}, {}, [],
    re.compile("a+b"), urlparse("http://example.test/p?q=1#h"), ValueError("as a value"), _CYCLE,
]

PAGE = """<!doctype html><title>stock twin</title><body><div id=d>x</div>
<script>
setTimeout(async () => { try {
    const log = [];
    const getter = {get bad() { log.push('bad'); throw new Error('x'); }, get ok() { log.push('ok'); return 1; }};
    const jsonEmpty = Object.create({toJSON() { log.push('toJSON of an empty object'); return {z: 1}; }});
    const jsonKeys = {a: 1, toJSON() { log.push('toJSON of keys'); return 5; }};
    const proxy = new Proxy({x: 1, y: 2}, {
        get(t, k) { log.push('get ' + String(k)); return Reflect.get(t, k); },
        ownKeys(t) { log.push('ownKeys'); return Reflect.ownKeys(t); },
        getOwnPropertyDescriptor(t, k) { log.push('gopd ' + String(k)); return Reflect.getOwnPropertyDescriptor(t, k); },
        getPrototypeOf(t) { log.push('getPrototypeOf'); return Reflect.getPrototypeOf(t); },
        has(t, k) { log.push('has ' + String(k)); return Reflect.has(t, k); },
    });
    const cycle = {list: [1]}; cycle.self = cycle; cycle.list.push(cycle.list);
    await take(new Date(Date.UTC(2020, 0, 2, 3, 4, 5, 6)), new Date(NaN), NaN, -0, Infinity, -Infinity, undefined, null, 1.5, true, 'é 😀');
    await take(123n, -(2n ** 70n), /a+b/gi, new RangeError('boom'), new Map([[1, 2]]), new Set([1]), Symbol('s'), () => 1, [1, , 3]);
    await take(new Uint8Array([1, 2, 250]), new Uint8ClampedArray([300]), new Int16Array([-5, 300]), new Float64Array([1.5, -0]),
               new BigInt64Array([-1n, 5n]));
    await take(cycle);
    await take(getter);
    await take(jsonEmpty, jsonKeys);
    await take(proxy);
    await take(document, window, document.body, new URL('http://example.test/a?b=1#c'), JSON.parse('{"__proto__": 1, "a": 2}'),
               {f: () => 1, u: undefined});

    const describe = (v, seen = new Set()) => {
        if (typeof v === 'number') return 'number ' + (Object.is(v, -0) ? '-0' : String(v));
        if (v === null || typeof v !== 'object') return typeof v + ' ' + String(v);
        if (seen.has(v)) return 'seen';
        seen.add(v);
        const tag = Object.prototype.toString.call(v);
        const what = [tag, Object.getPrototypeOf(v) === (window[tag.slice(8, -1)] || {}).prototype];
        if (v instanceof Date) what.push(v.toISOString());
        else if (v instanceof URL) what.push(v.href);
        else if (v instanceof Error) what.push(v.name, v.message, String(v.stack), Object.keys(v));
        else for (const k of Object.keys(v)) what.push(k, describe(v[k], seen));
        return what;
    };
    const results = [];
    for (let i = 0; i < %d; i++) results.push(describe(await give(i)));

    const rejection = await fail().then(() => null, e => e);
    const descriptor = Object.getOwnPropertyDescriptor(window, 'take');
    const same = {
        type: typeof take,
        order: Object.keys(window).filter(k => ['take', 'give', 'fail'].includes(k)),
        descriptor: [descriptor.writable, descriptor.enumerable, descriptor.configurable],
        own: Reflect.ownKeys(take).map(String),
        length: take.length,
        prototype: Object.getPrototypeOf(take) === Function.prototype,
        rejection: [rejection instanceof Error, Object.getPrototypeOf(rejection) === Error.prototype, rejection.name, rejection.message],
        log,
        results,
    };
    const Original = Promise;
    window.Promise = class Replaced extends Original {};
    const call = take();
    window.Promise = Original;
    await call;
    const declared = {
        name: take.name,
        source: String(take),
        promise: [call.constructor.name, Object.getPrototypeOf(call) === Original.prototype],
        rejectionKeys: Object.keys(rejection),
        rejectionStack: String(rejection.stack),
    };
    window.record = {same, declared};
} catch (e) { window.failed = String(e) + ' | ' + e.stack; }
if (parent === window) console.log('done');
else parent.postMessage({kind: 'record', record: window.record || null, failed: window.failed || null}, '*');
}, 0);
</script>
""" % len(RESULTS)

#: Appended to PAGE when it is the frame of another site: what the frame's own worker finds goes to the top page.
FRAME_WORKER = """<script>
const worker = new Worker('/worker.js');
worker.onmessage = (e) => parent.postMessage({kind: 'worker', worker: e.data}, '*');
worker.onerror = (e) => parent.postMessage({kind: 'worker', worker: {error: e.message}}, '*');
</script>
"""

#: What a worker finds of the three functions.
WORKER = """postMessage({types: [typeof take, typeof give, typeof fail], names: ['take', 'give', 'fail'].filter(n => n in self)});"""

#: The top page, of another site than its frame: it collects what the frame read, what the frame's worker found and what its own found.
TOP = """<!doctype html><title>stock twin, two sites</title><body>
<script>
const got = {};
const report = () => { if (got.frame && got.frameWorker && got.topWorker) { window.seen = got; console.log('done'); } };
addEventListener('message', (e) => {
    if (e.data.kind === 'record') got.frame = e.data; else got.frameWorker = e.data.worker;
    report();
});
const worker = new Worker('/worker.js');
worker.onmessage = (e) => { got.topWorker = e.data; report(); };
worker.onerror = (e) => { got.topWorker = {error: e.message}; report(); };
</script>
<iframe src="%s"></iframe>
"""


def _canon(value, seen=None):
    """A value Python received, as something two clients can be compared by: kind, content, and the places a cycle closes."""
    seen = [] if seen is None else seen
    if isinstance(value, float):
        return ("float", "nan" if math.isnan(value) else repr(value))
    if value is None or isinstance(value, (bool, int, str)):
        return (type(value).__name__, value)
    if isinstance(value, datetime.datetime):
        return ("datetime", value.isoformat())
    if isinstance(value, ParseResult):
        return ("url", value.geturl())
    if isinstance(value, Exception):
        return ("error", getattr(value, "name", None), getattr(value, "message", str(value)),
                str(getattr(value, "stack", "")).split("\n")[0])
    for n, known in enumerate(seen):
        if known is value:
            return ("seen", n)
    seen.append(value)
    if isinstance(value, dict):
        return ("dict", [(k, _canon(v, seen)) for k, v in value.items()])
    if isinstance(value, (list, tuple)):
        return ("list", [_canon(v, seen) for v in value])
    return (type(value).__name__, repr(value))


def _fail():
    raise ValueError("python said no")


def _expose(page):
    """The three functions of every document here; returns what Python receives of ``take``."""
    taken = []
    page.expose_function("take", lambda *args: taken.append([_canon(a) for a in args]))
    page.expose_function("give", lambda i: RESULTS[i])
    page.expose_function("fail", _fail)
    return taken


def _session(browser, url):
    """What the document read and received, and what Python received of it, on ``browser``."""
    page = browser.new_page()
    taken = _expose(page)
    with page.expect_console_message(lambda message: message.text == "done"):
        page.goto(url, wait_until="load")
    record, failed = page.evaluate("[window.record || null, window.failed || null]")
    assert failed is None and record is not None, failed
    record["same"]["taken"] = taken
    return record


def _two_sites_session(browser, sites, prove_other_process):
    """What the document read as a frame of another site and Python received of it, and what the workers of both sites found."""
    page = browser.new_page()
    taken = _expose(page)
    with page.expect_console_message(lambda message: message.text == "done"):
        page.goto(sites.url("A", "/top.html"), wait_until="load")
    seen = page.evaluate("window.seen")
    if prove_other_process:
        assert_other_process(page.main_frame, wait_frame(page, sites.origin["B"], "/frame.html"))
    record, failed = seen["frame"]["record"], seen["frame"]["failed"]
    assert failed is None and record is not None, failed
    record["same"]["taken"] = taken
    return {"record": record, "workers": {"top": seen["topWorker"], "frame": seen["frameWorker"]}}


def _on_both(firefox_binary, session):
    """(``session(browser, is_ours)`` on stock's Firefox, the same on ours), each driven by its own client."""
    from invisible_playwright import InvisiblePlaywright

    def on_stock():
        with stock_client()() as p:
            browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return session(browser, False)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
        ours = session(browser, True)
    return stock, ours


@pytest.fixture(scope="module")
def both(firefox_binary, tmp_path_factory):
    """(stock's record, ours), the same document."""
    document = tmp_path_factory.mktemp("twin") / "twin.html"
    document.write_text(PAGE, encoding="utf-8")
    url = document.as_uri()
    return _on_both(firefox_binary, lambda browser, _: _session(browser, url))


@pytest.fixture(scope="module")
def two_sites(firefox_binary):
    """(stock's, ours): the same document as a frame of another site, and the workers of both sites."""
    with Sites() as sites:
        sites.route("A", "/top.html", TOP % sites.url("B", "/frame.html"))
        sites.route("B", "/frame.html", PAGE + FRAME_WORKER)
        for site in ("A", "B"):
            sites.route(site, "/worker.js", WORKER, ctype="text/javascript")
        # The proof that the frame has a process of its own is asked of ours only: stock Playwright keeps both sites in one.
        return _on_both(firefox_binary, lambda browser, is_ours: _two_sites_session(browser, sites, is_ours))


def _assert_the_same(stock, ours):
    differences = ["%s: stock %r, ours %r" % (key, stock[key], ours[key]) for key in stock if stock[key] != ours[key]]
    assert not differences, "\n".join(differences)


def _assert_only_as_declared(stock, ours):
    assert stock["name"] == "" and ours["name"] == "take", (stock["name"], ours["name"])
    assert "[native code]" not in stock["source"], stock["source"]
    assert ours["source"] == "function take() {\n    [native code]\n}", ours["source"]
    assert stock["promise"] == ["Replaced", False] and ours["promise"] == ["Promise", True], (stock["promise"], ours["promise"])
    assert stock["rejectionKeys"] == ["name", "stack"] and "File " in stock["rejectionStack"], stock
    assert ours["rejectionKeys"] == ["name"] and "File " not in ours["rejectionStack"], ours


def test_a_call_reads_and_answers_as_on_stock(both):
    stock, ours = both
    _assert_the_same(stock["same"], ours["same"])


def test_the_function_differs_from_stock_only_as_declared(both):
    stock, ours = both
    _assert_only_as_declared(stock["declared"], ours["declared"])


def test_in_a_frame_of_another_site_a_call_reads_and_answers_as_on_stock(two_sites):
    stock, ours = two_sites
    _assert_the_same(stock["record"]["same"], ours["record"]["same"])
    _assert_only_as_declared(stock["record"]["declared"], ours["record"]["declared"])


def test_no_worker_of_either_site_has_the_exposed_functions_as_on_stock(two_sites):
    stock, ours = two_sites
    nothing = {"types": ["undefined"] * 3, "names": []}
    assert stock["workers"] == ours["workers"] == {"top": nothing, "frame": nothing}, (stock["workers"], ours["workers"])
