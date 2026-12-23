"""Probe (not merged): do the function names of Error.stack depend on eager or on-demand parsing (chosen by the RAM of the machine)?

Run as ``python probe/stack_names.py``: the product twice, default and with the RAM threshold above any machine.
"""
import json
import os

from _fission_frames import Sites
from _window_origin import launch_case

SCRIPT = r"""
const out = {};
const grab = tag => f => { try { f(); } catch (e) { out[tag] = e.stack.replace(/https?:\/\/[^:]+(:\d+)?/g, ''); } };
const boom = () => { throw new Error('x'); };
const o = {a: {b: {}}}, k = 'key', sym = Symbol('s');
o.a.b.c = function () { boom(); }; grab('member')(o.a.b.c);
o[k] = function () { boom(); }; grab('computed')(o[k]);
o[sym] = () => boom(); grab('symbol')(o[sym]);
o.arr = [function () { boom(); }, () => { boom(); }]; grab('array0')(o.arr[0]); grab('array1')(o.arr[1]);
const lit = {m() { boom(); }, get g() { return boom(); }, [k + 'x']: function () { boom(); }, ['y']() { boom(); }, n: {p: () => boom()}};
grab('method')(lit.m); grab('getter')(() => lit.g); grab('computedlit')(lit.keyx); grab('computedmethod')(lit.y); grab('nested')(lit.n.p);
class C { #p() { boom(); } static s = () => boom(); f = function () { boom(); }; run() { this.#p(); } }
grab('private')(() => new C().run()); grab('staticfield')(C.s); grab('field')(new C().f);
const wrap = g => g; const w = wrap(function () { boom(); }); grab('wrapped')(w);
var x = o.q || function () { boom(); }; grab('or')(x);
var y = true ? () => boom() : null; grab('ternary')(y);
(function () { var inner = {}; inner.deep = () => { const z = () => boom(); z(); }; grab('closure')(inner.deep); })();
[1].forEach(function () { grab('iife')(() => (() => boom())()); });
let d; [d = () => boom()] = []; grab('destructure')(d);
function outer() { return {h: function () { return () => boom(); }}; } grab('returned')(outer().h());
window.result = JSON.stringify(out);
"""


def read(binary, url, prefs):
    with launch_case(binary, "1920x1080-dpr1.0", extra_prefs=prefs) as browser:
        page = browser.new_page()
        page.goto(url)
        return json.loads(page.evaluate("() => document.getElementById('r').textContent"))


with Sites() as sites:
    sites.route("A", "/s.js", SCRIPT, ctype="text/javascript")
    sites.route("A", "/p", "<!doctype html><pre id=r></pre><script src=/s.js></script><script>document.getElementById('r').textContent = window.result;</script>")
    url = sites.url("A", "/p")
    eager = read(os.environ["FF"], url, {})
    lazy = read(os.environ["FF"], url, {"dom.script_loader.delazification.min_mem": 100000})
    print("RECORD names", len(eager), json.dumps({k: [eager.get(k), lazy.get(k)] for k in set(eager) | set(lazy) if eager.get(k) != lazy.get(k)}))
    print("RECORD eager", json.dumps(eager))
