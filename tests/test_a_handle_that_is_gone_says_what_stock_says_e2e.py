"""[F595] A call on a handle whose document, frame or node is gone says what stock Playwright says.

The same steps on our browser and, with Playwright's own client, on Playwright's own Firefox, in one run: every row is
compared, and the only rows that may differ are the ones `_declared` names, each with what we say. A declared row that
stops differing is red too.

What is compared is the type of the error and its text after the name of the method (`JSHandle.` there, `ElementHandle.`
here) without the last full stop, which stock puts or leaves out by the order its messages arrive in.
"""
import functools
import json
import re

import _reference_profile
import pytest
from _fission_frames import Sites, launch, new_page
from _stock_twin import stock_client
from _waits import open_by_key

from invisible_playwright._juggler.server import NO_TOUCH_SCREEN, TAP_NOT_IMPLEMENTED

pytestmark = pytest.mark.e2e

PAGE = "<!doctype html><meta charset=utf-8><title>top</title><body><iframe id=f src='{}'></iframe>"
FRAME = ("<!doctype html><meta charset=utf-8><title>in</title><body><button id=b>go</button><input id=i>"
         "<input id=c type=checkbox><input id=u type=file><select id=s><option>a<option>b</select><div id=d><p>x</p></div>")
# Elements an action never finds ready (disabled, or not displayed): the call on one is still under way when its frame
# goes. `d` is visible.
WAITING = ("<!doctype html><meta charset=utf-8><title>in</title><body><button id=b disabled>go</button><input id=i disabled>"
           "<input id=c type=checkbox disabled><input id=c1 type=checkbox checked disabled>"
           "<select id=s disabled><option>a<option>b</select><p id=h style='display:none'>hidden</p><div id=d><p>x</p></div>")
NAVIGATES = "<!doctype html><meta charset=utf-8><button id=c onclick=\"location.href = '/other'\">leave</button>"
OPENS = "<!doctype html><meta charset=utf-8><button id=o onclick=\"window.open('/closes')\">open</button>"
CLOSES = "<!doctype html><meta charset=utf-8><button id=c onmousedown='window.close()'>close</button>"
# The field (and the editable div) is put back by the page 500 ms after it first gets the focus, and another field takes
# the focus: a key sent to what is focused would show there. `log` is every key and every text the page hears.
REDRAWN = """<!doctype html><meta charset=utf-8><input id=i><div id=e contenteditable></div><input id=o><script>
window.log = [];
addEventListener('keydown', e => log.push(['key', e.target.id, e.key]), true);
addEventListener('input', e => log.push(['input', e.target.id, e.target.value ?? e.target.textContent]), true);
for (const old of [document.getElementById('i'), document.getElementById('e')])
    old.addEventListener('focus', () => setTimeout(() => {
        old.replaceWith(old.cloneNode()); document.getElementById('o').focus(); }, 500), {once: true});
</script>"""

GOES = "Execution context was destroyed, most likely because of a navigation"
NOT_ATTACHED = "Error: Element is not attached to the DOM"
NAVIGATED = ("navigated", "goto", "reload")          # the document of the handle was navigated away
FRAME_GONE = ("removed", "page of the frame")        # the frame of the handle left the page
CASES = ([(where, how) for how in ("removed", "navigated", "goto", "page of the frame") for where in ("same", "other")]
         + [("same", "reload"), ("same", "set_content")])
#: [F617] A defect of its own, not compared here: in its own document `evaluate` on a handle of a primitive answers None
#: where stock answers the value.
NOT_HERE = {("set_content", "primitive evaluate")}


def _said(call):
    try:
        return f"ok: {call()!r}"
    except Exception as error:  # noqa: BLE001 - whatever it says is what is compared
        line = str(error).split("\n")[0]
        text = re.sub(r"^[A-Za-z]+\.\w+: ", "", line).rstrip(".")
        return f"{type(error).__name__}: {text}"


