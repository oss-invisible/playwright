#!/usr/bin/env python3
"""The machine of the A/B oracle: the published set reads the same declared machine as the candidate, for the same seed.

The oracle's two sides are two releases of the core. The same seed draws a different machine in each (the 76 draws the device and the seed of the render noise that the 74 does
not pin, and the 74 draws the audio chain, the codecs and the colour scheme that the 76 holds as constants), so "same seed, same bytes" compared two machines and 28.755
leaves differed (run 50614924327). This gives the published side the candidate's machine by what a user of the published set has: `pin` and `extra_prefs` of
InvisiblePlaywright. The published core and wrapper are not touched, and neither is the candidate.

  common  (the published set's python)   the pins both sides are launched with (FROM_PUBLISHED): the published core's own value, which the
                                     candidate accepts and the published core would refuse the other way round. machine-common.json is a machine file: the candidate's dump takes it.
  export  (the candidate's python)   for each seed, on a profile with the common pins: the pin keys and their values, the prefs of the machine, with the language and the zone of scripts/persona_cover.py, and the
                                     keys the seed decides over VARIES_SEEDS seeds. With --for-engine (the published engine's binary) also `said_to_published`: the prefs the candidate's core says
                                     to that engine in other words. An engine refuses the launch on a graphics feature it does not have, and the candidate's core leaves such a row out for an older
                                     engine when it writes user.js (say_the_features_as_the_engine_reads_them); the published side does not go through that writer.
  bridge  (the published set's python)   fixes to the candidate's value every key that the seed decides in ONE of the two cores and that the published core can pin
                                     (`pin_keys()` when it has it, else `_PIN_GROUPS` and `_PIN_TOP`). A key that is a constant in both cores is not fixed: a release that changes a
                                     constant stays visible. A key the seed decides and the published core cannot pin goes by OVERLAY, a pref of extra_prefs: no row today.
                                     The GPU the candidate says in ONE pref (webgl.persona) is compared as the three prefs the published cores say it in (webgl.renderer, webgl.vendor, webgl.int_params: `split_persona`).
                                     A pref that the candidate's core emits and the published core emits for no seed cannot be given to it (the published engine does not read it): it is
                                     written under `derived`, with published "<absent>", the candidate's value and the reason (NEW_IN_CANDIDATE). No list of them is written by hand.
                                     Before any browser it launches nothing, but it checks: every pref of the machine (persona_cover's DIMENSIONS, the webgl.* prefs, EXCLUDED and DERIVED) must
                                     be equal on both sides, or it exits 2, "non è la stessa macchina", with the prefs and the values. It writes machine.json.

    python ci_ab_machine.py common --out DIR --seed N [--seed N ...]                              (DIR/machine-common.json)
    python ci_ab_machine.py export --out DIR --seed N [--seed N ...] [--common FILE] [--varies-seeds 2000] [--for-engine BINARY]   (DIR/machine-export.json)
    python ci_ab_machine.py bridge --export FILE --out DIR [--varies-seeds 2000]                  (DIR/machine.json)

`scripts/ci_host_gate.py dump --machine DIR/machine.json` launches each seed with the `pin` and the `extra_prefs` of its entry. Exit codes: 0 done, 1 an OVERLAY row that is stale (the published
core can pin its key: remove the row), 2 not the same machine, or a core that refuses a pin.

STALE OVERLAY. Once the published core can pin the key of an OVERLAY row the row is red: "togli la voce di OVERLAY". The two rows of the 74 (`gpu.device`, `webgl.render_noise_seed`) went when the
published core became the 77, whose `pin_keys()` has both; tests/test_ab_oracle.py is red on a stale row in the pull request that moves the published set, before the gate of a candidate.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import persona_cover as personas  # noqa: E402  (stdlib only until a function asks for the core)

EXPORT_FORMAT = "ab-machine-export/1"
FORMAT = "ab-machine/1"
EXPORT_FILE = "machine-export.json"
MACHINE_FILE = "machine.json"
COMMON_FILE = "machine-common.json"
#: The keys whose value for both sides is the published core's, with the reason: the candidate takes any value the published core draws, the published core only its own.
FROM_PUBLISHED = {"webgl.render_noise_seed": "the published core draws it from a table of its own and refuses every other value; the candidate takes any positive int32"}
#: How many seeds say which keys a seed decides.
VARIES_SEEDS = 2000
#: The keys a seed decides in the candidate and that the published core cannot pin, with the pref that carries each. A row lives only while the published core cannot pin its key: the
#: published core is the 79 (ci/py-lock/published.txt), which pins every key a seed decides, so there is none.
OVERLAY: dict = {}
#: The prefs that the candidate's core names otherwise than the published one, for the same value: {name of the candidate: name of the published core}. Both sides are written with the
#: candidate's name. A row whose new name the published core emits is stale: the published 79 names every pref as the candidate does, so there is none.
RENAMED: dict = {}
#: The prefs that both cores emit and compute with another formula: the candidate's value of the seed is given to the published side as an extra pref, so its engine reads the same
#: declared machine. Each row is {pref: "<release that changed the formula>: <the change>"} and goes when the published core is that release: the published 79 computes every
#: formula as the candidate does. The rows are of the release of the engine 80, which is another Firefox.
REFORMULATED: dict = {"zoom.stealth.gfx.feature_status": "80: Firefox 162 has the feature WEBRENDER_ANGLE_GL, and the core declares its status with the others",
                      "zoom.stealth.media.decode_support": "80: the core declares a machine with no HEVC decoder for every seed",
                      "zoom.stealth.media.decoding_info": "80: the same machine with no HEVC decoder, as MediaCapabilities answers for it"}
#: What a pref reads as on a side that does not emit it.
ABSENT = "<absent>"
#: Why a pref is written under `derived`. Which prefs are is not a list: they are the prefs of the machine that the candidate's core emits and the published core emits for no seed of the
#: export (a new pref of the candidate, which the published engine does not read). A pref that the published core emits for any seed is compared.
NEW_IN_CANDIDATE = "new in the candidate: the published core emits it for no seed, so its engine does not read it and it cannot be given to it"


def _fpforge():
    import invisible_core._fpforge as fp

    return fp


def _prefs_module():
    from invisible_core import prefs

    return prefs


def _plain(value):
    """`value` as JSON has it (a tuple is a list, a dataclass its fields): what a file keeps and what two cores are compared by."""
    import dataclasses

    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = dataclasses.asdict(value)
    return json.loads(json.dumps(value, sort_keys=True, default=_plain_default))


def _plain_default(value):
    import dataclasses

    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError("%r is not a value a pin carries" % (value,))


def pinnable(fp) -> tuple:
    """The keys a pin may name in this core: `pin_keys()` when it has it (the 76), else the groups and the top keys of its profile (the 74)."""
    if hasattr(fp, "pin_keys"):
        return tuple(sorted(fp.pin_keys()))
    from invisible_core._fpforge import profile as old

    return tuple(sorted({g + "." + f for g, fs in old._PIN_GROUPS.items() for f in fs} | set(old._PIN_TOP)))


_NO = object()


def read_key(profile, key: str):
    """The value of a pin key in a profile: the attribute chain of the key ("gpu.renderer", "dark_theme"); _NO when the profile has none."""
    value = profile
    for part in key.split("."):
        value = getattr(value, part, _NO)
        if value is _NO:
            return _NO
    return value


def varying_keys(fp, keys, seeds) -> list:
    """The keys among `keys` whose value is not the same for every seed of `seeds`: the ones the seed decides."""
    seen = {k: set() for k in keys}
    for seed in seeds:
        profile = fp.generate_profile(seed)
        for k in keys:
            value = read_key(profile, k)
            if value is not _NO:
                seen[k].add(json.dumps(_plain(value), sort_keys=True))
    return sorted(k for k, v in seen.items() if len(v) > 1)


def machine_pref_keys(prefs) -> set:
    """The prefs of `prefs` that say the machine: persona_cover's DIMENSIONS, EXCLUDED and DERIVED, and every webgl.* pref."""
    named = {k for keys in personas.DIMENSIONS.values() for k in keys} | set(personas.EXCLUDED) | set(personas.DERIVED)
    return {k for k in prefs if k in named or k.startswith(personas.WEBGL)}


