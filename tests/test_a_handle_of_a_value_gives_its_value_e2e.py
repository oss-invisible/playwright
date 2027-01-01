"""[F617] A handle that holds a plain value, and the properties of nodes and objects, read as stock Playwright reads them.

The same calls on our browser and, with Playwright's own client, on Playwright's own Firefox, in one run: every reading is
compared, and the only readings that may differ are the ones `_declared` names, each with what we say. A declared reading
that stops differing is red too.

An error is compared without the name of the class before the method (`JSHandle.` there, `ElementHandle.` here, where a
handle is of one class) and without the last full stop.
"""
import json
import re

import _reference_profile
import pytest
from _fission_frames import Sites, launch, new_page, wait_frame
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e


def _raised(failure):
    line = str(failure).splitlines()[0]
    return "RAISED " + re.sub(r"^[A-Za-z]+\.(\w+): ", r"\1: ", line).rstrip(".")[:160]


def _read(out, cell, call):
    try:
        out[cell] = call()
    except Exception as failure:  # noqa: BLE001 - whatever it says is what is compared
        out[cell] = _raised(failure)


def _shown(handle):
    try:
        return repr(handle.json_value())[:60]
    except Exception as failure:  # noqa: BLE001
        return _raised(failure)


def _listed(handle, names=None):
    """The properties in the order the engine gives them, each with its value; only those of `names` when given."""
    return [[name, _shown(value)] for name, value in handle.get_properties().items() if names is None or name in names]


# --- a handle of a plain value ---

VALUES = {"number": "5", "string": "'abc'", "true": "true", "null": "null", "undefined": "undefined", "nan": "NaN", "minus zero": "-0",
          "infinity": "Infinity", "bigint": "10n", "symbol": "Symbol('s')"}
SAID = "x => typeof x + ':' + (Object.is(x, -0) ? '-0' : typeof x === 'symbol' ? 'symbol' : String(x))"
METHODS = {
    "evaluate": lambda page, h: h.evaluate(SAID),
    "evaluate arg": lambda page, h: h.evaluate("(x, y) => [typeof x, y]", 7),
    "evaluate_handle": lambda page, h: h.evaluate_handle("x => [typeof x]").json_value(),
    "get_property": lambda page, h: h.get_property("length").json_value(),
    "get_properties": lambda page, h: list(h.get_properties()),
    "json_value": lambda page, h: repr(h.json_value()),
    "as argument": lambda page, h: page.evaluate(SAID, h),
    "as_element": lambda page, h: h.as_element() is None,
    "str": lambda page, h: str(h),
    "dispose": lambda page, h: h.dispose(),
}


def _values(page, out):
    page.set_content("<p>x")
    for name, value in VALUES.items():
        for method, act in METHODS.items():
            _read(out, "%s %s" % (name, method), lambda act=act, value=value: act(page, page.evaluate_handle("() => " + value)))


# --- the properties of a node ---

#: `mine`, `made`, `fn` and `el` are the page's own.
NODE = """<input id=x tabindex=3 value=abc><div id=d>t</div><script>(() => {
  const x = document.querySelector('#x'); x.mine = 5; x.made = {a: 1}; x.fn = function () { return 1; }; x.el = document.querySelector('#d');
})()</script>"""
PROPERTIES = {"text": ("#x", "id"), "number": ("#x", "tabIndex"), "true": ("#x", "isConnected"), "null": ("#x", "form"),
              "undefined": ("#x", "nothing"), "empty": ("#d", "title"), "object": ("#x", "dataset"), "node": ("#x", "parentNode"),
              "function": ("#x", "click"), "page number": ("#x", "mine"), "page object": ("#x", "made"), "page function": ("#x", "fn"),
              "page node": ("#x", "el")}


def _of_a_node(page, out):
    for name, (selector, prop) in PROPERTIES.items():
        for method, act in METHODS.items():
            if method == "get_properties" and name in ("node", "function", "object", "page node", "page function"):
                continue
            page.set_content(NODE)
            _read(out, "node.%s %s" % (name, method), lambda act=act, selector=selector, prop=prop: act(page, page.query_selector(selector).get_property(prop)))
    page.set_content(NODE)
    _read(out, "node get_properties", lambda: list(page.query_selector("#x").get_properties()))
    _read(out, "node get_properties, some values", lambda: _listed(page.query_selector("#x"), ("mine", "made", "ELEMENT_NODE", "id")))