def _declared(how, call):
    """What we say in a row where stock says something else, as the beginning of the row; None where we say what it says."""
    if call == "tap":
        return ("Error: " + NO_TOUCH_SCREEN.rstrip("."), "Error: " + TAP_NOT_IMPLEMENTED.rstrip("."))
    # stock lets the engine's own text out of these
    if how in NAVIGATED and call in ("owner_frame", "query_selector", "query_selector_all", "eval_on_selector", "eval_on_selector_all"):
        return ("Error: " + GOES,)
    # the engine refuses to take the node into the new document; stock says `Error: Protocol error (Page.adoptNode): ...`
    if how in NAVIGATED and call == "node as an argument":
        return ('Error: Page.adoptNode: error in channel "content::',)
    if how in FRAME_GONE and call == "owner_frame":
        return ("Error: " + GOES,)
    # Playwright's client asks `owner_frame` before it sends the files, so the answer it gets is that one
    if how in NAVIGATED + FRAME_GONE and call in ("set_input_files", "set_input_files never attached"):
        return ("Error: " + GOES,)
    # with `force` stock goes on to scroll the node that is gone, and lets the engine's text out
    if how in NAVIGATED and call in ("click force", "dblclick force", "hover force"):
        return (NOT_ATTACHED,)
    # with `force` stock acts on the node that is no longer in the document and says it did; `select_option` waits its
    # whole time limit instead
    if how == "set_content" and call in ("fill force", "select_option force", "select_text force"):
        return (NOT_ATTACHED,)
    # stock puts `Error: ` before the text
    if how == "set_content" and call == "wait_for_selector":
        return (NOT_ATTACHED,)
    return None


def _steps(page, sites, where, how):
    """The handles of one document, what happens to it, and what every call on them says."""
    if how in ("removed", "navigated", "page of the frame"):
        page.goto(sites.url("A", "/top-" + where))
        page.wait_for_selector("#f")
        frame = next(f for f in page.frames if f != page.main_frame)
    else:
        page.goto(sites.url("A", "/in"))
        frame = page.main_frame
    frame.wait_for_selector("#b")
    button, field, box = frame.query_selector("#b"), frame.query_selector("#i"), frame.query_selector("#c")
    upload, menu, group = frame.query_selector("#u"), frame.query_selector("#s"), frame.query_selector("#d")
    thing = frame.evaluate_handle("() => ({a: 1})")
    number = frame.evaluate_handle("() => 5")
    loose = frame.evaluate_handle("() => Object.assign(document.createElement('input'), {type: 'file'})").as_element()
    other = sites.url("A" if where == "same" else "B", "/other")
    if how == "removed":
        with page.expect_event("framedetached"):
            page.evaluate("() => document.getElementById('f').remove()")
    elif how == "navigated":
        frame.goto(other)
    elif how == "page of the frame":
        with page.expect_event("framedetached"):
            page.goto(other)
    elif how == "goto":
        page.goto(other)
    elif how == "reload":
        page.reload()
    else:
        page.set_content(FRAME.replace("go", "else"))
    file = {"name": "a.txt", "mimeType": "text/plain", "buffer": b"x"}
    calls = (
        ("text_content", button.text_content), ("inner_text", button.inner_text), ("inner_html", button.inner_html),
        ("get_attribute", lambda: button.get_attribute("id")), ("input_value", field.input_value), ("bounding_box", button.bounding_box),
        ("click", button.click), ("dblclick", button.dblclick),
        ("hover", button.hover), ("tap", button.tap),
        ("fill", lambda: field.fill("x")), ("type", lambda: field.type("x")),
        ("press", lambda: field.press("a")), ("focus", field.focus), ("check", box.check),
        ("uncheck", box.uncheck), ("select_option", lambda: menu.select_option(index=1)),
        ("select_text", field.select_text),
        ("click force", lambda: button.click(force=True)), ("dblclick force", lambda: button.dblclick(force=True)),
        ("hover force", lambda: button.hover(force=True)), ("fill force", lambda: field.fill("x", force=True)),
        ("check force", lambda: box.check(force=True)), ("uncheck force", lambda: box.uncheck(force=True)),
        ("select_option force", lambda: menu.select_option(index=1, force=True)),
        ("select_text force", lambda: field.select_text(force=True)),
        ("set_input_files", lambda: upload.set_input_files(file)),
        ("set_input_files never attached", lambda: loose.set_input_files(file)),
        ("dispatch_event", lambda: button.dispatch_event("click")),
        ("scroll_into_view", button.scroll_into_view_if_needed),
        ("screenshot", lambda: len(button.screenshot()) > 0),
        ("evaluate", lambda: thing.evaluate("t => t.a")), ("evaluate_handle", lambda: bool(thing.evaluate_handle("t => t.a"))),
        ("json_value", thing.json_value), ("as an argument", lambda: frame.evaluate("t => t.a", thing)),
        ("node as an argument", lambda: frame.evaluate("e => 1", button)),
        ("node evaluate", lambda: button.evaluate("e => e.id")),
        ("get_property", lambda: bool(thing.get_property("a"))), ("get_properties", lambda: len(thing.get_properties())),
        ("primitive json_value", number.json_value), ("primitive get_properties", lambda: len(number.get_properties())),
        ("primitive evaluate", lambda: number.evaluate("n => n")),
        ("code that is not a function", lambda: thing.evaluate("window.x = 1")),
        ("what that code left", lambda: frame.evaluate("() => window.x === undefined ? 'nothing' : window.x")),
        ("owner_frame", lambda: bool(button.owner_frame())), ("content_frame", lambda: bool(button.content_frame())),
        ("is_visible", button.is_visible), ("is_hidden", button.is_hidden), ("is_enabled", button.is_enabled),
        ("is_disabled", button.is_disabled), ("is_checked", box.is_checked), ("is_editable", field.is_editable),
        ("query_selector", lambda: bool(group.query_selector("p"))), ("query_selector_all", lambda: len(group.query_selector_all("p"))),
        ("eval_on_selector", lambda: group.eval_on_selector("p", "e => e.textContent")),
        ("eval_on_selector_all", lambda: group.eval_on_selector_all("p", "all => all.length")),
        ("wait_for_selector", lambda: bool(group.wait_for_selector("p"))),
        ("wait_for_element_state visible", lambda: button.wait_for_element_state("visible")),
        ("wait_for_element_state hidden", lambda: button.wait_for_element_state("hidden")),
        ("dispose", button.dispose), ("after dispose", button.text_content),
        ("frame.title", frame.title), ("frame.evaluate", lambda: frame.evaluate("() => 1")),
    )
    return {name: _said(call) for name, call in calls}


