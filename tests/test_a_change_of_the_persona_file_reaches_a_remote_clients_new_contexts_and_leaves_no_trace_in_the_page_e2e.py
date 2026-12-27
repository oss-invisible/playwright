"""What a page reads after a change of the persona file, from a client of a served browser and from a page that watches itself.

The file is ``persona.json`` of the profile of the session (`invisible_core.persona_file`); the browser looks at it every second and applies a change of the
values a person may change while it runs: the zone, the languages and the position of the contexts that follow the session, and the GPU.

1. A context a REMOTE client makes after a change. The client (stock Playwright over ``connect``) writes no ``timezone_id``, ``locale`` or ``geolocation``,
   so the served browser gives the context what the session declares NOW: the page reads the new zone (``Intl.DateTimeFormat``), the new
   ``navigator.languages`` and ``navigator.language``, and the new position (``getCurrentPosition``, the permission granted by the client), not the ones
   of the launch. A context in which the client wrote its own zone keeps it across a later change, as in retail Playwright a context's own zone is its own.
   The marker that the change was applied is the zone a context made BEFORE the change reads; a context made after it is made under the lock of a change.
2. Nothing of ours in the page. In an ordinary page, before and after a change of the file (the languages and the GPU in one save, then the GPU alone,
   then the zone alone):
   * the own property names of ``window`` and ``navigator`` and of ``Window.prototype`` and ``Navigator.prototype`` are the same, none added or taken away;
   * ONE ``languagechange`` came for the new list (what Firefox does for a change of ``intl.accept_languages``) and no event of any other type, for the
     list, for the GPU alone and for the zone alone; a listener per event type of ``window`` hears them, in capture;
   * no name of the page's globals, no error text and no stack (the page's own at its load, and the one of each event the listener heard) holds ``juggler``,
     ``invisible``, ``persona`` or ``stealth``, and the getter of ``navigator.languages`` is still the native function.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from _persona_live import DEADLINE_S, another_gpu, edit, launched_values, other_than_born, serving, stock_playwright
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: A machine that has another GPU of the pool to change to live: the core refuses one whose device does not decode AV1 as its own does, and the
#: machine of seed 43 (a card without AV1) had none of another vendor.
SEED = 44

# Candidates for what the file names: the zone and the lists a launch holds are not known in advance (with no ``timezone=`` the zone comes from the exit the
# launch measures), so each test picks from these the values that differ from the ones the launch wrote (``_persona_live.other_than_born``).
LISTS = (("it-IT", "it", "en-US", "en"), ("fr-FR", "fr", "en-US", "en"), ("es-ES", "es", "en-US", "en"))
ZONES = ("America/Chicago", "Pacific/Auckland", "Asia/Tokyo", "America/New_York")

PAGE = b"<!doctype html><title>persona</title><p>page"

READ = """() => ({zone: Intl.DateTimeFormat().resolvedOptions().timeZone, languages: Array.from(navigator.languages), language: navigator.language})"""
ZONE = "() => Intl.DateTimeFormat().resolvedOptions().timeZone"
POSITION = """() => new Promise(resolve => {
  const timer = setTimeout(() => resolve({timeout: true}), 30000);
  navigator.geolocation.getCurrentPosition(
    p => { clearTimeout(timer); resolve({lat: p.coords.latitude, lon: p.coords.longitude}); },
    e => { clearTimeout(timer); resolve({error: e.code, message: e.message}); });
})"""


@pytest.fixture
def pages():
    with serving({"/": ("text/html", PAGE)}) as base:
        yield base


@pytest.fixture
def served(firefox_binary):
    from invisible_playwright._juggler.remote import launch_server
    server = launch_server(headless=True, binary_path=firefox_binary, seed=SEED, locale="en-US", timezone="Europe/Rome")
    try:
        yield server
    finally:
        server.close()


@pytest.fixture
def client(served):
    """The stock client connected to the served browser, closed after the test (the served browser stays)."""
    with stock_playwright()() as p:
        browser = p.firefox.connect(served.ws_endpoint)
        try:
            yield browser
        finally:
            browser.close()


def _profile(served) -> Path:
    """The profile the served browser made for its session: the folder of the file its watcher looks at."""
    watcher = served._browser._persona_watcher
    assert watcher is not None, "the served browser watches no persona file"
    return Path(watcher.path).parent


def _held(served) -> str:
    """What the served browser holds now, for the message of an assertion that fails: the zone and the languages of its values (`live.values`), the fields of
    the session that still follow the exit (`_exit_follows`: `op_set_session_geo` puts the exit's zone back while "timezone" is in it) and what each context
    it has made follows (`follows`)."""
    browser = served._browser
    live = browser.live
    values = "no live state" if live is None else "zone=%s languages=%s" % (live.values.timezone, live.values.languages)
    return "server holds [%s; exit_follows=%s; contexts=%s]" % (
        values, sorted(browser._exit_follows), [(c.context_id, sorted(c.follows)) for c in browser.contexts])


def _page(browser, base, **options):
    page = browser.new_context(**options).new_page()
    page.goto(base + "/", timeout=30_000)
    return page


def test_a_context_a_remote_client_makes_after_a_change_has_the_zone_the_languages_and_the_position_of_the_file(served, client, pages):
    from invisible_core.persona_file import Location
    profile = _profile(served)
    before = launched_values(profile)
    existing = _page(client, pages)
    def pump():
        existing.wait_for_timeout(50)

    assert existing.evaluate(READ) == {"zone": "Europe/Rome", "languages": list(before.languages), "language": before.languages[0]}

    position = Location(41.9, 12.5, 4000.0)
    zone = other_than_born("zone", before.timezone, ZONES)
    languages = other_than_born("list of languages", before.languages, LISTS)
    edit(profile, timezone=zone, languages=languages, location=position)
    assert wait_until(lambda: existing.evaluate(READ)["zone"] == zone, DEADLINE_S, pump), (
        "a context that existed read %r after the file named another zone" % (existing.evaluate(READ),))
    expected = {"zone": zone, "languages": list(languages), "language": languages[0]}
    assert wait_until(lambda: existing.evaluate(READ) == expected, DEADLINE_S, pump), "a context that existed reads %r, the file says %r" % (existing.evaluate(READ), expected)

    held_before = _held(served)                                      # after the change of the file, before the context is made
    fresh = _page(client, pages, permissions=["geolocation"])       # the client writes no zone, no language and no position of its own
    assert fresh.evaluate(READ) == expected, "a context a remote client made after the change reads what the session had at its launch; before newContext %s; after %s" % (held_before, _held(served))
    assert fresh.evaluate(POSITION) == {"lat": 41.9, "lon": 12.5}, "a context a remote client made after the change reads another position than the file's; before newContext %s; after %s" % (held_before, _held(served))


def test_a_context_in_which_the_remote_client_wrote_its_zone_keeps_it_across_a_change(served, client, pages):
    profile = _profile(served)
    born = launched_values(profile).timezone
    first = other_than_born("zone", born, ZONES)
    second = other_than_born("zone", born, ZONES, apart=(first,))
    tokyo = other_than_born("zone of the client's own context", born, ZONES, apart=(first, second))     # the zone the client writes for one context
    existing = _page(client, pages)
    def pump():
        existing.wait_for_timeout(50)


    edit(profile, timezone=first)
    assert wait_until(lambda: existing.evaluate(ZONE) == first, DEADLINE_S, pump), "a context that existed read %s after the file named %s; %s" % (existing.evaluate(ZONE), first, _held(served))
    held_before = _held(served)                                      # after the change of the file, before the contexts are made
    own = _page(client, pages, timezone_id=tokyo)
    assert own.evaluate(ZONE) == tokyo, "the zone the client wrote for its context is not the one the page reads; before newContext %s; after %s" % (held_before, _held(served))
    followed = _page(client, pages)
    assert followed.evaluate(ZONE) == first, "a context made after the first change reads %s; before newContext %s; after %s" % (followed.evaluate(ZONE), held_before, _held(served))

    edit(profile, timezone=second)
    assert wait_until(lambda: existing.evaluate(ZONE) == second, DEADLINE_S, pump), "a context that existed read %s after the file named %s; %s" % (existing.evaluate(ZONE), second, _held(served))
    assert wait_until(lambda: followed.evaluate(ZONE) == second, DEADLINE_S, pump), "a context made after the first change did not follow the second: %s; %s" % (followed.evaluate(ZONE), _held(served))
    assert own.evaluate(ZONE) == tokyo, "a change of the file took the zone away from a context whose zone the client wrote; %s" % _held(served)


# --- 2. nothing of ours in the page ----------------------------------------------------------------------------------------------------------------------
TRACE_PAGE = b"""<!doctype html><title>trace</title>
<script>
window.__recording = false;
window.__events = [];
window.__stack_at_load = (function f() { try { null.x; } catch (e) { return String(e.stack) + ' | ' + e.message; } })();
for (const name of new Set((function* () { for (const key in window) yield key; })())) {
  if (name.startsWith('on') && window[name] === null) {
    window.addEventListener(name.slice(2), event => {
      if (window.__recording) window.__events.push({type: event.type, stack: String(new Error().stack)});
    }, true);
  }
}
</script><p>trace"""

LOOK = """() => {
  const gl = document.createElement('canvas').getContext('webgl');
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  const renderer = String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL));
  const lose = gl.getExtension('WEBGL_lose_context');
  if (lose) lose.loseContext();
  return {
    names: {
      window: Object.getOwnPropertyNames(window).sort(),
      navigator: Object.getOwnPropertyNames(navigator).sort(),
      window_prototype: Object.getOwnPropertyNames(Window.prototype).sort(),
      navigator_prototype: Object.getOwnPropertyNames(Navigator.prototype).sort(),
    },
    getter: Function.prototype.toString.call(Object.getOwnPropertyDescriptor(Navigator.prototype, 'languages').get),
    events: window.__events.slice(),
    renderer,
    languages: Array.from(navigator.languages),
    zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  };
}"""

OURS = re.compile(r"juggler|invisible|persona|stealth", re.IGNORECASE)
# Names the pattern takes but that stock Firefox has on window: window.personalbar is a standard attribute (BarProp), Window.webidl:191 of the engine source,
# the same in every retail Firefox. Excluded by exact name; the pattern is not narrowed, so any other word of ours that holds "persona" stays caught.
STOCK_NAMES_THE_PATTERN_TAKES = frozenset({"personalbar"})
CHANGES = ("languages_and_gpu", "gpu_only", "zone_only")


@pytest.fixture(scope="module")
def run(firefox_binary, tmp_path_factory):
    """One browser; what the page reads at the start and after each of three changes of the file: the languages and the GPU in one save, the GPU alone
    (back to the machine's own), the zone alone."""
    from invisible_playwright import InvisiblePlaywright
    profile = tmp_path_factory.mktemp("persona-profile")
    phases = {}
    for change in CHANGES:
        phases[change + "_settled"], phases[change] = False, {}
    with serving({"/": ("text/html", TRACE_PAGE)}) as base:
        with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False,
                                 profile_dir=profile) as context:
            page = context.new_page()
            page.goto(base + "/", wait_until="load", timeout=30_000)
            page.evaluate("() => { window.__recording = true; }")      # what the load and the first paint say is not a change of the file
            def pump():
                page.wait_for_timeout(100)

            phases["stack_at_load"] = page.evaluate("() => window.__stack_at_load")
            phases["start"] = start = page.evaluate(LOOK)
            started = launched_values(profile)
            other = another_gpu(started)
            languages = other_than_born("list of languages", started.languages, LISTS)
            zone = other_than_born("zone", started.timezone, ZONES)

            edit(profile, languages=languages, gpu=other)
            current = {}

            def has_the_list_and_the_gpu():
                current.update(page.evaluate(LOOK))
                return (current["languages"] == list(languages) and current["renderer"] != start["renderer"]
                        and "languagechange" in [e["type"] for e in current["events"]])

            phases["languages_and_gpu_settled"] = wait_until(has_the_list_and_the_gpu, DEADLINE_S, pump)
            phases["languages_and_gpu"] = dict(current)
            if not phases["languages_and_gpu_settled"]:
                return phases

            edit(profile, gpu=started.gpu)

            def has_the_first_gpu():
                current.update(page.evaluate(LOOK))
                return current["renderer"] == start["renderer"]

            phases["gpu_only_settled"] = wait_until(has_the_first_gpu, DEADLINE_S, pump)
            phases["gpu_only"] = dict(current)
            if not phases["gpu_only_settled"]:
                return phases

            edit(profile, timezone=zone)

            def has_the_zone():
                current.update(page.evaluate(LOOK))
                return current["zone"] == zone

            phases["zone_only_settled"] = wait_until(has_the_zone, DEADLINE_S, pump)
            phases["zone_only"] = dict(current)
    return phases


