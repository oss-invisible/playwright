"""A handle is born of the answer that made it: what the page does after the answer does not take the handle away, as on stock.

The same steps on our browser and, with Playwright's own client, on Playwright's own Firefox, in one run: the call that
makes the handle, then every call on it. Every row is compared. The rows that may differ are these, each checked on both
sides, and one that stops differing is red too:

* a node that has to be adopted and is gone: stock lets out the engine's text about `Page.adoptNode`, we say the frame
  was detached or let out ours;
* a frame removed in the call that makes the handle: stock fails the call although the caller's code ran, we hand back
  the handle, and every call on it says what stock says of a frame removed right after.

Not compared: `str()` of a handle of a node, which stock fills after the handle is out, and `evaluate` by value in a
frame removed in the call, which makes no handle [F621].
"""
import json

import pytest
from _fission_frames import Sites
from _waits import open_by_key
from test_a_handle_that_is_gone_says_what_stock_says_e2e import (
    FRAME,
    PAGE,
    _on_ours,
    _on_stock,
    _said,
)

pytestmark = pytest.mark.e2e

NEXT = "setTimeout(() => window.frameElement.remove(), 0)"
REMOVE = "window.frameElement.remove()"
BY_MESSAGE = "parent.postMessage('go', '*')"


def _once(what):
    """A predicate that is true at once and, on its first run in this tab, has `what` done right after."""
    return f"() => {{ if (!sessionStorage.r) {{ sessionStorage.r = 1; setTimeout(() => {what}, 0) }} return document.body }}"


def _then(before, value):
    return f"() => {{ {before}; return {value} }}"


#: name -> (the site of the frame, the call that makes the handle, its code, what the page does, what the handle holds)
CASES = {
    "node removed next task": ("same", "frame", _then(NEXT, "document.body"), "framedetached", "node"),
    "object removed next task": ("same", "frame", _then(NEXT, "{a: 1}"), "framedetached", "value"),
    "number removed next task": ("same", "frame", _then(NEXT, "7"), "framedetached", "value"),
    "element handle removed next task": ("same", "element", f"e => {{ {NEXT}; return e }}", "framedetached", "node"),
    "node reload next task": ("same", "frame", _then("setTimeout(() => location.reload(), 0)", "document.body"), "framenavigated", "node"),
    "node blank next task": ("same", "frame", _then("setTimeout(() => location.replace('about:blank'), 0)", "document.body"),
                             "framenavigated", "node"),
    "wait_for_function reload next task": ("same", "wait", _once("location.reload()"), "framenavigated", "node"),
    "wait_for_function blank next task": ("same", "wait", _once("location.replace('about:blank')"), "framenavigated", "node"),
    "node other site": ("other", "frame", _then(BY_MESSAGE, "document.body"), "framedetached", "node"),
    "object other site": ("other", "frame", _then(BY_MESSAGE, "{a: 1}"), "framedetached", "value"),
    "node removed in the call": ("same", "frame", _then(REMOVE, "document.body"), "framedetached", "node"),
    "object removed in the call": ("same", "frame", _then(REMOVE, "{a: 1}"), "framedetached", "value"),
    "number removed in the call": ("same", "frame", _then(REMOVE, "7"), "framedetached", "value"),
    "element handle removed in the call": ("same", "element", f"e => {{ {REMOVE}; return e }}", "framedetached", "node"),
    "wait_for_function removed in the call": ("same", "wait", _then(REMOVE, "document.body"), "framedetached", "node"),
    "wait_for_function removed next task": ("same", "wait", _then(NEXT, "document.body"), "framedetached", "node"),
}

DESTROYED = "Error: Execution context was destroyed, most likely because of a navigation"
DETACHED = "Error: Frame was detached"
#: The calls stock fails and we answer -> (what stock says of the call, the case whose rows of stock ours are compared with)
BORN = {
    "node removed in the call": (DESTROYED, "node removed next task"),
    "object removed in the call": (DESTROYED, "object removed next task"),
    "number removed in the call": (DESTROYED, "number removed next task"),
    "element handle removed in the call": (DESTROYED, "element handle removed next task"),
    "wait_for_function removed in the call": (DETACHED, "node removed next task"),
    "wait_for_function removed next task": (DETACHED, "node removed next task"),
}
#: What we say where stock lets out the engine's text about the adoption of a node that is gone.
NOT_ADOPTED = (DETACHED, 'Error: Page.adoptNode: error in channel "content::')


def _pages(sites):
    """The top page of each case and its frame, on the same site and on the other one."""
    for site, where in (("A", "same"), ("B", "other")):
        sites.route(site, "/in", FRAME)
        sites.route("A", "/top-" + where, PAGE.format(sites.url(site, "/in")))


def _child(page, sites, where):
    page.goto(sites.url("A", "/top-" + where))
    page.wait_for_selector("#f")
    frame = next(f for f in page.frames if f != page.main_frame)
    frame.wait_for_selector("#b")
    return frame


def _make(frame, door, code):
    if door == "wait":
        return frame.wait_for_function(code)
    if door == "element":
        return frame.query_selector("#b").evaluate_handle(code)
    return frame.evaluate_handle(code)


def _reads(page, held, kind):
    out = {"evaluate": _said(lambda: held.evaluate("x => typeof x")),
           "argument": _said(lambda: page.evaluate("x => typeof x", held))}
    if kind == "node":
        element = held.as_element()
        out["element"] = str(element is not None)
        if element is not None:
            out["text_content"] = _said(element.text_content)
            out["is_visible"] = _said(element.is_visible)
            out["click"] = _said(lambda: element.click())
    return out


