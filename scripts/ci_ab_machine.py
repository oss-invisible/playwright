#!/usr/bin/env python3
"""The machine of the A/B oracle: the published set reads the same declared machine as the candidate, for the same seed.

The oracle's two sides are two releases of the core. The same seed draws a different machine in each (the 76 draws the device and the seed of the render noise that the 74 does
not pin, and the 74 draws the audio chain, the codecs and the colour scheme that the 76 holds as constants), so "same seed, same bytes" compared two machines and 28.755
leaves differed (run 50614924327). This gives the published side the candidate's machine by what a user of the published set has: `pin` and `extra_prefs` of
InvisiblePlaywright. The published core and wrapper are not touched, and neither is the candidate.

  export  (the candidate's python)   for each seed: the pin keys and their values, the prefs of the machine, with the language and the zone of scripts/persona_cover.py, and the
                                     keys the seed decides over VARIES_SEEDS seeds.
  bridge  (the published set's python)   fixes to the candidate's value every key that the seed decides in ONE of the two cores and that the published core can pin
                                     (`pin_keys()` when it has it, else `_PIN_GROUPS` and `_PIN_TOP`). A key that is a constant in both cores is not fixed: a release that changes a
                                     constant stays visible. A key the seed decides and the published core cannot pin goes by OVERLAY, a pref of extra_prefs: no row today.
                                     The CSS size of the screen (`zoom.stealth.screen.width`, `.height`) is the one pref pair the two cores derive differently from the same pins, at a scale
                                     that is not a whole number of app units per device pixel (1.75, 2.25, 3.5, 4.5): it is NOT given to the published side (the published engine refuses a size
                                     that its own formula does not give) but written in the machine file, per seed, under `derived`, with both values and the reason; see CSS_SIZE.
                                     The GPU the candidate says in ONE pref (webgl.persona) is compared as the three prefs the published cores say it in (webgl.renderer, webgl.vendor, webgl.int_params: `split_persona`).
                                     A pref that the candidate's core emits and the published core does not emit at all (NEW_PREFS) cannot be given to it (the published engine does not read it): it is
                                     written under `derived` too, with published "<absent>", the candidate's value and the reason; see NEW_PREFS.
                                     Before any browser it launches nothing, but it checks: every pref of the machine (persona_cover's DIMENSIONS, the webgl.* prefs, EXCLUDED and DERIVED) must
                                     be equal on both sides, or it exits 2, "non è la stessa macchina", with the prefs and the values. It writes machine.json.

    python ci_ab_machine.py export --out DIR --seed N [--seed N ...] [--varies-seeds 2000]       (DIR/machine-export.json)
    python ci_ab_machine.py bridge --export FILE --out DIR [--varies-seeds 2000]                  (DIR/machine.json)

`scripts/ci_host_gate.py dump --machine DIR/machine.json` launches each seed with the `pin` and the `extra_prefs` of its entry. Exit codes: 0 done, 1 an OVERLAY row that is stale (the published
core can pin its key: remove the row; or a NEW_PREFS row whose pref the published core emits), 2 not the same machine, or a core that refuses a pin.

STALE OVERLAY. Once the published core can pin the key of an OVERLAY row the row is red: "togli la voce di OVERLAY". The two rows of the 74 (`gpu.device`, `webgl.render_noise_seed`) went when the
published core became the 77, whose `pin_keys()` has both; tests/test_ab_oracle.py is red on a stale row in the pull request that moves the published set, before the gate of a candidate.
The same holds for a NEW_PREFS row once the published core emits its pref: "togli la voce di NEW_PREFS".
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
#: How many seeds say which keys a seed decides.
VARIES_SEEDS = 2000
#: The keys a seed decides in the candidate and that the published core cannot pin, with the pref that carries each. A row lives only while the published core cannot pin its key: the
#: published core is the 77 (ci/py-lock/published.txt), which pins every key a seed decides, so there is none.
OVERLAY: dict = {}
#: The prefs the two cores derive differently from the SAME pins, and the pin that each is derived from: the CSS size of the screen. The panel and the scale are pinned (screen.width,
#: screen.height, screen.dpr, in device pixels) and both cores agree on them. The published core divides the panel by the scale Windows names (2880 / 2.25 = 1280); the candidate by
#: the scale a page lives, 60 / round(60 / dpr) app units per device pixel (60 / 27 = 2.2222: 2880 / 2.2222 = 1296), as retail Firefox does (invisible_core/_fpforge/profile.py:845
#: and 891, retail 159: a 1600x1200 panel at 175% reads 907x680). The two differ only where 60 / round(60 / dpr) is not the scale (1.75, 2.25, 3.5, 4.5). It is not a pin key, so no pin
#: closes it, and it is not given to the published side by extra_prefs either: the published engine refuses that pair (layout.css.devPixelsPerPx 2.25 with a 1296 CSS screen over a
#: 2880 work area, run 50808685132) and the published core refuses the scale 60 / 27. It is a difference between the two releases, declared by the bridge in the machine file
#: (`derived`) and by ci/ab-oracle-expected.json on the leaves a page reads it on. Only these two prefs, only at such a scale, and only with these two values: any other pref that
#: differs after the pins is still exit 2.
CSS_SIZE = {personas.P + "screen.width": "screen.width", personas.P + "screen.height": "screen.height"}
#: What a pref reads as on a side that does not emit it.
ABSENT = "<absent>"
#: The prefs that the candidate's core emits and the published core does not, with the reason: no pin and no extra_pref can give them to the published side, whose engine does not read them.
#: Only these, only while the published core does not emit them for any seed: any other pref that one side does not emit is still exit 2. A row whose pref the published core emits is stale.
NEW_PREFS = {
    personas.P + "screen.min_track_width": "F141: the smallest width Windows allows a window, a formula of the declared scale alone (window_frame.py of the core); new in the release of the candidate, "
                                           "so the published core does not emit it and its engine does not read it",
    personas.P + "screen.min_track_height": "F141: the smallest height Windows allows a window, a formula of the declared scale alone (window_frame.py of the core); new in the release of the "
                                            "candidate, so the published core does not emit it and its engine does not read it",
}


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
    text = out.get(personas.WEBGL_PERSONA)
    lines = text.split("\n") if isinstance(text, str) else []
    if [line.partition("=")[0] for line in lines] != list(PERSONA_LINES) or not all(line.partition("=")[2] for line in lines):
        return out
    del out[personas.WEBGL_PERSONA]
    for key, line in zip(PERSONA_LINES, lines):
        out[personas.WEBGL + key] = line.partition("=")[2]
    return out


def machine_prefs(profile, extra_prefs=None) -> dict:
    """The prefs of the machine that the core emits for `profile` (with the language and the zone of persona_cover), the GPU as the published cores say it (`split_persona`)."""
    emitted = split_persona(_prefs_module().translate_profile_to_prefs(profile, locale=personas.LOCALE, timezone=personas.ZONE, extra_prefs=extra_prefs or None))
    return {k: _plain(emitted[k]) for k in sorted(machine_pref_keys(emitted))}


def core_version() -> str:
    try:
        from invisible_core import __version__

        return str(__version__)
    except Exception:  # noqa: BLE001 - a label of the file, not a decision
        return "unknown"


def export(seeds, varies_seeds: int = VARIES_SEEDS) -> dict:
    """The candidate's machine for each of `seeds`."""
    fp = _fpforge()
    keys = pinnable(fp)
    doc = {"format": EXPORT_FORMAT, "core": core_version(), "locale": personas.LOCALE, "zone": personas.ZONE, "keys": list(keys),
           "varies": varying_keys(fp, keys, range(varies_seeds)), "varies_seeds": varies_seeds, "seeds": {}}
    for seed in seeds:
        profile = fp.generate_profile(seed)
        pin = {}
        for k in keys:
            value = read_key(profile, k)
            if value is not _NO:
                pin[k] = _plain(value)
        doc["seeds"][str(seed)] = {"pin": pin, "prefs": machine_prefs(profile)}
    return doc