#: The three prefs that the published cores emit for the GPU a page reads, in the order of the lines of the candidate's one pref (`zoom.stealth.webgl.persona`).
PERSONA_LINES = ("renderer", "vendor", "int_params")


def split_persona(emitted: dict) -> dict:
    """`emitted` as the published cores say the GPU: the candidate's one pref `zoom.stealth.webgl.persona` ("renderer=..\nvendor=..\nint_params=..") is the same three values the
    published cores emit as `webgl.renderer`, `webgl.vendor` and `webgl.int_params`, which is what their engine reads (it does not read the persona pref). The candidate's side is
    written as the published one reads it, so the two sides are compared by what each engine reads and a pref that only one core names is not a difference of the machine. A value
    that is not those three lines is left as it is: it differs, and the check says so."""
    out = dict(emitted)
    for new, old in RENAMED.items():
        if old in out:
            out[new] = out.pop(old)
    text = out.get(personas.WEBGL_PERSONA)
    lines = text.split("\n") if isinstance(text, str) else []
    if [line.partition("=")[0] for line in lines] != list(PERSONA_LINES) or not all(line.partition("=")[2] for line in lines):
        return out
    del out[personas.WEBGL_PERSONA]
    for key, line in zip(PERSONA_LINES, lines):
        out[personas.WEBGL + key] = line.partition("=")[2]
    return out


