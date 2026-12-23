"""E2E: a change of the exit and a change of the persona file in one session, in both orders, leave every surface of a page with one value per field.

The rule is decision wrapper-18: the zone and the position follow the exit until the person writes them in the persona file of the profile (``persona.json``), the languages follow the file and never the exit, and a zone or a
position the person wrote is theirs until the next start (``location: null`` gives the position back to the exit). The server holds the values (``LiveState``) and carries each change to the contexts that follow them: the exit
by ``setSessionGeo`` (the zone and the position of the new exit, no language), the file by the watcher (one look a second). This is the proof from a page that the two kinds of change do not fight over a field.

What a site can read, and where: the surfaces and the readings of ``tests/test_the_zone_follows_the_exit_against_retail_e2e.py``, imported and not copied. Per surface: ``Intl.DateTimeFormat().resolvedOptions().timeZone``,
``getTimezoneOffset`` of a January and of a July instant and ``Date.prototype.toString`` of a fixed instant, ``navigator.language`` and ``navigator.languages``, in the document of the top page, a dedicated worker the page made, the
document of a frame of ANOTHER site (another content process), the worker that frame made, a service worker the page registered and that is held alive across every step (its identity is read: a restarted worker is born with what
the session declares now and proves nothing), and the ``about:blank`` of a popup opened now and read by its opener; and the position, ``navigator.geolocation.getCurrentPosition``, with the permission granted by the client. After every
step a page of the same context and a new context, both opened after the step, are read too.

The double is the one of the zone test: a SOCKS5 gateway of ``_socks_servers`` (``coherent``) whose exit is ``EXIT`` (192.0.2.7, America/New_York in the geoip of the lab); a change of exit is ``declare_exit(gateway.server, SECOND_EXIT)``
(192.0.2.8, Europe/London) with the check of the exit made due (``make_the_check_due``: the 120 s between two checks are the cost limit of the product, proven where the product is tested alone) and a new page, which starts it. The
file is rewritten as an editor saves it (``_persona_live.edit``: the whole file to a neighbour, then renamed over it), from what the file says at that moment. A person edits the file they see, so before an edit that follows a change of
the exit the test waits until the file says what the exit wrote there (the product writes it after the contexts have been told).

The two orders (one launch each, read by the tests below). Both start in New York with the languages the launch wrote in the file.

* A, the exit first. (a1) the exit moves to London: zone and position are London's on every surface, the languages stay. (a2) the person writes ONLY a new list of languages: the new list on every surface, ONE ``languagechange`` in the
  page and ONE in the dedicated worker, and the zone and the position stay London's (the file holds the zone the exit wrote, which is not a change). (a3) the person writes the zone Asia/Tokyo: Tokyo on every surface, the position stays
  London's and the languages stay.
* B, the file first. (b1) the person writes the zone Asia/Tokyo and a new list of languages together: both on every surface, the position stays New York's. (b2) the exit moves to London: the zone STAYS Asia/Tokyo on every surface (it
  is the person's until the next start), the position is London's, the languages stay and no ``languagechange`` comes for the exit. (b3) the person writes a position of their own (Paris): Paris on every surface, the zone and the
  languages stay; then ``location: null``: the position is the exit's own again (London), the zone and the languages stay.

In every step, once the waits have ended, each surface says the same value for each field: one for the zone (the name, the two offsets and ``toString``), one for the languages, one for the position, on the page that was open, on a popup
opened now, on the service worker that was alive, on a page of the same context and on a new context opened after the step.

The declared difference from retail is the one of decisions wrapper-08 and wrapper-18: retail has no exit and no persona file, so its zone, its position and its languages do not move while a session is open, and ours moves exactly the
fields named above. That difference is measured against retail Firefox 159 behind the same gateway by
stock-test: tests/test_the_zone_follows_the_exit_against_retail_e2e.py::test_the_zone_of_ours_follows_the_exit_and_the_one_of_retail_does_not
This file adds no retail reference: it proves, on ours, that the two sources of change leave no field with two values.

A wait that reaches its guard is not an outcome. Every wait (a surface that has not answered, a surface that does not say what the step promises, a file that does not say what the exit wrote) records a block when ``DEADLINE_S``
expires, with the surface, the step, what it waited for, the limit and what it read at each look; each test looks at the blocks of the steps it reads BEFORE it compares anything, and a block is the red ``BLOCKED, no finding about
the product``. Every wait is a condition on the reading the change moves; none is a time.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs of the zone test).
"""
from __future__ import annotations