def _differences(case, ours, stock):
    """The rows that are not as declared: (case, call, ours, stock)."""
    wrong = []
    for call, said in ours.items():
        if (case[1], call) in NOT_HERE:
            continue
        declared = _declared(case[1], call)
        if declared is None:
            good = said == stock[call]
        else:
            good = said.startswith(declared) and not stock[call].startswith(declared)
        if not good:
            wrong.append((" ".join(case), call, said, stock[call]))
    return wrong


def _routes(sites):
    for site, where in (("A", "same"), ("B", "other")):
        sites.route(site, "/in", FRAME)
        sites.route(site, "/other", FRAME.replace("go", "else"))
        sites.route(site, "/waiting", WAITING)
        sites.route("A", "/top-" + where, PAGE.format(sites.url(site, "/in")))
        sites.route("A", "/waits-" + where, PAGE.format(sites.url(site, "/waiting")))
    sites.route("A", "/navigates", NAVIGATES)
    sites.route("A", "/opens", OPENS)
    sites.route("A", "/closes", CLOSES)
    sites.route("A", "/redrawn", REDRAWN)


def _on_stock(measure):
    with stock_client()() as playwright:
        browser = playwright.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
        try:
            return measure(browser.new_context().new_page())
        finally:
            browser.close()


def _on_ours(firefox_binary, measure, humanize=False):
    with launch(firefox_binary, humanize=humanize) as browser:
        return measure(new_page(browser)[1])