def _settled(run, change):
    assert run[change + "_settled"], "the page never read the change of the file (%s): last read %r" % (change, run[change])


def test_a_change_of_the_file_adds_no_name_and_takes_none_away_from_the_page_or_its_prototypes(run):
    for change in CHANGES:
        _settled(run, change)
        for where, names in run["start"]["names"].items():
            now = run[change]["names"][where]
            assert now == names, "after %s the own names of %s differ: added %r, taken away %r" % (change, where, sorted(set(now) - set(names)), sorted(set(names) - set(now)))


def test_a_new_list_is_one_languagechange_and_the_gpu_alone_or_the_zone_alone_is_no_event(run):
    assert run["start"]["events"] == []
    for change in CHANGES:
        _settled(run, change)
        types = [e["type"] for e in run[change]["events"]]
        assert types == ["languagechange"], "after %s the listeners of window heard %r (a retail Firefox: one languagechange for a new list, nothing else)" % (change, types)


def test_nothing_of_ours_is_named_in_the_page_its_errors_its_stacks_or_the_getter_of_the_languages(run):
    assert not OURS.search(run["stack_at_load"]), "a stack or an error of the page at its load names our code: %s" % run["stack_at_load"]
    for change in CHANGES:
        _settled(run, change)
    for phase in ("start",) + CHANGES:
        read = run[phase]
        found = {where: [n for n in names if OURS.search(n) and n not in STOCK_NAMES_THE_PATTERN_TAKES] for where, names in read["names"].items()}
        assert not any(found.values()), "at %s the page has names of ours: %r" % (phase, found)
        assert "[native code]" in read["getter"] and not OURS.search(read["getter"]), "at %s the getter of navigator.languages is %r" % (phase, read["getter"])
        for event in read["events"]:
            assert not OURS.search(event["stack"]), "the stack of the %s event heard at %s names our code: %s" % (event["type"], phase, event["stack"])