import contextlib
import dataclasses
import glob
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import pytest

from _fission_frames import Sites, launch, wait_frame
from _persona_live import edit, launched_values
from _socks_servers import EXIT, SECOND_EXIT, coherent, declare_exit
from _udp_line import measure_servers
from _waits import wait_until
from invisible_core.juggler._profile import PROFILE_PREFIX
from test_the_zone_follows_the_exit_against_retail_e2e import (
    ANSWER, CONDITION, DEADLINE_S, LONDON, LONDON_POINT, NEW_YORK, NEW_YORK_POINT, PAGE, READ_JS, SERVICE_WORKER_JS, SURFACES, TOKYO, Arm, blocked_in, distance_m,
    fail_if_blocked, make_the_check_due, problems_of_position, problems_of_zone, values_of)

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: The lists of languages the person writes: another list in each order, none of them the one the launch wrote (en-US).
LANGUAGES_A = ("it-IT", "it", "en-US", "en")
LANGUAGES_B = ("fr-FR", "fr", "en-US", "en")
#: The position the person writes (Paris), with the accuracy a page is told.
PARIS = (48.8566, 2.3522)
PARIS_ACCURACY = 4000.0
#: What a page of a context or a window opened after a step reads.
FRESH = ("top window", "top worker")

#: The dedicated worker of this test: the one of the zone test, and the ``languagechange`` events it heard (``changes``).
WORKER_JS = ("const read = %s; const id = Math.random().toString(36).slice(2); let changes = 0; self.addEventListener('languagechange', () => { changes += 1; }); "
             "onmessage = (e) => postMessage({tag: e.data, id: id, read: read(self), changes: changes});" % READ_JS)
#: The page of the zone test with a counter of the ``languagechange`` events its window hears.
COUNTED_PAGE = PAGE.replace("window.__answers = {};", "window.__answers = {};\nwindow.__languagechanges = 0;\nwindow.addEventListener('languagechange', () => { window.__languagechanges += 1; });")
assert COUNTED_PAGE != PAGE


@dataclasses.dataclass(frozen=True)
class Want:
    """What every surface must say at a step: the zone (one of NEW_YORK, LONDON, TOKYO), the list of languages and the point the position must be a fix of."""
    zone: Dict[str, Any]
    languages: Tuple[str, ...]
    point: Tuple[float, float]

    def expected(self) -> Dict[str, Any]:
        return dict(self.zone, languages=self.languages)


def serve(sites: Sites) -> None:
    """The pages of the zone test (``/`` with a frame of the other site, ``/plain``, ``/frame``, ``/sw.js``), with the counter of events in the window and in the dedicated worker."""
    page = COUNTED_PAGE.replace("@READ@", READ_JS).replace("@WORKER@", json.dumps(WORKER_JS))
    sites.route("A", "/", page.replace("@FRAME@", "<iframe id=other src=\"%s\" width=300 height=100></iframe>" % sites.url("C", "/frame")))
    sites.route("A", "/plain", page.replace("@FRAME@", ""))
    sites.route("C", "/frame", page.replace("@FRAME@", ""))
    sites.route("A", "/sw.js", SERVICE_WORKER_JS, ctype="text/javascript")