def _born(source, event, make):
    """The handle `make` answers, or what it says, once `event` of `source` has been heard."""
    held, birth = None, "ok"
    with source.expect_event(event):
        try:
            held = make()
        except Exception as error:  # noqa: BLE001 - whatever it says is what is compared
            said = str(error).split("\n")[0].split(": ", 1)[-1].rstrip(".")
            birth = f"{type(error).__name__}: {said}"
    return held, birth


def _one(page, sites, where, door, code, event, kind):
    frame = _child(page, sites, where)
    page.evaluate("() => { sessionStorage.clear(); addEventListener('message', () => document.getElementById('f').remove()) }")
    held, birth = _born(page, event, lambda: _make(frame, door, code))
    return {"birth": birth, **({} if held is None else _reads(page, held, kind))}


def _closing_page(page, sites):
    page.goto(sites.url("A", "/opens-in"))
    with page.expect_popup() as opened:
        open_by_key(page, "#o")
    popup = opened.value
    popup.wait_for_selector("#b")
    held, birth = _born(popup, "close", lambda: popup.evaluate_handle(_then("setTimeout(() => window.close(), 0)", "document.body")))
    out = {"birth": birth}
    if held is not None:
        element = held.as_element()
        out.update(evaluate=_said(lambda: held.evaluate("x => typeof x")), text_content=_said(element.text_content),
                   is_visible=_said(element.is_visible))
    return out


def _wrong(name, ours, stock):
    """The rows of one case that are not as declared: (case, call, ours, stock)."""
    wrong = []
    if name in BORN:
        said, twin = BORN[name]
        if not (ours[name]["birth"] == "ok" and stock[name]["birth"] == said):
            wrong.append((name, "birth", ours[name]["birth"], stock[name]["birth"]))
        theirs = {**stock[twin], "birth": ours[name]["birth"]}
    else:
        theirs = stock[name]
    for call in sorted(set(ours[name]) | set(theirs)):
        said, expected = ours[name].get(call, "-"), theirs.get(call, "-")
        if "Page.adoptNode" in expected:
            good = said.startswith(NOT_ADOPTED) and not expected.startswith(NOT_ADOPTED)
        else:
            good = said == expected
        if not good:
            wrong.append((name, call, said, expected))
    return wrong


def test_a_handle_whose_page_moves_on_is_the_handle_stock_gives(firefox_binary, record_property):
    with Sites() as sites:
        _pages(sites)
        sites.route("A", "/opens-in", "<!doctype html><meta charset=utf-8><button id=o onclick=\"window.open('/in')\">open</button>")

        def every(page):
            out = {name: _one(page, sites, *case) for name, case in CASES.items()}
            out["node page closes next task"] = _closing_page(page, sites)
            return out

        stock = _on_stock(every)
        ours = _on_ours(firefox_binary, every)
    for name in stock:
        record_property(name, json.dumps({"stock": stock[name], "ours": ours[name]}))
    wrong = [row for name in stock for row in _wrong(name, ours, stock)]
    assert not wrong, "\n" + "\n".join(" | ".join(row) for row in wrong)


def _across(page, sites, where):
    """A node of one frame given to the code of another, both ways, and used as an element in between."""
    frame = _child(page, sites, where)
    inner = frame.evaluate_handle("() => document.getElementById('b')")
    outer = page.evaluate_handle("() => document.getElementById('f')")
    return {
        "a node of the frame, to the page": _said(lambda: page.evaluate("n => n.id", inner)),
        "a node of the page, to the frame": _said(lambda: frame.evaluate("n => n.id", outer)),
        "then its own code": _said(lambda: inner.evaluate("n => n.id")),
        "then as an element": _said(inner.as_element().text_content),
        "then its own code again": _said(lambda: inner.evaluate("n => n.id")),
        "then to the page again": _said(lambda: page.evaluate("n => n.id", inner)),
    }


CHOICES = ("<!doctype html><meta charset=utf-8><select id=s><option value=a>A</option><option value=b>B</option></select>"
           "<iframe src=/choices-inner></iframe>")
OPTION = "() => document.querySelector('option[value=b]')"


def _select(page, sites):
    """A node the caller's code made, named as the option to choose."""
    out = {}
    for door in ("evaluate_handle", "wait_for_function"):
        for via in ("page", "locator", "handle"):
            page.goto(sites.url("A", "/choices"))
            node = page.evaluate_handle(OPTION) if door == "evaluate_handle" else page.wait_for_function(OPTION)
            if via == "page":
                chosen = _said(lambda node=node: page.select_option("#s", element=node))
            elif via == "locator":
                chosen = _said(lambda node=node: page.locator("#s").select_option(element=node))
            else:
                chosen = _said(lambda node=node: page.query_selector("#s").select_option(element=node))
            out[f"{door} {via}"] = [chosen, page.evaluate("() => document.getElementById('s').value"),
                                          _said(lambda node=node: node.evaluate("o => o.value")), _said(node.text_content)]
    return out


def test_a_node_of_the_callers_code_goes_where_stock_takes_it(firefox_binary, record_property):
    with Sites() as sites:
        _pages(sites)
        sites.route("A", "/choices", CHOICES)
        sites.route("A", "/choices-inner", "<!doctype html><p>x")

        def every(page):
            return {**{where + " site": _across(page, sites, where) for where in ("same", "other")}, "option": _select(page, sites)}

        stock = _on_stock(every)
        ours = _on_ours(firefox_binary, every)
    record_property("across", json.dumps({"stock": stock, "ours": ours}))
    wrong = [(group, call, str(ours[group][call]), str(said)) for group, rows in stock.items() for call, said in rows.items()
             if ours[group][call] != said]
    assert not wrong, "\n" + "\n".join(" | ".join(row) for row in wrong)
