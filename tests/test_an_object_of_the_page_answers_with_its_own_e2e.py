"""[F644] An object of the page answers the caller's code with the properties the page finds on it, as with stock Playwright.

The caller's code reads objects the page made, and a few standard ones, on our browser and, with Playwright's own client, on
Playwright's own Firefox, in one run. Every reading is compared: the only readings that may differ are the ones `_declared`
names, each with what we say, and a declared reading that stops differing is red too.

Then what stays ours: what the caller's code takes from a standard object is the browser's, and the page does not count it.
"""
import json

import _reference_profile
import pytest
from _fission_frames import launch, new_page
from _stock_twin import stock_client
from test_a_handle_of_a_value_gives_its_value_e2e import NEWER_NAMES, OBJECTS, _listed, _read, _shown

pytestmark = pytest.mark.e2e

#: Every name of `m` is read. node, list, data, style, dom and lost are standard objects, the others are the page's.
PAGE = """<!doctype html><p id=p>x</p><script>
window.m = {
  plain: {a: 1, get g() { return 2; }}, waived: {wrappedJSObject: 4, a: 5}, shadow: {constructor: 1, toString: 2, hasOwnProperty: 3},
  bare: Object.assign(Object.create(null), {a: 1}), array: [1, 'x', {a: 1}], holes: [1,, 3], typed: new Uint8Array([1, 2]),
  big: new BigInt64Array(1), clamped: new Uint8ClampedArray([300]), buffer: new ArrayBuffer(2), view: new DataView(new ArrayBuffer(2)),
  fn: function f(a, b) {}, arrow: a => a, klass: class K { static s = 1; static m() {} }, bound: function g(a, b) {}.bind(null, 1),
  asyncfn: async function h() {}, gen: function* k() {}, error: new Error('x'), silent: new Error(),
  code: Object.assign(new Error('x'), {code: 5}), own: new (class Mine extends TypeError { constructor() { super('y'); this.own = 1; } })(),
  cause: new Error('x', {cause: 7}), aggregate: new AggregateError([1], 'z'), stacked: Object.assign(new Error('x'), {stack: 'mine'}),
  dom: new DOMException('m', 'AbortError'), date: new Date(0), regexp: /a/g, map: Object.assign(new Map([[1, 2]]), {a: 1}),
  set: new Set([1]), promise: Promise.resolve(1), instance: new (class { constructor() { this.a = 1; } get g() { return 2; } })(),
  symbol: {[Symbol('s')]: 1, a: 1}, frozen: Object.freeze({a: 1}), hidden: Object.defineProperty({a: 1}, 'h', {value: 1}),
  node: document.getElementById('p'), list: document.querySelectorAll('p'), data: document.getElementById('p').dataset,
  style: document.getElementById('p').style, args: (function () { return arguments; })(1, 2), boxed: Object(5), text: Object('ab'),
};
m.unnamed = function u(a) {}; delete m.unnamed.name; delete m.unnamed.length;
m.renamed = function u(a) {}; Object.defineProperty(m.renamed, 'name', {value: 'other', configurable: true});
m.node.mine = 5; m.lost = Array; m.proto = Object.getPrototypeOf(new (class { q() {} })());
window.shadowed = %s;
</script>""" % OBJECTS["shadowed names"]

READ = """name => {
  const o = window.m[name], out = {};
  const say = v => typeof v === 'object' && v !== null ? Object.prototype.toString.call(v) : typeof v === 'function' ? 'function' : String(v);
  const run = (what, f) => { try { out[what] = f(); } catch (e) { out[what] = 'THROWS ' + String(e); } };
  const ASKED = ['stack', 'message', 'name', 'length', 'prototype', 'fileName', 'lineNumber', 'cause', 'errors', 'wrappedJSObject',
    'constructor', 'a', '0', '7'];
  run('names', () => Object.getOwnPropertyNames(o).sort());
  run('keys', () => Object.keys(o));
  run('own keys', () => Reflect.ownKeys(o).map(String).sort());
  run('in', () => { const all = []; for (const k in o) all.push(k); return all.sort(); });
  run('has', () => ASKED.filter(k => Object.prototype.hasOwnProperty.call(o, k)));
  run('descriptors', () => Object.getOwnPropertyNames(o).sort().map(k => {
    const d = Object.getOwnPropertyDescriptor(o, k);
    if (!d) return [k, 'NONE', ''];
    return [k, d.get ? 'get' : say(d.value), (d.enumerable ? 'e' : '') + (d.configurable ? 'c' : '') + (d.writable ? 'w' : '')];
  }));
  run('json', () => String(JSON.stringify(o)));
  run('spread', () => Object.keys({...o}).sort());
  run('wrappedJSObject in', () => 'wrappedJSObject' in o);
  return out;
}"""

ERRORS = ("error", "silent", "code", "own", "cause", "aggregate", "stacked")

