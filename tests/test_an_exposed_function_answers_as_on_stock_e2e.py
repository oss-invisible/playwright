"""`page.expose_function` reads its arguments and builds its answers as stock Playwright's own Firefox does, and the page-visible
differences are the ones declared here.

Ours makes the function on the privileged side (`juggler/content/ExposedFunctions.js`), so no JavaScript of the driver runs in the
page's world. What a call reads of the page's values (its getters, `toJSON`, proxy traps, in the order they run), what Python receives
of them and what the page receives of a Python result must be what stock Playwright does with the same page.

The same document runs on stock Playwright's Firefox first and on ours second, driven by the clients of each, and the two records are
compared. The document's own timer makes the calls: an evaluate of the client would leave frames and builtins of its own in them.

THE DECLARED DIFFERENCES, each asserted on both sides so that it is red when it goes away or changes:

* the function is a function of the browser: `name` is the exposed name (stock: ``""``) and `toString` says native code;
* a call returns a promise of the page's original `Promise` (stock: of whatever the page put on `window.Promise`);
* the error a call rejects with has no `stack` of the driver's (stock: the Python traceback).
stock-test: tests/test_an_exposed_function_answers_as_on_stock_e2e.py::test_the_function_differs_from_stock_only_as_declared

Known-bad input: a serializer that reads a property stock does not read, or in another order, or that builds a Date, a RegExp or an
Error differently -> the two records differ.
"""
from __future__ import annotations

import datetime
import math
import re
from urllib.parse import ParseResult, urlparse

import pytest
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
console.log('done'); }, 0);
</script>
""" % len(RESULTS)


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


def _session(browser, url):
    """What the document read and received, and what Python received of it, on ``browser``."""
    page = browser.new_page()
    taken = []
    page.expose_function("take", lambda *args: taken.append([_canon(a) for a in args]))
    page.expose_function("give", lambda i: RESULTS[i])
    page.expose_function("fail", _fail)
    with page.expect_console_message(lambda message: message.text == "done"):
        page.goto(url, wait_until="load")
    record, failed = page.evaluate("[window.record || null, window.failed || null]")
    assert failed is None and record is not None, failed
    record["same"]["taken"] = taken
    return record


@pytest.fixture(scope="module")
def both(firefox_binary, tmp_path_factory):
    """(stock's record, ours), the same document."""
    from invisible_playwright import InvisiblePlaywright

    document = tmp_path_factory.mktemp("twin") / "twin.html"
    document.write_text(PAGE, encoding="utf-8")
    url = document.as_uri()

    def on_stock():
        with stock_client()() as p:
            browser = p.firefox.launch()
            try:
                return _session(browser, url)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
        ours = _session(browser, url)
    return stock, ours


def test_a_call_reads_and_answers_as_on_stock(both):
    stock, ours = both
    differences = ["%s: stock %r, ours %r" % (key, stock["same"][key], ours["same"][key])
                   for key in stock["same"] if stock["same"][key] != ours["same"][key]]
    assert not differences, "\n".join(differences)


def test_the_function_differs_from_stock_only_as_declared(both):
    stock, ours = both
    stock, ours = stock["declared"], ours["declared"]
    assert stock["name"] == "" and ours["name"] == "take", (stock["name"], ours["name"])
    assert "[native code]" not in stock["source"], stock["source"]
    assert ours["source"] == "function take() {\n    [native code]\n}", ours["source"]
    assert stock["promise"] == ["Replaced", False] and ours["promise"] == ["Promise", True], (stock["promise"], ours["promise"])
    assert stock["rejectionKeys"] == ["name", "stack"] and "File " in stock["rejectionStack"], stock
    assert ours["rejectionKeys"] == ["name"] and "File " not in ours["rejectionStack"], ours