def lived_units(dpr: float) -> int:
    """App units per device pixel that a page lives at the scale `dpr`: 60 / dpr, rounded half away from zero (the candidate's `apd`)."""
    return int(60 / dpr + 0.5)


def scale_is_whole_units(dpr: float) -> bool:
    """True when 60 / lived_units(dpr) is the scale itself (1.0, 1.25, 1.5, 2.0, 2.5, 3.0): both cores read the same CSS size there."""
    units = lived_units(dpr)
    return units > 0 and abs(60 / units - dpr) < 1e-9


def css_published(device: int, dpr: float) -> int:
    """The CSS size the published core reads: the panel by the scale Windows names (invisible_core/_fpforge/profile.py `_css`: int(device / dpr + 0.5))."""
    return int(device / dpr + 0.5)


def css_candidate(device: int, dpr: float) -> int:
    """The CSS size the candidate reads: the panel by the scale a page lives, device * units / 60 rounded half away from zero, in integers."""
    return (2 * device * lived_units(dpr) + 60) // 120


def derived_css_size(pref: str, pin: dict, got, want) -> dict | None:
    """What the machine file says about `pref` when the two sides read another CSS size from the same pins, or None when this is not that difference: the pref is not one of CSS_SIZE,
    the pin has no panel or scale, the scale is a whole number of units (the two cores agree there, so a difference is a finding), or a side reads another value than its own formula."""
    key = CSS_SIZE.get(pref)
    device, dpr = pin.get(key), pin.get("screen.dpr")
    if key is None or not isinstance(device, int) or isinstance(device, bool) or not isinstance(dpr, (int, float)) or dpr <= 0 or scale_is_whole_units(dpr):
        return None
    if got != css_published(device, dpr) or want != css_candidate(device, dpr):
        return None
    return {"published": got, "candidate": want, "panel": device, "dpr": dpr, "lived": 60 / lived_units(dpr),
            "why": f"the published core divides the panel by the scale Windows names, the candidate by the scale a page lives (60 / {lived_units(dpr)} app units per device pixel), as retail Firefox does"}