def test_a_handle_that_is_gone_says_what_stock_says(firefox_binary, record_property):
    with Sites() as sites:
        _routes(sites)

        def every_case(page):
            return {case: _steps(page, sites, *case) for case in CASES}

        stock = _on_stock(every_case)
        ours = _on_ours(firefox_binary, every_case)
        # with the hand, for a node that was gone before the gesture
        by_hand = _on_ours(firefox_binary, lambda page: _steps(page, sites, "same", "set_content"), humanize=True)
    for case in CASES:
        record_property(" ".join(case), json.dumps({"stock": stock[case], "ours": ours[case]}))
    wrong = [row for case in CASES for row in _differences(case, ours[case], stock[case])]
    wrong += _differences(("same", "set_content"), by_hand, stock["same", "set_content"])
    assert not wrong, "\n" + "\n".join(" | ".join(row) for row in wrong)


def _leaving(page, sites, where, site):
    """The calls under way on a handle when its document goes; `site` is where the page goes."""
    out = {}
    page.goto(sites.url("A", "/in"))
    thing = page.evaluate_handle("() => ({a: 1})")
    out[where + " evaluate, navigated"] = _said(functools.partial(
        thing.evaluate, "(t, u) => { location.href = u; return new Promise(() => {}); }", sites.url(site, "/other")))
    page.wait_for_url("**/other")
    page.goto(sites.url("A", "/in"))
    button = page.query_selector("#b")
    page.evaluate("u => { setTimeout(() => { location.href = u; }, 2000); }", sites.url(site, "/other"))
    out[where + " wait_for_element_state, navigated"] = _said(functools.partial(
        button.wait_for_element_state, "hidden"))
    page.wait_for_url("**/other")
    return out


def _under_way(page, sites):
    """What a call says when what it holds goes while it is running, and what a click says that takes its page with it."""
    out = {**_leaving(page, sites, "same", "A"), **_leaving(page, sites, "other", "B")}
    page.goto(sites.url("A", "/navigates"))
    leave = page.query_selector("#c")
    out["a click that navigates"] = _said(lambda: leave.click())
    page.wait_for_url("**/other")
    page.goto(sites.url("A", "/opens"))
    with page.expect_popup() as opened:
        open_by_key(page, "#o")
    popup = opened.value
    close = popup.wait_for_selector("#c")
    out["a click that closes the page"] = _said(lambda: close.click())
    return out


def test_a_call_under_way_when_what_it_holds_goes_says_what_stock_says(firefox_binary, record_property):
    with Sites() as sites:
        _routes(sites)

        def run(page):
            return _under_way(page, sites)

        stock = _on_stock(run)
        ours = {hand: _on_ours(firefox_binary, run, humanize=hand) for hand in (False, True)}
    record_property("under way", json.dumps({"stock": stock, "ours": ours[False], "by hand": ours[True]}))
    wrong = [(hand, call, said, stock[call]) for hand, rows in ours.items() for call, said in rows.items() if said != stock[call]]
    assert not wrong, "\n" + "\n".join(" | ".join(map(str, row)) for row in wrong)


PENDING = "() => new Promise(() => {})"
#: Every call on a handle that waits, and the element it is asked of.
UNDER_WAY = {
    "click": ("#b", lambda held: held.click()), "dblclick": ("#b", lambda held: held.dblclick()),
    "hover": ("#h", lambda held: held.hover()), "fill": ("#i", lambda held: held.fill("x")),
    "check": ("#c", lambda held: held.check()), "uncheck": ("#c1", lambda held: held.uncheck()),
    "select_option": ("#s", lambda held: held.select_option("b")), "select_text": ("#h", lambda held: held.select_text()),
    "scroll_into_view": ("#h", lambda held: held.scroll_into_view_if_needed()),
    "screenshot": ("#h", lambda held: held.screenshot()),
    "wait enabled": ("#b", lambda held: held.wait_for_element_state("enabled")),
    "wait visible": ("#h", lambda held: held.wait_for_element_state("visible")),
    "wait hidden": ("#d", lambda held: held.wait_for_element_state("hidden")),
    "wait_for_selector": ("#d", lambda held: held.wait_for_selector("i")),
    "evaluate": ("#d", lambda held: held.evaluate(PENDING)),
    "evaluate_handle": ("#d", lambda held: held.evaluate_handle(PENDING)),
    "eval_on_selector": ("#d", lambda held: held.eval_on_selector("p", PENDING)),
    "eval_on_selector_all": ("#d", lambda held: held.eval_on_selector_all("p", PENDING)),
}