class Surfaces(Arm):
    """The arm of the zone test whose waits also say the languages: a surface is settled when it reads the zone AND the list of ``expected`` (``expected["languages"]``); the position is read as before."""

    languages: Optional[Tuple[str, ...]] = None

    def read(self, tag: str, expected: Optional[Dict[str, Any]] = None, point=None, popup: bool = True, service_worker: bool = True, position: bool = True) -> Dict[str, Any]:
        self.languages = None if expected is None else expected.get("languages")
        return super().read(tag, expected, point, popup=popup, service_worker=service_worker, position=position)

    def settle(self, name: str, attempt, good, waiting_for: str = "") -> Any:
        languages = self.languages
        if good is None or languages is None or name == "position":
            return super().settle(name, attempt, good, waiting_for)
        joined = "|".join(languages)
        looks: List[str] = []

        def attempt_and_note() -> Any:
            reading = attempt()
            value = values_of({name: reading})[name]
            look = value.get("languages", "absent") if isinstance(value, dict) else repr(value)
            if not looks or looks[-1] != look:
                looks.append(look)
            return reading

        def says_the_languages_too(reading: Any) -> bool:
            value = values_of({name: reading})[name]
            return bool(good(reading)) and isinstance(value, dict) and value.get("languages") == joined

        blocked = len(self.blocked)
        reading = super().settle(name, attempt_and_note, says_the_languages_too, "%s and the languages %s" % (waiting_for, joined))
        for entry in self.blocked[blocked:]:
            entry["waiting_for"] += " (the languages it read at each look: %r)" % (looks,)
        return reading


def profile_dirs() -> Set[str]:
    """The profile folders this process's server has made (``<prefix><pid>_<random>`` in the temporary folder, ``SessionFiles``)."""
    return set(glob.glob(os.path.join(tempfile.gettempdir(), "%s%d_*" % (PROFILE_PREFIX, os.getpid()))))


class Run:
    """One launch, read step by step: the readings of the surfaces (``observe``), the exit that moves (``move_the_exit``) and the file that is saved (``save``)."""

    def __init__(self, browser: Any, sites: Sites, gateway: Any, session: Any, declared: Any, profile: Path) -> None:
        self.browser, self.sites, self.gateway, self.session, self.declared, self.profile = browser, sites, gateway, session, declared, profile
        self.context = browser.new_context()
        self.context.grant_permissions(["geolocation"])
        self.page = self.context.new_page()
        self.page.goto(sites.url("A", "/"), wait_until="load")
        frame = wait_frame(self.page, sites.url("C"), "/frame")
        def pump() -> None:
            self.page.wait_for_timeout(50)

        self.arm = Surfaces(self.page.evaluate, frame.evaluate, pump, lambda: self.page.click("#open"))
        self.arm.tabs = lambda: [p.url for p in self.context.pages]
        self.arm.ready(self.page.evaluate, "the top site")
        self.arm.ready(frame.evaluate, "the other site")
        self.steps: Dict[str, Dict[str, Any]] = {}
        self.asked: Dict[str, int] = {}
        self.fresh_blocked: List[Dict[str, Any]] = []
        self.fresh_trail: Dict[str, List[Any]] = {}
        self.record: Dict[str, Any] = {}
        self.page.evaluate("window.__sw_register()")
        self.arm.when = "registration"
        self.record["registered"] = self.arm.answer(self.page.evaluate, "(window.__sw.ready || window.__sw.error) || null", "the registration of the service worker", "service worker registration")
        # The service worker is held alive by an event that waits for ``release``: the instance read in every step is the one read here.
        self.record["held"] = self.arm.service_worker("hold")

    # -- what a page reads
    def read_in_a_page(self, tag: str, want: Want, page: Any) -> Dict[str, Any]:
        """A page opened after the step (of the same context or of a new one): the document and its dedicated worker, and the position, each read until it says what the step promises."""
        page.goto(self.sites.url("A", "/plain"), wait_until="load")
        def pump() -> None:
            page.wait_for_timeout(50)

        fresh = Surfaces(page.evaluate, None, pump)
        fresh.ready(page.evaluate, "the page %s" % tag)
        readings = fresh.read(tag, want.expected(), want.point, popup=False, service_worker=False)
        self.fresh_blocked += fresh.blocked
        self.fresh_trail.update({"%s %s" % (tag, name): seen for name, seen in fresh.trail.items()})
        page.close()
        return readings

    def observe(self, tag: str, want: Want, trigger: Any = None) -> None:
        """Every surface of the page that is open, a page of the same context (``trigger``, the page that started the check of the exit, or a new one) and a new context, read after the step."""
        readings = self.arm.read(tag, want.expected(), want.point)
        counts = {"window": self.arm.answer(self.page.evaluate, "window.__languagechanges", "the count of languagechange of the window", "top window"), "worker": readings["top worker"].get("changes")}
        same_context = self.read_in_a_page(tag + " page", want, trigger if trigger is not None else self.context.new_page())
        context = self.browser.new_context()
        context.grant_permissions(["geolocation"])
        try:
            new_context = self.read_in_a_page(tag + " context", want, context.new_page())
        finally:
            context.close()
        self.steps[tag] = {"want": want, "readings": readings, "page": same_context, "context": new_context, "counts": counts}

    # -- the two sources of change
    def move_the_exit(self, tag: str) -> Any:
        """The gateway declares the second exit, the check is made due and a new page of the context starts it; returns that page (read after the step)."""
        asked = len(self.declared.proxied_questions)
        declare_exit(self.gateway.server, SECOND_EXIT)
        make_the_check_due(self.session)
        trigger = self.context.new_page()
        self.asked[tag] = len(self.declared.proxied_questions) - asked
        return trigger

    def wait_for_the_file(self, tag: str, waiting_for: str, says) -> None:
        """Until the file of the profile says what the exit wrote there (the zone and the position of the new exit); a wait that expires is a block, and the edit goes on from what the file says."""
        self.arm.when = tag
        looks: List[Any] = []

        def done() -> bool:
            try:
                values = launched_values(self.profile)
            except Exception as error:  # noqa: BLE001 - the file is being replaced (Windows refuses the read for an instant) or half-read: the next look
                looks.append(repr(error))
                return False
            look = (values.timezone, values.location)
            if not looks or looks[-1] != look:
                looks.append(look)
            return bool(says(values))

        if not wait_until(done, DEADLINE_S, self.arm.pump):
            self.arm.block("persona file", CONDITION, waiting_for, looks)

    def save(self, tag: str, **changes: Any) -> None:
        """The person saves the file with these values changed, as an editor does."""
        self.arm.when = tag
        edit(self.profile, **changes)

    def finish(self) -> Dict[str, Any]:
        self.page.evaluate("window.__sw.reg.active.postMessage('release')")
        trail = dict(self.arm.trail, **self.fresh_trail)
        return dict(self.record, steps=self.steps, asked=self.asked, trail=trail, blocked=self.arm.blocked + self.fresh_blocked)