#: The page redefines on the node two names every node has, and adds one of its own.
REDEFINED = """<input id=x value=abc><script>(() => {
  const x = document.querySelector('#x'); window.hits = [];
  for (const name of ['value', 'id'])
    Object.defineProperty(x, name, {configurable: true, get() { hits.push(name); return 'redefined'; }});
  Object.defineProperty(x, 'own', {configurable: true, enumerable: true, get() { hits.push('own'); return 7; }});
})()</script>"""


def _redefined(page, out):
    for name in ("value", "id", "own"):
        page.set_content(REDEFINED)
        _read(out, "redefined %s" % name, lambda name=name: _shown(page.query_selector("#x").get_property(name)))
        _read(out, "redefined %s, getters run" % name, lambda: page.evaluate("hits"))
    page.set_content(REDEFINED)
    _read(out, "redefined, listed", lambda: _listed(page.query_selector("#x"), ("value", "id", "own")))
    _read(out, "redefined, listed, getters run", lambda: page.evaluate("hits"))


# --- the properties of an object ---

PROXY = """(() => { window.traps = []; return new Proxy({a: 1}, {
    ownKeys(t) { traps.push('ownKeys'); return Reflect.ownKeys(t); },
    getOwnPropertyDescriptor(t, k) { traps.push('desc'); return Reflect.getOwnPropertyDescriptor(t, k); },
    getPrototypeOf(t) { traps.push('proto'); return Reflect.getPrototypeOf(t); },
    get(t, k) { traps.push('get'); return t[k]; }}); })()"""
GETTER = "(() => { window.ran = 0; return { get a() { window.ran += 1; return 1; }, b: 2 }; })()"
CLASS = "new (class { constructor() { this.a = 1; } get g() { return 2; } })()"
OBJECTS = {
    "plain": "({a: 1, b: 'x', c: null, d: undefined, e: NaN, f: true, g: -0})",
    "getter": GETTER,
    "inherited": "Object.create({b: 2}, {a: {value: 1, enumerable: true}, h: {value: 3, enumerable: false}})",
    "class": CLASS,
    "array": "[1, 'x', null]",
    "map": "new Map([[1, 2]])",
    "a function": "(function f() {})",
    "shadowed names": "({constructor: 1, toString: 2, valueOf: 3, wrappedJSObject: 4, a: 5})",
    "own __proto__": "JSON.parse('{\"__proto__\": 1, \"a\": 2}')",
    "null prototype": "Object.assign(Object.create(null), {a: 1})",
    "typed": "new Uint8Array([1, 2])",
    "error": "new Error('x')",
    "date": "new Date(0)",
    "nested": "({o: {a: 1}, n: document.body, f() {}})",
    "proxy": PROXY,
}
ASKED = ("a", "constructor", "toString", "length", "missing", "__proto__")

#: The same objects made by the page's own script. The errors and the object with the shadowed names are read by
#: test_an_object_of_the_page_answers_with_its_own_e2e.py, which needs the engine of F644.
BY_THE_PAGE = [name for name in OBJECTS if name not in ("error", "shadowed names")]
PAGE_MADE = "<p>x<script>window.made = {%s};</script>" % ", ".join("%s: %s" % (json.dumps(name), OBJECTS[name]) for name in BY_THE_PAGE)


def _of_one(page, out, name, make, asked):
    """The readings of one object: its properties, what reading them ran, and each name of `asked`."""
    try:
        handle = page.evaluate_handle(make)
        out["%s properties" % name] = _listed(handle)
    except Exception as failure:  # noqa: BLE001
        out["%s properties" % name] = _raised(failure)
        return
    if name.endswith("getter"):
        _read(out, "%s ran" % name, lambda: page.evaluate("ran"))
    if name.endswith("proxy"):
        _read(out, "%s traps" % name, lambda: page.evaluate("traps"))
    for prop in asked:
        _read(out, "%s.%s" % (name, prop), lambda prop=prop: _shown(handle.get_property(prop)))