def _held_then_gone(page, sites, where, how):
    """What every call of `UNDER_WAY` says when its frame, of the `where` site, is removed or navigated while it waits."""
    out = {}
    target = "" if how == "removed" else sites.url("A" if where == "same" else "B", "/other")
    for name, (selector, call) in UNDER_WAY.items():
        page.goto(sites.url("A", "/waits-" + where))
        page.wait_for_selector("#f")
        frame = next(f for f in page.frames if f != page.main_frame)
        frame.wait_for_selector("#d")
        held = frame.query_selector(selector)
        page.evaluate("""url => { setTimeout(() => {
            const f = document.getElementById('f'); if (url) f.src = url; else f.remove(); }, 700); }""", target)
        out[name] = _said(functools.partial(call, held))
    return out


def _declared_under_way(name, stock):
    """What we say where stock says something else; None where we say what it says."""
    if name == "screenshot":  # [F625] we refuse a node that is not displayed as not visible, at once
        return "Error: Element is not visible"
    # stock can let the engine's own text out of the adoption of the node
    if "Page.adoptNode" in stock:
        return NOT_ATTACHED
    return None


@pytest.mark.wall_clock  # the call has to reach the browser before the page's timer does
@pytest.mark.parametrize("where, how", [("same", "removed"), ("same", "navigated"), ("other", "navigated")],
                         ids=["removed", "navigated", "navigated-other-site"])
def test_a_call_waiting_when_its_frame_goes_says_what_stock_says(firefox_binary, record_property, where, how):
    with Sites() as sites:
        _routes(sites)

        def run(page):
            return _held_then_gone(page, sites, where, how)

        stock = _on_stock(run)
        ours = _on_ours(firefox_binary, run)
    record_property("waiting", json.dumps({"stock": stock, "ours": ours}))
    late = {name: said for name, said in stock.items()
            if said.startswith(("ok", "TimeoutError")) or said == "Error: Frame was detached"}
    assert not late, f"stock's call was not under way when the frame went: {late!r}"
    wrong = []
    for name, said in ours.items():
        declared = _declared_under_way(name, stock[name])
        if declared is None:
            good = said == stock[name]
        else:
            good = said.startswith(declared) and not stock[name].startswith(declared)
        if not good:
            wrong.append((name, said, stock[name]))
    assert not wrong, "\n" + "\n".join(" | ".join(row) for row in wrong)


FIELDS = [(field, how) for field in ("i", "e") for how in ("fill", "type")]


def _redrawn(page, sites):
    out = {}
    for field, how in FIELDS:
        page.goto(sites.url("A", "/redrawn"))
        held = page.query_selector("#" + field)
        said = _said(functools.partial(getattr(held, how), "ab"))
        page.wait_for_function("old => !old.isConnected", arg=held)
        out[f"{how} {field}"] = (field, said, page.evaluate("() => log"))
    return out


def test_a_field_redrawn_while_the_hand_pauses_gets_no_key(firefox_binary, record_property):
    """[F609] The one difference of a field that goes under the action: the hand waits between the focus and the text (the
    pauses of seed 42 are over a second), stock does not. Stock has written the text by the time the page redraws the
    field; we say the field is no longer there, and no key and no text reaches any other."""
    with Sites() as sites:
        _routes(sites)

        def run(page):
            return _redrawn(page, sites)

        stock = _on_stock(run)
        ours = _on_ours(firefox_binary, run, humanize=True)
    record_property("redrawn", json.dumps({"stock": stock, "ours": ours}))
    for name, (field, said, heard) in stock.items():
        assert said == "ok: None" and ["input", field, "ab"] in heard, f"stock, {name}: {said}, the page heard {heard!r}"
    assert {name: (said, heard) for name, (_, said, heard) in ours.items()} == {name: (NOT_ATTACHED, []) for name in ours}