@contextlib.contextmanager
def running(firefox_binary: str, declared: Any):
    """Ours behind the gateway, launched with a persona file in its profile; the profile folder is the one the launch made."""
    before = profile_dirs()
    with Sites() as sites, coherent(exit_ip=EXIT) as gateway:
        serve(sites)
        session = launch(firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway), timezone="auto")
        with session as browser:
            made = profile_dirs() - before
            assert len(made) == 1, "the launch made %d profile folders (%r), expected one" % (len(made), sorted(made))
            profile = Path(next(iter(made)))
            assert (profile / "persona.json").is_file(), "the profile %s of the launch holds no persona.json" % profile
            yield Run(browser, sites, gateway, session, declared, profile)


# ------------------------------------------------------------------------------------------------------------ the two orders
@pytest.fixture(scope="module")
def order_a(firefox_binary, _the_lab_declares_the_exit):
    """The exit first, then the file: the languages alone, then the zone. The record is returned after the browser, the gateway and the sites are closed."""
    with running(firefox_binary, _the_lab_declares_the_exit) as run:
        launched = launched_values(run.profile)
        run.observe("start", Want(NEW_YORK, launched.languages, NEW_YORK_POINT))
        trigger = run.move_the_exit("a1")
        run.observe("a1", Want(LONDON, launched.languages, LONDON_POINT), trigger)
        run.wait_for_the_file("a1", "the zone %s and a position within its accuracy of %s in the file, as the exit wrote them" % (LONDON["zone"], LONDON_POINT),
                              lambda values: values.timezone == LONDON["zone"] and at(values.location, LONDON_POINT))
        run.save("a2", languages=LANGUAGES_A)
        run.observe("a2", Want(LONDON, LANGUAGES_A, LONDON_POINT))
        run.save("a3", timezone=TOKYO["zone"])
        run.observe("a3", Want(TOKYO, LANGUAGES_A, LONDON_POINT))
        record = run.finish()
        record["launched"] = launched.languages
        return record