SEAL = """name => {
  try { Object.seal(window.m[name]); return Object.isSealed(window.m[name]); } catch (e) { return 'THROWS ' + String(e); }
}"""

#: The page counts its own querySelector and every read of `composed` that reaches its Object.prototype.
COUNTED = """<p>x<script>
window.hits = [0, 0];
const native = Document.prototype.querySelector;
Document.prototype.querySelector = function (selector) { window.hits[0] += 1; return native.call(this, selector); };
Object.defineProperty(Object.prototype, 'composed', {configurable: true, get() { window.hits[1] += 1; return false; }});
</script>"""

TAKEN = """() => {
  Object.getOwnPropertyDescriptor(Document.prototype, 'querySelector').value.call(document, 'p');
  new Event('x', {bubbles: true});
}"""


def _everything(page):
    out = {}
    page.goto("about:blank")
    page.set_content(PAGE)
    for name in page.evaluate("Object.keys(window.m)"):
        for what, value in page.evaluate(READ, name).items():
            out["%s | %s" % (name, what)] = value
    for name in ERRORS:
        _read(out, "%s | get_properties" % name, lambda name=name: _listed(page.evaluate_handle("n => window.m[n]", name)))
    _read(out, "error | get_property message", lambda: _shown(page.evaluate_handle("() => window.m.error").get_property("message")))
    _read(out, "shadowed names | get_properties", lambda: _listed(page.evaluate_handle("() => window.shadowed")))
    for prop in ("wrappedJSObject", "constructor", "toString", "missing"):
        _read(out, "shadowed names | get_property %s" % prop,
              lambda prop=prop: _shown(page.evaluate_handle("() => window.shadowed").get_property(prop)))
    for name in ERRORS:
        out["%s | sealed" % name] = page.evaluate(SEAL, name)
    page.set_content(COUNTED)
    page.evaluate(TAKEN)
    out["control | the page's querySelector and composed, counted"] = page.evaluate("hits")
    return out


#: What Firefox 162 gives an element's style that Playwright's build (151) does not have yet, each with and without the hyphens.
_DASHED = ("animation-range", "animation-range-end", "animation-range-start", "animation-timeline", "field-sizing", "font-width",
           "scroll-timeline", "scroll-timeline-axis", "scroll-timeline-name", "text-box", "text-box-edge", "text-box-trim",
           "timeline-scope", "view-timeline", "view-timeline-axis", "view-timeline-inset", "view-timeline-name")
NEWER_STYLE_NAMES = _DASHED + tuple(n.split("-")[0] + "".join(w.title() for w in n.split("-")[1:]) for n in _DASHED)


def _declared(cell, stock):
    """What we say where stock says something else, as a test of our reading; None where we say what it says."""
    # [B322] a standard object is read as the browser has it, and Mozilla's Xray describes a constructor's own values as
    # configurable and writable
    if cell == "lost | descriptors":
        return lambda ours: ours == [[name, value, "cw" if name in ("length", "name", "prototype") else flags]
                                     for name, value, flags in stock]
    # Firefox 162 against Playwright's 151
    if cell == "node | in":
        return lambda ours: ours == sorted(stock + list(NEWER_NAMES))
    if cell == "style | in":
        return lambda ours: ours == sorted(stock + list(NEWER_STYLE_NAMES))
    # [B322] what the caller's code takes is the browser's: stock takes the page's, and the page counts both
    if cell == "control | the page's querySelector and composed, counted":
        return lambda ours: ours == [0, 0]
    return None


def _wrong(stock, ours):
    out = []
    for cell in stock:
        declared = _declared(cell, stock[cell])
        if declared is None:
            good = json.dumps(stock[cell]) == json.dumps(ours.get(cell))
        else:
            good = cell in ours and declared(ours[cell]) and not declared(stock[cell])
        if not good:
            out.append([cell, stock[cell], ours.get(cell)])
    return out


def test_objects_of_the_page_read_as_stock_reads_them(firefox_binary, engine_at_least, record_property):
    engine_at_least("firefox-80")
    with stock_client()() as playwright:
        browser = playwright.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
        try:
            stock = _everything(browser.new_context().new_page())
        finally:
            browser.close()
    with launch(firefox_binary) as browser:
        ours = _everything(new_page(browser)[1])
    wrong = _wrong(stock, ours)
    record_property("readings", "%d %d" % (len(stock), len(ours)))
    record_property("cells wrong", json.dumps([cell for cell, _, _ in wrong]))
    record_property("wrong", json.dumps(wrong)[:20000])
    assert set(stock) == set(ours), sorted(set(stock) ^ set(ours))
    assert not wrong, "\n" + "\n".join("%s | stock %.300s | ours %.300s" % (c, json.dumps(s), json.dumps(o)) for c, s, o in wrong)
