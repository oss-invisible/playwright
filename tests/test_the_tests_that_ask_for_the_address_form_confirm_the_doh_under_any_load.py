"""Unit: a browser test that asks for the form of the road by ADDRESS gives the confirmation of the DoH the time of ``_doh_servers.provider_prefs_confirmed_under_any_load``.

A confirmation that runs out on a loaded runner leaves the road without DoH, and the load goes to the proxy by NAME (the designed behaviour): the test would answer for the runner and not for the product. The judges of the form are the names of
``JUDGES``; a browser test that reads one takes its prefs from the helper (itself, or through a module it imports them or the launch from), never the bare provider prefs, and launches with the product's own time only where ``AS_THE_PRODUCT``
says why.
"""
import ast
from pathlib import Path

import _dualstack_matrix as m
import _doh_servers as ds

TESTS = Path(__file__).parent
HELPER = "provider_prefs_confirmed_under_any_load"
BARE = "DOH_PROVIDER_PREFS"
JUDGES = frozenset({"road_form_problems", "zone_name_problems", "page_target", "page_road_problems", "_assert_stayed_home", "_assert_every_connection_went_through_the_gateway"})
SHARED = frozenset({"PREFS", "_launch"})
#: The tests that judge a slow or absent DoH while their session also reads a judge: they launch with ``PREFS_AS_THE_PRODUCT``.
AS_THE_PRODUCT = {
    ("test_doh_under_stress_e2e.py", "test_a_slow_doh_still_resolves_the_name_of_a_proxied_context"): "it judges that a lookup does not end at the 1500 ms of mode 0",
}


def _names(tree):
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}


def _is_browser_test(tree):
    return any(isinstance(n, ast.arg) and n.arg == "firefox_binary" for n in ast.walk(tree))


def _confirmed(module, trees, seen=()):
    """Whether the module calls the helper, or imports the shared prefs or launch from a module that is confirmed."""
    tree = trees.get(module)
    if tree is None or module in seen:
        return False
    if any(isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == HELPER for n in ast.walk(tree)):
        return True
    return any(isinstance(n, ast.ImportFrom) and n.module and SHARED & {a.name for a in n.names} and _confirmed(n.module, trees, seen + (module,))
               for n in ast.walk(tree))


def problems_of(sources):
    """One sentence per way ``{file name: source}`` breaks the rule; ``[]`` when none."""
    trees = {Path(name).stem: ast.parse(text) for name, text in sources.items()}
    found = []
    for name in sorted(sources):
        tree = trees[Path(name).stem]
        if not _is_browser_test(tree) or not JUDGES & _names(tree):
            continue
        if not _confirmed(Path(name).stem, trees):
            found.append("%s asks for the form of the road and does not take its prefs from %s" % (name, HELPER))
        if BARE in _names(tree):
            found.append("%s asks for the form of the road and uses the bare %s" % (name, BARE))
        for function in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
            if "PREFS_AS_THE_PRODUCT" in _names(function) and (name, function.name) not in AS_THE_PRODUCT:
                found.append("%s::%s launches with the product's time for the confirmation and AS_THE_PRODUCT does not say why" % (name, function.name))
    return found


def _sources():
    return {path.name: path.read_text(encoding="utf-8") for path in TESTS.glob("*.py")}


def test_every_browser_test_that_asks_for_the_address_form_confirms_the_doh_under_any_load():
    assert problems_of(_sources()) == []


def test_every_exception_still_launches_with_the_time_of_the_product():
    trees = {name: ast.parse(text) for name, text in _sources().items()}
    for name, function in AS_THE_PRODUCT:
        body = [n for n in trees[name].body if isinstance(n, ast.FunctionDef) and n.name == function]
        assert body and "PREFS_AS_THE_PRODUCT" in _names(body[0]), "%s::%s no longer needs its exception" % (name, function)


def test_the_matrix_gives_the_cells_of_ours_the_same_prefs():
    assert dict(m._ours_proxy_prefs()) == ds.provider_prefs_confirmed_under_any_load()


def test_the_check_sees_a_new_test_with_the_bare_prefs():
    new = ("from _doh_servers import DOH_PROVIDER_PREFS\nimport _doh_servers as ds\n"
           "def test_x(firefox_binary, doh, gateway):\n    launch(extra_prefs=DOH_PROVIDER_PREFS)\n    assert ds.road_form_problems(gateway, doh) == []\n")
    found = problems_of({"test_new_e2e.py": new})
    assert len(found) == 2, found