@pytest.fixture(scope="module")
def order_b(firefox_binary, _the_lab_declares_the_exit):
    """The file first, then the exit: the zone and the languages together, then the exit, then a position of the person and ``location: null``."""
    from invisible_core.persona_file import Location
    with running(firefox_binary, _the_lab_declares_the_exit) as run:
        launched = launched_values(run.profile)
        run.observe("start", Want(NEW_YORK, launched.languages, NEW_YORK_POINT))
        run.save("b1", timezone=TOKYO["zone"], languages=LANGUAGES_B)
        run.observe("b1", Want(TOKYO, LANGUAGES_B, NEW_YORK_POINT))
        trigger = run.move_the_exit("b2")
        run.observe("b2", Want(TOKYO, LANGUAGES_B, LONDON_POINT), trigger)
        run.wait_for_the_file("b2", "the zone %s and a position within its accuracy of %s in the file, as the exit wrote them" % (TOKYO["zone"], LONDON_POINT),
                              lambda values: values.timezone == TOKYO["zone"] and at(values.location, LONDON_POINT))
        run.save("b3a", location=Location(PARIS[0], PARIS[1], PARIS_ACCURACY))
        run.observe("b3a", Want(TOKYO, LANGUAGES_B, PARIS))
        run.save("b3b", location=None)
        run.observe("b3b", Want(TOKYO, LANGUAGES_B, LONDON_POINT))
        record = run.finish()
        record["launched"] = launched.languages
        return record


def at(location: Any, point: Tuple[float, float]) -> bool:
    """Whether a position of the file is a fix of ``point`` within the accuracy it declares."""
    return location is not None and distance_m((location.latitude, location.longitude), point) <= location.accuracy


# ------------------------------------------------------------------------------------------------------------ what the tests read
def whens(*tags: str) -> List[str]:
    """The phases of the record that a step reads: the page that was open, the page of the same context and the new context."""
    return [when for tag in tags for when in (tag, tag + " page", tag + " context")]


def blocks_of(record: Dict[str, Any], *tags: str, extra: Iterable[str] = ()) -> List[Dict[str, Any]]:
    return [b for when in list(extra) + whens(*tags) for b in blocked_in(record["blocked"], when)]


def problems_of_languages(readings: Dict[str, Any], languages: Tuple[str, ...], surfaces: Iterable[str]) -> List[str]:
    """Every surface that does not read ``languages`` as ``navigator.languages`` and its first tag as ``navigator.language``."""
    values = values_of(readings)
    problems = []
    for name in surfaces:
        value = values.get(name)
        if not isinstance(value, dict) or "languages" not in value:
            problems.append("%s: no reading of the languages (%r)" % (name, value))
            continue
        if value["languages"] != "|".join(languages):
            problems.append("%s reads languages %r, expected %r" % (name, value["languages"], "|".join(languages)))
        if value["language"] != languages[0]:
            problems.append("%s reads language %r, expected %r" % (name, value["language"], languages[0]))
    return problems


def problems_of_step(step: Dict[str, Any]) -> List[str]:
    """Every field of every surface of a step that does not say what the step promises: the surfaces of the page that was open, the page of the same context and the new context."""
    want: Want = step["want"]
    problems: List[str] = []
    for label, readings, surfaces in (("the page that was open", step["readings"], SURFACES), ("a page of the same context opened after", step["page"], FRESH), ("a new context opened after", step["context"], FRESH)):
        found = problems_of_zone(readings, want.zone, surfaces=surfaces) + problems_of_languages(readings, want.languages, surfaces) + problems_of_position(readings.get("position"), want.point)
        problems += ["%s: %s" % (label, found_one) for found_one in found]
    return problems


