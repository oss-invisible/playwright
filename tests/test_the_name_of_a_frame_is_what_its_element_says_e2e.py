"""`frame.name` is what stock Playwright says it is, and keeping it costs the page nothing it could read.

The name is read from the <iframe> (name, else id) when its frame commits a document: a rename alone does not reach the
client. Every expectation of a name after a change is what stock Playwright's Firefox reads through the same steps in
the same run. The name of a frame of another site exists only in the process of its embedder, so the engine watches the
element there, and the commit of the frame does not wait for that process. A page can read the order of its microtasks, which an observer written in script would change, and time a loop
of attribute changes, which an observer that says each one would slow.
"""
from __future__ import annotations

import threading

import pytest

from _fission_frames import Sites, launch, new_page, wait_for
from _persona_live import stock_playwright
from _popup_geometry import in_a_thread_of_its_own
import _reference_profile

pytestmark = pytest.mark.e2e

CHILD = "<!doctype html><title>child</title>child"

#: name, else id, else nothing, as frame.name reads an <iframe>.
ELEMENTS = {"named": "name='n' id='i'", "by-id": "id='only-id'", "bare": ""}
EXPECTED = {"named": "n", "by-id": "only-id", "bare": ""}


@pytest.fixture
def sites():
    with Sites() as s:
        for site in ("A", "B"):
            for path in ("/child", *("/child-%s" % key for key in ELEMENTS)):
                s.route(site, path, CHILD)
        s.route("A", "/top", "<!doctype html><title>top</title><body></body>")
        yield s


@pytest.fixture
def page(firefox_binary, sites):
    with launch(firefox_binary) as browser:
        context, page = new_page(browser)
        page.goto(sites.url("A", "/top"))
        yield page
        context.close()


def _add(page, attributes, url):
    """Appends an <iframe> with those attributes and returns the client's frame of it, once it has loaded."""
    before = set(page.frames)
    page.evaluate("([attributes, url]) => new Promise(done => {"
                  "  document.body.insertAdjacentHTML('beforeend', `<iframe ${attributes}></iframe>`);"
                  "  const frame = document.body.lastElementChild; frame.onload = () => done(); frame.src = url; })",
                  [attributes, url])
    assert wait_for(page, lambda: set(page.frames) - before and list(set(page.frames) - before)[0].url == url)
    return (set(page.frames) - before).pop()


def _go(page, frame, index, url):
    """Navigates the <iframe> number `index` from its element and waits for its document."""
    page.evaluate("([index, url]) => new Promise(done => {"
                  "  const frame = document.querySelectorAll('iframe')[index];"
                  "  frame.onload = () => done(); frame.src = url; })", [index, url])
    # On a red: what the page says the <iframe> holds, and every frame the client has, so the artifact tells a navigation
    # the client was not told of from a document that never changed.
    assert wait_for(page, lambda: frame.url == url), "%r, not %r; the element holds %r, detached %r, the client has %r" % (
        frame.url, url, page.evaluate("index => { try { return document.querySelectorAll('iframe')[index].contentWindow.location.href; }"
                                      " catch (error) { return error.name; } }", index),
        frame.is_detached(), [f.url for f in page.frames])


def _read(page, frame):
    page.evaluate("1")      # what the client was told before this answer is read
    return frame.name


def _as_stock(page, sites, steps):
    """`steps(page, sites)` returns the names it read: on stock Playwright's Firefox first, then on ours, equal."""
    def on_stock():
        with stock_playwright()() as p:
            browser = p.firefox.launch(headless=True, firefox_user_prefs=_reference_profile.prefs())
            try:
                control = browser.new_page()
                control.goto(sites.url("A", "/top"))
                return steps(control, sites)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    ours = steps(page, sites)
    assert ours == stock, "ours reads %r, stock reads %r" % (ours, stock)


def _named(page, frame, name):
    assert wait_for(page, lambda: frame.name == name), "%r is named %r, not %r" % (frame.url, frame.name, name)


@pytest.mark.parametrize("site", ["A", "B"])
def test_a_frame_is_named_by_its_element_and_renamed_with_it(page, sites, site, engine_at_least):
    engine_at_least("firefox-78")
    other = "B" if site == "A" else "A"

    def steps(page, sites):
        frames, read = [], []
        for key, attributes in ELEMENTS.items():
            frames.append(_add(page, attributes, sites.url(site, "/child-%s" % key)))
            read.append((key, _read(page, frames[-1])))
        first = frames[0]
        page.evaluate("document.querySelector('iframe').name = 'renamed'")
        read.append(("renamed", _read(page, first)))
        _go(page, first, 0, sites.url(site, "/child"))
        read.append(("renamed, same site", _read(page, first)))
        page.evaluate("document.querySelector('iframe').name = 'again'")
        _go(page, first, 0, sites.url(other, "/child"))
        read.append(("renamed, other site", _read(page, first)))
        page.evaluate("document.querySelector('iframe').removeAttribute('name')")
        _go(page, first, 0, sites.url(site, "/child-named"))
        read.append(("name removed", _read(page, first)))
        assert [name for key, name in read[:3]] == [EXPECTED[key] for key in ELEMENTS], read
        return read

    _as_stock(page, sites, steps)


