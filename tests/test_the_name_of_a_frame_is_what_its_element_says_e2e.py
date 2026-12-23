"""`frame.name` is what the <iframe> says (name, else id), and asking for it costs the page nothing it could read.

The name of a frame of another site exists only in the process of its embedder, so the engine watches the element
there. A page can read the order of its microtasks, which an observer written in script would change, and time a loop
of attribute changes, which an observer that says each one would slow.
"""
from __future__ import annotations

import pytest

from _fission_frames import Sites, launch, new_page, wait_for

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


def _named(page, frame, name):
    assert wait_for(page, lambda: frame.name == name), "%r is named %r, not %r" % (frame.url, frame.name, name)


@pytest.mark.parametrize("site", ["A", "B"])
def test_a_frame_is_named_by_its_element_and_renamed_with_it(page, sites, site, engine_at_least):
    engine_at_least("firefox-78")
    for key, attributes in ELEMENTS.items():
        frame = _add(page, attributes, sites.url(site, "/child-%s" % key))
        _named(page, frame, EXPECTED[key])
    first = page.frames[1]
    page.evaluate("document.querySelector('iframe').name = 'renamed'")
    _named(page, first, "renamed")
    page.evaluate("document.querySelector('iframe').removeAttribute('name')")
    _named(page, first, "i")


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


def test_a_loop_of_changes_on_a_frame_costs_what_it_costs_on_any_element(page, sites):
    """The same 100,000 changes of `id` on the <iframe> and on a <div>, the best of five of each."""
    _add(page, "id='f'", sites.url("B", "/child"))
    page.evaluate("document.body.appendChild(document.createElement('div')).id = 'd'")
    best = page.evaluate("() => { const run = element => { let best = Infinity; for (let r = 0; r < 5; r++) {"
                         "  const from = performance.now(); for (let i = 0; i < 100000; i++) element.id = 'v' + i;"
                         "  best = Math.min(best, performance.now() - from); } return best; };"
                         "  return [run(document.querySelector('iframe')), run(document.querySelector('div'))]; }")
    on_frame, on_div = best
    assert on_frame < 2 * on_div + 5, "%.1f ms on the frame, %.1f ms on a div" % (on_frame, on_div)
    _named(page, page.frames[1], "v99999")


def test_frames_of_another_site_that_come_and_go_keep_their_names_and_leave_nothing(page, sites):
    for i in range(50):
        frame = _add(page, "name='n%d'" % i, sites.url("B", "/child"))
        _named(page, frame, "n%d" % i)
        page.evaluate("document.querySelector('iframe').remove()")
        assert wait_for(page, lambda: page.frames == [page.main_frame])


def test_a_name_set_after_the_frame_is_appended_reaches_the_client(page, sites, engine_at_least):
    engine_at_least("firefox-78")
    frame = _add(page, "", sites.url("B", "/child"))
    _named(page, frame, "")
    page.evaluate("document.querySelector('iframe').name = 'late'")
    _named(page, frame, "late")


def test_a_name_set_before_a_cross_site_navigation_holds_while_the_embedder_is_busy(page, sites, engine_at_least):
    engine_at_least("firefox-78")
    frame = _add(page, "name='before'", sites.url("A", "/child"))
    page.evaluate("url => { const frame = document.querySelector('iframe'); frame.name = 'z'; frame.src = url;"
                  "  const until = performance.now() + 2500; while (performance.now() < until) {} }",
                  sites.url("B", "/child"))
    assert wait_for(page, lambda: frame.url == sites.url("B", "/child"))
    _named(page, frame, "z")