def _of_an_object(page, out):
    page.set_content("<p>x")
    for name, made in OBJECTS.items():
        _of_one(page, out, name, "() => " + made, ASKED)
    _read(out, "window.document", lambda: _shown(page.evaluate_handle("() => window").get_property("document")))
    _read(out, "window get_properties", lambda: list(page.evaluate_handle("window").get_properties()))
    for name in BY_THE_PAGE:
        page.set_content(PAGE_MADE)
        _of_one(page, out, "page " + name, "() => window.made['%s']" % name, ASKED + ("g",))


def _promises(page, out):
    page.set_content("<p>x")
    _read(out, "promise resolved",
          lambda: page.evaluate_handle("() => ({p: Promise.resolve(5)})").get_property("p").evaluate("p => String(p)"))

    def pending():
        page.evaluate_handle("() => ({p: new Promise(() => {})})").get_property("p")
        return "a handle"

    _read(out, "promise pending", pending)
    _read(out, "promise properties",
          lambda: list(page.evaluate_handle("() => ({p: Promise.resolve(5), q: new Promise(() => {})})").get_properties()))


# --- a frame of another site, and a navigation ---

def _in_a_frame_of_another_site(page, sites, out):
    page.goto(sites.url("A", "/top"))
    frame = wait_frame(page, sites.origin["B"])
    frame.wait_for_selector("#x")
    _read(out, "frame node get_property", lambda: _shown(frame.query_selector("#x").get_property("id")))
    _read(out, "frame node get_property, of the page", lambda: _shown(frame.query_selector("#x").get_property("mine")))
    _read(out, "frame node get_properties", lambda: list(frame.query_selector("#x").get_properties()))
    _read(out, "frame value evaluate", lambda: frame.evaluate_handle("() => 5").evaluate(SAID))


AFTER = ("evaluate", "evaluate arg", "evaluate_handle", "get_property", "get_properties", "json_value", "as argument", "dispose")


def _across_a_navigation(page, sites, out):
    """Handles taken in one document and asked in it, others asked in the next one, and the same taken anew there."""
    def taken():
        page.goto(sites.url("A", "/node"))
        return {"value": page.evaluate_handle("() => 5"), "object": page.evaluate_handle("() => ({length: 2})"),
                "property of a node": page.query_selector("#x").get_property("id")}

    for name, handle in taken().items():
        for method in AFTER:
            _read(out, "before the navigation, %s %s" % (name, method), lambda method=method, handle=handle: METHODS[method](page, handle))
    old = taken()
    page.goto(sites.url("A", "/other"))
    for name, handle in old.items():
        for method in AFTER:
            _read(out, "after the navigation, %s %s" % (name, method), lambda method=method, handle=handle: METHODS[method](page, handle))
    for name, handle in taken().items():
        _read(out, "in the new document, %s evaluate" % name, lambda handle=handle: handle.evaluate(SAID))


def _everything(page, sites):
    out = {}
    _values(page, out)
    _of_a_node(page, out)
    _redefined(page, out)
    _of_an_object(page, out)
    _promises(page, out)
    _in_a_frame_of_another_site(page, sites, out)
    _across_a_navigation(page, sites, out)
    return out


# --- what may differ ---

#: What Firefox 162 gives an element that Playwright's build does not have yet.
NEWER_NAMES = ("attributeStyleMap", "computedStyleMap", "customElementRegistry", "headingOffset", "headingReset")
#: What Firefox 162 gives a window that Playwright's build (151) does not have yet: the two handlers of the cross-document view
#: transitions, `[Pref="dom.viewTransitions.cross-document.enabled"]` in dom/webidl/EventHandler.webidl, a pref that
#: modules/libpref/init/StaticPrefList.yaml has true at FIREFOX_162_0_2_RELEASE.
NEWER_WINDOW_NAMES = ("onpagereveal", "onpageswap")