@pytest.mark.parametrize("site", ["A", "B"])
def test_a_change_of_the_name_queues_no_microtask_before_the_pages_own(page, sites, site):
    """Retail runs the page's promise, queued first, before the observer the page's second change wakes."""
    _add(page, "name='f'", sites.url(site, "/child"))
    order = page.evaluate("() => new Promise(done => {"
                          "  const log = [], frame = document.querySelector('iframe');"
                          "  frame.name = 'x';"
                          "  Promise.resolve().then(() => log.push('promise'));"
                          "  new MutationObserver(() => log.push('observer')).observe(document.body, {attributes: true});"
                          "  document.body.setAttribute('a', '1');"
                          "  setTimeout(() => done(log), 0); })")
    assert order == ["promise", "observer"]


def test_a_loop_of_changes_on_a_frame_costs_what_it_costs_on_any_element(page, sites, engine_at_least):
    """The same 100,000 changes of `id` on the <iframe> and on a <div>, the best of five of each."""
    engine_at_least("firefox-78")

    def steps(page, sites):
        frame = _add(page, "id='f'", sites.url("B", "/child"))
        page.evaluate("() => { const frame = document.querySelector('iframe');"
                      "  for (let i = 0; i < 100000; i++) frame.id = 'v' + i; }")
        read = [_read(page, frame)]
        _go(page, frame, 0, sites.url("B", "/child-bare"))
        read.append(_read(page, frame))
        return read

    _as_stock(page, sites, steps)
    page.evaluate("document.querySelector('iframe').remove()")
    _add(page, "id='f'", sites.url("B", "/child"))
    page.evaluate("document.body.appendChild(document.createElement('div')).id = 'd'")
    best = page.evaluate("() => { const run = element => { let best = Infinity; for (let r = 0; r < 5; r++) {"
                         "  const from = performance.now(); for (let i = 0; i < 100000; i++) element.id = 'v' + i;"
                         "  best = Math.min(best, performance.now() - from); } return best; };"
                         "  return [run(document.querySelector('iframe')), run(document.querySelector('div'))]; }")
    on_frame, on_div = best
    assert on_frame < 2 * on_div + 5, "%.1f ms on the frame, %.1f ms on a div" % (on_frame, on_div)


def test_frames_of_another_site_that_come_and_go_keep_their_names_and_leave_nothing(page, sites):
    for i in range(50):
        frame = _add(page, "name='n%d'" % i, sites.url("B", "/child"))
        _named(page, frame, "n%d" % i)
        page.evaluate("document.querySelector('iframe').remove()")
        assert wait_for(page, lambda: page.frames == [page.main_frame])


def test_a_name_set_after_the_frame_is_appended_reaches_the_client(page, sites, engine_at_least):
    engine_at_least("firefox-78")

    def steps(page, sites):
        # the name is set in the script that inserted the element: before the frame commits its document
        before = set(page.frames)
        page.evaluate("url => new Promise(done => {"
                      "  const frame = document.body.appendChild(document.createElement('iframe'));"
                      "  frame.name = 'late'; frame.onload = () => done(); frame.src = url; })",
                      sites.url("B", "/child"))
        assert wait_for(page, lambda: [f for f in set(page.frames) - before if f.url == sites.url("B", "/child")])
        early = (set(page.frames) - before).pop()
        read = [("before the commit", _read(page, early))]
        # the name is set after the frame has its document
        frame = _add(page, "", sites.url("B", "/child"))
        page.evaluate("document.querySelectorAll('iframe')[1].name = 'later'")
        read.append(("after the load", _read(page, frame)))
        _go(page, frame, 1, sites.url("B", "/child-bare"))
        read.append(("after the next commit", _read(page, frame)))
        return read

    _as_stock(page, sites, steps)


def test_a_name_set_before_a_cross_site_navigation_holds_while_the_embedder_is_busy(page, sites, engine_at_least):
    engine_at_least("firefox-78")
    frame = _add(page, "name='before'", sites.url("A", "/child"))
    page.evaluate("url => { const frame = document.querySelector('iframe'); frame.name = 'z'; frame.src = url;"
                  "  const until = performance.now() + 2500; while (performance.now() < until) {} }",
                  sites.url("B", "/child"))
    assert wait_for(page, lambda: frame.url == sites.url("B", "/child"))
    _named(page, frame, "z")


def test_the_commit_of_a_frame_of_another_site_does_not_wait_for_its_busy_embedder(page, sites, engine_at_least):
    """The embedder is held in a synchronous request while the frame of the other site navigates itself: the client is
    told the new document, with the name of its element, before the embedder is released."""
    engine_at_least("firefox-78")
    held, release = threading.Event(), threading.Event()

    def hold(request):
        held.set()
        release.wait(60)
        return "done"

    sites.route("A", "/hold", hold)
    frame = _add(page, "name='kept'", sites.url("B", "/child"))
    # in a task of its own, so that this call is answered before the request blocks the process
    page.evaluate("() => { requestAnimationFrame(() => { const request = new XMLHttpRequest();"
                  "  request.open('GET', '/hold', false); request.send(); }); }")
    try:
        assert held.wait(15), "the embedder never asked"
        url = sites.url("B", "/child-named")
        frame.evaluate("url => { location.assign(url); }", url)
        frame.wait_for_url(url, wait_until="commit")     # an embedder asked for the name answers after the release
        assert frame.name == "kept", frame.name
    finally:
        release.set()