def judge(record: Dict[str, Any], tag: str, what: str) -> None:
    """The blocks first, then every field of every surface of the step."""
    fail_if_blocked(blocks_of(record, tag))
    step = record["steps"][tag]
    problems = problems_of_step(step)
    assert not problems, "%s:\n  %s\nreadings: %r\nthe page opened after: %r\nthe new context: %r\nwhat each surface read at each look: %r" % (
        what, "\n  ".join(problems), step["readings"], step["page"], step["context"], record["trail"])


def the_instances_stay(record: Dict[str, Any], tags: Iterable[str]) -> None:
    """The control of the reads: the dedicated workers and the service worker that answer in every step are the instances that answered at the start (the identity they draw at their birth is the same)."""
    workers = ("top worker", "frame worker", "service worker")
    fail_if_blocked(*[blocked_in(record["blocked"], when, workers, (ANSWER,)) for when in ["hold", "start"] + whens(*tags)])
    problems = []
    first = record["steps"]["start"]["readings"]
    for tag in tags:
        for name in workers:
            before, after = first.get(name, {}), record["steps"][tag]["readings"].get(name, {})
            if "id" not in before or "id" not in after:
                problems.append("%s at %s: no answer (start %r, then %r)" % (name, tag, before, after))
            elif before["id"] != after["id"]:
                problems.append("%s was another instance at %s (%s, then %s): it was restarted, and a new instance is born with what the session declares now" % (name, tag, before["id"], after["id"]))
    held = record["held"].get("service worker", {})
    if "id" in held and "id" in first.get("service worker", {}) and held["id"] != first["service worker"]["id"]:
        problems.append("the service worker read at the start is not the one that was held (%s, then %s)" % (held["id"], first["service worker"]["id"]))
    assert not problems, "BROKEN CONTROL, no finding about the fields:\n  " + "\n  ".join(problems)


def counts_of(record: Dict[str, Any], tag: str) -> Tuple[Any, Any]:
    counts = record["steps"][tag]["counts"]
    return counts["window"], counts["worker"]


# ------------------------------------------------------------------------------------------------------------ A: the exit first
def test_a_the_launch_says_new_york_and_the_languages_of_its_file_on_every_surface(order_a):
    """The control of order A: before anything changes, every surface says New York, the languages the launch wrote in the file, and a fix of New York."""
    fail_if_blocked(blocked_in(order_a["blocked"], "registration"), blocked_in(order_a["blocked"], "hold"))
    assert order_a["registered"] is True, "the service worker was not registered: %r" % (order_a["registered"],)
    judge(order_a, "start", "at the start the surfaces do not read New York and the languages of the file as one")


def test_a_the_exit_moves_first_and_zone_and_position_follow_it_on_every_surface_while_the_languages_stay(order_a):
    """(a1) The exit moves to London: the zone is London's and the position a fix of London on every surface, and the languages are the ones of the start."""
    assert order_a["asked"]["a1"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new page did not start it)"
    judge(order_a, "a1", "after the exit moved to London the surfaces do not read London, the languages of the start and a fix of London as one")


def test_a_then_the_person_writes_a_list_of_languages_and_every_surface_reads_it_with_the_zone_and_the_position_of_the_exit(order_a):
    """(a2) The file is saved with ONLY a new list of languages: the list is the new one on every surface, and the zone and the position stay those of the exit, London's (the file holds the zone the exit wrote, and that is no change)."""
    judge(order_a, "a2", "after the person wrote a list of languages the surfaces do not read the new list with the zone and the position of the exit as one")


def test_a_then_the_person_writes_a_zone_and_every_surface_reads_it_with_the_position_of_the_exit_and_the_new_languages(order_a):
    """(a3) The file is saved with the zone Asia/Tokyo: Tokyo on every surface, with the position of the exit (London) and the list the person wrote."""
    judge(order_a, "a3", "after the person wrote a zone the surfaces do not read Asia/Tokyo with the position of the exit and the list of languages as one")