def machine_prefs(profile, extra_prefs=None, names: set | None = None) -> dict:
    """The prefs of the machine that the core emits for `profile` (with the language and the zone of persona_cover), the GPU as the published cores say it (`split_persona`); `names`, if given, gets the name of every pref emitted."""
    emitted = split_persona(_prefs_module().translate_profile_to_prefs(profile, locale=personas.LOCALE, timezone=personas.ZONE, extra_prefs=extra_prefs or None))
    if names is not None:
        names.update(emitted)
    return {k: _plain(emitted[k]) for k in sorted(machine_pref_keys(emitted))}


def core_version() -> str:
    try:
        from invisible_core import __version__

        return str(__version__)
    except Exception:  # noqa: BLE001 - a label of the file, not a decision
        return "unknown"


def common(seeds) -> dict:
    """The pins of FROM_PUBLISHED for each of `seeds`, read from this (the published) core's own machine of the seed."""
    fp = _fpforge()
    keys = [k for k in FROM_PUBLISHED if k in pinnable(fp)]
    doc = {"format": FORMAT, "core": core_version(), "seeds": {}}
    for seed in seeds:
        profile = fp.generate_profile(seed)
        doc["seeds"][str(seed)] = {"pin": {k: _plain(read_key(profile, k)) for k in keys}, "extra_prefs": {}}
    return doc


def refused_keys(fp, seed: int, pin: dict) -> list:
    """The keys of `pin` that this core refuses alone: what a refusal of the whole pin is named by."""
    bad = []
    for key in sorted(pin):
        try:
            fp.generate_profile(seed, pin={key: pin[key]})
        except Exception:  # noqa: BLE001 - the refusal is what is asked
            bad.append(key)
    return bad


def _refusal(fp, seed: int, pin: dict, error: Exception) -> str:
    return "seed %d: the core refuses the pin %s (refused: %s): %s" % (seed, json.dumps(pin, sort_keys=True), ", ".join(refused_keys(fp, seed, pin)) or "none alone", str(error)[:300])


def said_to_engine(prefs: dict, engine) -> dict:
    """The prefs that the candidate's core says to the engine at `engine` in other words than `prefs`, with those words: its filter of the graphics features, which it
    applies when it writes user.js, applied here to a copy, for the side that does not go through that writer. Nothing for an engine that reads them all."""
    from invisible_core._webgl_personas import say_the_features_as_the_engine_reads_them

    said = dict(prefs)
    say_the_features_as_the_engine_reads_them(said, engine)
    return {k: v for k, v in said.items() if prefs[k] != v}