def _declared(cell, stock):
    """What we say where stock says something else, as a test of our reading; None where we say what it says."""
    handle, _, method = cell.rpartition(" ")
    # [F178a] a handle is of one class here: every handle is an element to the client
    if method in ("as_element", "str") and handle not in ("node.node", "node.page node") and handle != "bigint":
        return (lambda ours: ours is False) if method == "as_element" else (lambda ours: ours == "JSHandle@node")
    # [F178a] the protocol's JSON has no BigInt
    if cell.startswith("bigint "):
        return lambda ours: ours == "RAISED evaluate_handle: Runtime.callFunction: BigInt value can't be serialized in JSON"
    # [F178a] the value of a node, of a document and of `Date.prototype`
    if cell in ("node.node json_value", "node.page node json_value"):
        return lambda ours: ours == "{}"
    if cell in ("nested properties", "page nested properties"):
        return lambda ours: ours == [[name, "{}" if name == "n" else value] for name, value in stock]
    if cell == "window.document":
        return lambda ours: ours.startswith("{'location': {")
    if cell in ("date.__proto__", "page date.__proto__"):
        return lambda ours: ours.startswith("RAISED json_value: Runtime.callFunction: error in channel")
    # stock says `Protocol error (...)` before the engine's text, which names a channel
    if cell == "symbol get_properties":
        return lambda ours: ours.startswith("RAISED get_properties: Runtime.getObjectProperties: error in channel")
    if cell in ("node get_properties", "frame node get_properties"):
        return lambda ours: set(NEWER_NAMES) <= set(ours) and [n for n in ours if n not in NEWER_NAMES] == stock
    if cell == "window get_properties":
        return lambda ours: (sorted(n for n in ours if n in NEWER_WINDOW_NAMES) == sorted(NEWER_WINDOW_NAMES)
                             and [n for n in ours if n not in NEWER_WINDOW_NAMES] == stock)
    # [B322] a name every node has, redefined by the page on the node: the caller's world reads the native one
    if cell == "redefined value":
        return lambda ours: ours == "'abc'"
    if cell == "redefined id":
        return lambda ours: ours == "'x'"
    if cell in ("redefined value, getters run", "redefined id, getters run"):
        return lambda ours: ours == []
    return None


#: The two handles of a node, whose `str` stock says in either of two ways.
LATE_PREVIEW = ("node.node str", "node.page node str")


def _wrong(stock, ours):
    out = []
    for cell in stock:
        declared = _declared(cell, stock[cell])
        if cell in LATE_PREVIEW:
            # [F178a] we send no preview. Stock sends it after the handle (coreBundle.js:19246, `_initializePreview`), so its
            # `str` is "JSHandle@node" or "JSHandle@<...>" by the time it is read: red in run 53069819848, green in 53081425649.
            good = ours.get(cell) == "JSHandle@node" and str(stock[cell]).startswith("JSHandle@")
        elif declared is None:
            good = json.dumps(stock[cell]) == json.dumps(ours.get(cell))
        else:
            good = cell in ours and declared(ours[cell]) and not declared(stock[cell])
        if not good:
            out.append([cell, stock[cell], ours.get(cell)])
    return out


def test_handles_of_values_and_their_properties_read_as_stock_reads_them(firefox_binary, record_property):
    with Sites() as sites:
        sites.route("A", "/top", "<iframe id=f src='%s'></iframe>" % sites.url("B", "/node"))
        sites.route("A", "/node", NODE)
        sites.route("B", "/node", NODE)
        sites.route("A", "/other", "<p>other")

        with stock_client()() as playwright:
            browser = playwright.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                stock = _everything(browser.new_context().new_page(), sites)
            finally:
                browser.close()
        with launch(firefox_binary) as browser:
            ours = _everything(new_page(browser)[1], sites)
    wrong = _wrong(stock, ours)
    record_property("readings", "%d %d" % (len(stock), len(ours)))
    record_property("wrong", json.dumps(wrong)[:20000])
    assert set(stock) == set(ours), sorted(set(stock) ^ set(ours))
    assert not wrong, "\n" + "\n".join("%s | stock %.200s | ours %.200s" % (c, json.dumps(s), json.dumps(o)) for c, s, o in wrong)
