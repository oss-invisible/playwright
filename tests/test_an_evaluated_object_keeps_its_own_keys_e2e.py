"""An object a page returns keeps its own keys, whatever they are called.

The engine reads a value of the page through an Xray, which hides an own property whose name the class's prototype also
has: `constructor`, `toString`, `valueOf`, `hasOwnProperty` and the rest of `Object.prototype` left every object
`page.evaluate` returned, at any depth, with no error. Stock Playwright keeps them.

Known-bad input: the engine of firefox-79 -> the keys below are missing from the answers.

The values are read the way they were: no getter, `toJSON` or proxy trap of the page runs.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

#: The names `Object.prototype` has, that an object of the page may use for its own data.
NAMES = ["constructor", "hasOwnProperty", "isPrototypeOf", "propertyIsEnumerable", "toLocaleString", "toString",
         "valueOf", "__defineGetter__", "__defineSetter__", "__lookupGetter__", "__lookupSetter__"]
EVERY = {"a": 0, **{name: number for number, name in enumerate(NAMES, 1)}}
BUILD = "names => Object.fromEntries([['a', 0], ...names.map((name, i) => [name, i + 1])])"


@pytest.fixture(scope="module")
def page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.set_content("<!doctype html><title>keys</title><body>keys")
        yield page


def test_an_object_keeps_every_key_in_its_own_order(page):
    result = page.evaluate(BUILD, NAMES)
    assert result == EVERY
    assert list(result) == list(EVERY)


@pytest.mark.parametrize("expression, expected", [
    ("[{constructor: 1}, [{toString: 'x'}], {a: {valueOf: {constructor: []}}}]",
     [{"constructor": 1}, [{"toString": "x"}], {"a": {"valueOf": {"constructor": []}}}]),
    ("Object.freeze({constructor: 'frozen'})", {"constructor": "frozen"}),
    ("new class Box { constructor() { this.toString = 1; this.b = 2; } }()", {"toString": 1, "b": 2}),
    ("Object.assign(Object.create(null), {constructor: 1, hasOwnProperty: 2})",
     {"constructor": 1, "hasOwnProperty": 2}),
    ("({constructor: null, toString: true, valueOf: 'text', isPrototypeOf: 1.5})",
     {"constructor": None, "toString": True, "valueOf": "text", "isPrototypeOf": 1.5}),
    # A value no answer carries, under one of those names: only that key stays out, the rest of the object comes back.
    ("({constructor: Symbol('s'), toString: 1n, valueOf: 2, a: 3})", {"valueOf": 2, "a": 3}),
    ("(o => { o.constructor = o; return o; })({valueOf: 1})", {"valueOf": 1}),
    ("({constructor: {k: Symbol('s')}, valueOf: 2})", {"valueOf": 2}),
])
def test_nested_and_built_objects_keep_their_keys(page, expression, expected):
    assert page.evaluate("() => (%s)" % expression) == expected


def test_every_way_a_value_comes_back_keeps_the_keys(page):
    value = {"constructor": 1, "toString": "x", "a": [{"valueOf": 2}]}
    assert page.evaluate("value => value", value) == value
    handle = page.evaluate_handle("value => value", value)
    assert handle.json_value() == value
    handle.dispose()
    assert page.eval_on_selector("body", "(body, value) => value", value) == value
    page.evaluate("value => history.replaceState(value, '')", value)
    assert page.evaluate("() => history.state") == value


def test_no_code_of_the_page_runs_to_read_a_key(page):
    result = page.evaluate("""() => {
        window.ran = [];
        const spy = name => () => { window.ran.push(name); return 1; };
        const trap = new Proxy({}, {get: spy('get'), ownKeys: () => { window.ran.push('ownKeys'); return []; },
                                    getPrototypeOf: () => { window.ran.push('proto'); return null; }});
        const value = {a: 1, valueOf: 2, constructor: trap, toString: spy('toString'),
                       isPrototypeOf: {toJSON: spy('toJSON'), constructor: 3}};
        Object.defineProperty(value, 'hasOwnProperty', {enumerable: true, get: spy('getter')});
        Object.defineProperty(value, 'toLocaleString', {enumerable: false, value: 4});
        return value;
    }""")
    assert page.evaluate("() => window.ran") == []
    assert result["a"] == 1 and result["valueOf"] == 2
    assert "toString" not in result and "hasOwnProperty" not in result and "toLocaleString" not in result


def test_a_window_of_another_origin_under_such_a_name_leaves_out_only_that_key(page):
    other = page.context.browser.new_page()
    other.set_content('<!doctype html><iframe src="data:text/html,x"></iframe>')
    assert other.evaluate("() => ({constructor: frames[0], toString: frames[0].location, valueOf: 2})") == {"valueOf": 2}
    other.close()


def test_no_trap_of_a_proxy_runs_to_read_a_key(page):
    page.evaluate("""() => {
        window.ran = [];
        const handler = {get: (target, key) => { if (key !== 'then') window.ran.push('get ' + String(key)); }};
        for (const trap of ['getPrototypeOf', 'ownKeys', 'getOwnPropertyDescriptor', 'has', 'isExtensible'])
            handler[trap] = (...args) => { window.ran.push(trap); return Reflect[trap](...args); };
        window.traced = () => new Proxy({valueOf: 1}, handler);
    }""")
    for expression in ("window.traced()", "[window.traced()]", "[window.traced(), {}]"):
        page.evaluate("() => %s" % expression)
    assert page.evaluate("() => window.ran") == []