def export(seeds, varies_seeds: int = VARIES_SEEDS, shared: dict | None = None, for_engine=None) -> dict:
    """The candidate's machine for each of `seeds`, with the pins of `shared` (the file of `common`) for its seed; `for_engine` is the published engine's binary (`said_to_engine`)."""
    fp = _fpforge()
    keys = pinnable(fp)
    doc = {"format": EXPORT_FORMAT, "core": core_version(), "locale": personas.LOCALE, "zone": personas.ZONE, "keys": list(keys),
           "varies": varying_keys(fp, keys, range(varies_seeds)), "varies_seeds": varies_seeds, "seeds": {}}
    names = set()
    for seed in seeds:
        given = {} if shared is None else shared["seeds"][str(seed)]["pin"]
        try:
            profile = fp.generate_profile(seed, pin=given) if given else fp.generate_profile(seed)
        except Exception as e:  # noqa: BLE001 - said with the seed, the keys and the core's own words
            raise NotTheSameMachine(_refusal(fp, seed, given, e)) from e
        pin = {}
        for k in keys:
            value = read_key(profile, k)
            if value is not _NO:
                pin[k] = _plain(value)
        prefs = machine_prefs(profile, names=names)
        doc["seeds"][str(seed)] = {"pin": pin, "prefs": prefs, "said_to_published": said_to_engine(prefs, for_engine) if for_engine else {}}
    doc["names"] = sorted(names)
    return doc


class NotTheSameMachine(Exception):
    """The published core, given the candidate's pins, still emits another pref of the machine (or refuses a pin)."""


class StaleOverlay(Exception):
    """The published core can pin the key of an OVERLAY row: the row has to go."""


def bridge(exported: dict, varies_seeds: int | None = None, overlay: dict | None = None) -> dict:
    """The `pin` and the `extra_prefs` that give this core the machine of `exported`, for each seed of it; raises NotTheSameMachine when they do not."""
    overlay = OVERLAY if overlay is None else overlay
    # A core bridged to its own export is not a published side: it emits what the candidate emits, so no pref is new to it.
    other_core = exported.get("core") != core_version()
    compared, emitted_here, names_here = [], set(), set()
    if exported.get("format") != EXPORT_FORMAT:
        raise SystemExit("the export is format %r, not %r" % (exported.get("format"), EXPORT_FORMAT))
    fp = _fpforge()
    mine = pinnable(fp)
    stale = sorted(k for k in overlay if k in mine)
    if stale:
        raise StaleOverlay("togli la voce di OVERLAY: %s (the core of this side can pin %s: scripts/ci_ab_machine.py OVERLAY names a pref for a key a pin now reaches)"
                           % (", ".join(stale), ", ".join(stale)))
    count = exported.get("varies_seeds", VARIES_SEEDS) if varies_seeds is None else varies_seeds
    decided = set(exported["varies"]) | set(varying_keys(fp, mine, range(count)))
    pinned = sorted(k for k in decided if k in mine and k in exported["keys"])
    carried = {k: pref for k, pref in overlay.items() if k in exported["varies"]}
    doc = {"format": FORMAT, "export_core": exported.get("core"), "core": core_version(), "locale": exported.get("locale"), "zone": exported.get("zone"),
           "pinned": pinned, "overlay": dict(sorted(carried.items())), "left_to_the_core": sorted(k for k in decided if k not in pinned and k not in carried), "seeds": {}}
    problems = []
    for seed_text, body in exported["seeds"].items():
        seed = int(seed_text)
        pin = {k: body["pin"][k] for k in pinned if k in body["pin"]}
        said = body.get("said_to_published", {}) if other_core else {}
        want = {**body["prefs"], **said}  # what the published side is to read: the candidate's prefs, in the words its core says them to the published engine
        given = list(carried.values()) + ([*REFORMULATED, *said] if other_core else [])
        extra = {pref: want[pref] for pref in given if pref in want}
        own = fp.generate_profile(seed)
        try:
            own_prefs = machine_prefs(own)
        except Exception as e:  # noqa: BLE001 - the same: said with the seed
            problems.append(f"seed {seed}: the core refuses its own machine: {str(e)[:300]}")
            continue
        moved = [k for k in pin if _plain(read_key(own, k)) != pin[k]] + [k for k, pref in carried.items() if pref in extra and own_prefs.get(pref, ABSENT) != extra[pref]]
        try:
            profile = fp.generate_profile(seed, pin=pin)
        except Exception as e:  # noqa: BLE001 - said with the seed, the keys and the core's own words
            problems.append(_refusal(fp, seed, pin, e))
            continue
        try:
            got = machine_prefs(profile, extra, names_here)
        except Exception as e:  # noqa: BLE001 - a published core that refuses the machine is a finding with the seed, not a crash of the bridge
            problems.append(f"seed {seed}: the core refuses the machine of the pin {json.dumps(pin, sort_keys=True)}: {str(e)[:300]}")
            continue
        emitted_here.update(got)
        compared.append((seed_text, seed, pin, extra, moved, got, want))
    for seed_text, seed, pin, extra, moved, got, want in compared:
        derived = {pref: {"published": ABSENT, "candidate": want[pref], "why": NEW_IN_CANDIDATE} for pref in want if other_core and pref not in emitted_here}
        for pref in sorted(set(got) | set(want)):
            if pref not in derived and got.get(pref, ABSENT) != want.get(pref, ABSENT):
                problems.append("seed %d: %s is %s here and %s in the candidate" % (seed, pref, json.dumps(got.get(pref, ABSENT), sort_keys=True), json.dumps(want.get(pref, ABSENT), sort_keys=True)))
        doc["seeds"][seed_text] = {"pin": pin, "extra_prefs": extra, "moved": sorted(moved), "derived": dict(sorted(derived.items()))}
    # The other direction: a pref the published core emits under a name the candidate emits for no seed (removed, or renamed without a row of RENAMED). It is compared nowhere, so it is said.
    doc["removed"] = sorted(names_here - set(exported["names"])) if other_core else []
    if problems:
        raise NotTheSameMachine("non è la stessa macchina: %d pref(s) of the machine differ after the pins\n" % len(problems) + "\n".join(problems[:200]))
    return doc