def test_a_one_languagechange_comes_for_the_list_in_the_window_and_in_the_dedicated_worker_and_none_for_the_exit_or_the_zone(order_a):
    """The page and its dedicated worker hear no ``languagechange`` when the exit moves, and ONE in all once the list and the zone have been written (the count read at the end is after the zone, which is a change that moves no language)."""
    fail_if_blocked(blocks_of(order_a, "a1", "a3", extra=("start",)))
    assert counts_of(order_a, "a1") == (0, 0), "a languagechange came (window, worker: %r) when the exit moved and no language did" % (counts_of(order_a, "a1"),)
    assert counts_of(order_a, "a3") == (1, 1), "after one list and one zone written in the file the window and the dedicated worker heard (window, worker) %r languagechange, expected one each" % (counts_of(order_a, "a3"),)


def test_a_the_instances_that_were_alive_answer_in_every_step(order_a):
    the_instances_stay(order_a, ("a1", "a2", "a3"))


# ------------------------------------------------------------------------------------------------------------ B: the file first
def test_b_the_launch_says_new_york_and_the_languages_of_its_file_on_every_surface(order_b):
    """The control of order B: the same start as A, in its own launch."""
    fail_if_blocked(blocked_in(order_b["blocked"], "registration"), blocked_in(order_b["blocked"], "hold"))
    assert order_b["registered"] is True, "the service worker was not registered: %r" % (order_b["registered"],)
    judge(order_b, "start", "at the start the surfaces do not read New York and the languages of the file as one")


def test_b_the_person_writes_a_zone_and_a_list_of_languages_first_and_every_surface_reads_both_with_the_position_of_new_york(order_b):
    """(b1) The file is saved with the zone Asia/Tokyo and a new list of languages: both on every surface, and the position stays the one of New York (the exit has not moved)."""
    judge(order_b, "b1", "after the person wrote a zone and a list of languages the surfaces do not read both with the position of New York as one")


def test_b_then_the_exit_moves_and_the_zone_the_person_wrote_stays_while_the_position_follows(order_b):
    """(b2) The exit moves to London: the zone stays Asia/Tokyo on every surface (it is the person's until the next start), the position is a fix of London, the languages are the ones of the file."""
    assert order_b["asked"]["b2"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new page did not start it)"
    judge(order_b, "b2", "after the exit moved to London the surfaces do not keep the zone the person wrote and the languages, with a fix of London, as one")


def test_b_then_the_person_writes_a_position_and_every_surface_reads_it_with_the_zone_and_the_languages_that_stay(order_b):
    """(b3, the position) The file is saved with a position of the person's (Paris): a fix of Paris on every surface, and the zone and the languages stay."""
    judge(order_b, "b3a", "after the person wrote a position the surfaces do not read a fix of Paris with the zone and the languages that stay as one")


def test_b_then_location_null_gives_the_position_back_to_the_exit_and_the_zone_and_the_languages_stay(order_b):
    """(b3, null) The file is saved with ``location: null``: the position is the exit's own again, a fix of London, on every surface; the zone the person wrote and the languages stay."""
    judge(order_b, "b3b", "after the person wrote location null the surfaces do not read a fix of London with the zone and the languages that stay as one")


def test_b_one_languagechange_comes_for_the_list_and_none_for_the_exit_the_position_or_null(order_b):
    """The window and its dedicated worker hear ONE ``languagechange``, for the list written with the zone, and the exit, the position and ``location: null`` that follow add none (each count is read after its step; the later steps are far past the event of the list)."""
    fail_if_blocked(blocks_of(order_b, "b2", "b3a", "b3b"))
    seen = {tag: counts_of(order_b, tag) for tag in ("b2", "b3a", "b3b")}
    assert all(count == (1, 1) for count in seen.values()), "the window and the dedicated worker heard (window, worker) %r languagechange after the exit moved, after a position and after location null, expected one each for the list alone" % (seen,)


def test_b_the_instances_that_were_alive_answer_in_every_step(order_b):
    the_instances_stay(order_b, ("b1", "b2", "b3a", "b3b"))