class NotTheSameMachine(Exception):
    """The published core, given the candidate's pins, still emits another pref of the machine (or refuses a pin)."""


class StaleOverlay(Exception):
    """The published core can pin the key of an OVERLAY row, or emits the pref of a NEW_PREFS row: the row has to go."""


def bridge(exported: dict, varies_seeds: int | None = None, overlay: dict | None = None, new_prefs: dict | None = None) -> dict:
    """The `pin` and the `extra_prefs` that give this core the machine of `exported`, for each seed of it; raises NotTheSameMachine when they do not."""
    overlay = OVERLAY if overlay is None else overlay
    new_prefs = NEW_PREFS if new_prefs is None else new_prefs
    # A core bridged to its own export is not a published side: what it emits is what the candidate emits, so no row of NEW_PREFS can be stale by it.
    other_core = exported.get("core") != core_version()
    emitted_new = set()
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
        extra = {pref: body["prefs"][pref] for pref in carried.values() if pref in body["prefs"]}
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
            problems.append("seed %d: the core refuses the pin %s: %s" % (seed, json.dumps(pin, sort_keys=True), str(e)[:300]))
            continue
        try:
            got = machine_prefs(profile, extra)
        except Exception as e:  # noqa: BLE001 - a published core that refuses the machine is a finding with the seed, not a crash of the bridge
            problems.append(f"seed {seed}: the core refuses the machine of the pin {json.dumps(pin, sort_keys=True)}: {str(e)[:300]}")
            continue
        want = body["prefs"]
        derived = {}
        if other_core:
            emitted_new.update(pref for pref in new_prefs if pref in got)
        for pref, why in new_prefs.items():
            if pref in want and pref not in got:
                derived[pref] = {"published": ABSENT, "candidate": want[pref], "why": why}
        for pref in CSS_SIZE:
            if pref in want and pref in got and got[pref] != want[pref]:
                why = derived_css_size(pref, pin, got[pref], want[pref])
                if why:
                    derived[pref] = why
        for pref in sorted(set(got) | set(want)):
            if pref not in derived and got.get(pref, ABSENT) != want.get(pref, ABSENT):
                problems.append("seed %d: %s is %s here and %s in the candidate" % (seed, pref, json.dumps(got.get(pref, ABSENT), sort_keys=True), json.dumps(want.get(pref, ABSENT), sort_keys=True)))
        doc["seeds"][seed_text] = {"pin": pin, "extra_prefs": extra, "moved": sorted(moved), "derived": dict(sorted(derived.items()))}
    if emitted_new:
        names = ", ".join(sorted(emitted_new))
        raise StaleOverlay("togli la voce di NEW_PREFS: %s (the core of this side emits %s: scripts/ci_ab_machine.py NEW_PREFS says the published core does not)" % (names, names))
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
    b = sub.add_parser("bridge")
    b.add_argument("--export", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True, help="the folder that gets %s" % MACHINE_FILE)
    b.add_argument("--varies-seeds", type=int, default=None)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the oracle reads this output as UTF-8, whatever the console of the machine is
    if args.cmd == "export":
        doc = export(sorted(set(args.seed)), args.varies_seeds)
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