def write_json(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--out", type=Path, required=True, help="the folder that gets %s" % EXPORT_FILE)
    e.add_argument("--seed", type=int, action="append", required=True)
    e.add_argument("--varies-seeds", type=int, default=VARIES_SEEDS)
    e.add_argument("--common", type=Path, help="the file of `common`: the pins the candidate's machine is read with")
    e.add_argument("--for-engine", type=Path, help="the published engine's binary: what the candidate's core says to it in other words is exported as `said_to_published`")
    c = sub.add_parser("common")
    c.add_argument("--out", type=Path, required=True, help="the folder that gets %s" % COMMON_FILE)
    c.add_argument("--seed", type=int, action="append", required=True)
    b = sub.add_parser("bridge")
    b.add_argument("--export", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True, help="the folder that gets %s" % MACHINE_FILE)
    b.add_argument("--varies-seeds", type=int, default=None)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the oracle reads this output as UTF-8, whatever the console of the machine is
    if args.cmd == "common":
        doc = common(sorted(set(args.seed)))
        write_json(args.out / COMMON_FILE, doc)
        print("common pins of %d seeds from core %s: %s" % (len(doc["seeds"]), doc["core"], ", ".join(FROM_PUBLISHED)))
        return 0
    if args.cmd == "export":
        shared = json.loads(args.common.read_text(encoding="utf-8")) if args.common else None
        try:
            doc = export(sorted(set(args.seed)), args.varies_seeds, shared, args.for_engine)
        except NotTheSameMachine as e:
            print("MACHINE: %s" % e)
            return 2
        write_json(args.out / EXPORT_FILE, doc)
        print("exported %d seeds of core %s: %d pin keys, %d decided by the seed (%s)" % (len(doc["seeds"]), doc["core"], len(doc["keys"]), len(doc["varies"]), ", ".join(doc["varies"])))
        return 0
    try:
        doc = bridge(json.loads(args.export.read_text(encoding="utf-8")), args.varies_seeds)
    except StaleOverlay as e:
        print("STALE OVERLAY: %s" % e)
        return 1
    except NotTheSameMachine as e:
        print("MACHINE: %s" % e)
        return 2
    write_json(args.out / MACHINE_FILE, doc)
    moved = sorted({k for body in doc["seeds"].values() for k in body["moved"]})
    derived = sorted({f'{seed}@{", ".join(sorted(body["derived"]))}' for seed, body in doc["seeds"].items() if body["derived"]})
    print("bridged %d seeds of core %s to the machine of core %s: %d keys pinned, %d prefs carried, keys moved: %s" % (
        len(doc["seeds"]), doc["core"], doc["export_core"], len(doc["pinned"]), len(doc["overlay"]), ", ".join(moved) or "none"))
    if derived:
        print("derived (the two releases differ where no pin reaches: declared, not given): " + "; ".join(derived))
    if doc["removed"]:
        print("removed (the published core emits them and the candidate does not: a rename with no row of RENAMED, or a pref that went): " + ", ".join(doc["removed"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
