"""The TEXT and BLEND sections of the host gate's page, raw, as a browser reads them, and the count of the pixels that move.

    leaves.py retail <folder of firefox.exe> <out>    a new profile: its first launch and the warm ones (RUNNER_LABEL names the machine)
    leaves.py ours <browser> <out>                    ours, launched as the e2e test launches it
    leaves.py compare <folder> [<folder>...]          [--records <tests/data>]: retail against retail (same machine, other machines), ours against retail

The page is cut exactly as tests/test_the_text_leaves_are_those_of_retail_e2e.py cuts it, so the leaves and their names are those of that test.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import itertools
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "text_matrix"))
import capture  # noqa: E402

PAGE_FILE = HERE.parent / "host_gate" / "host_gate_page.html"
BANNER = "// ================================================================= "
SECTIONS = {"TEXT": "CONTROL", "BLEND": "SURFACE"}
SCALES = ("1.0", "1.5")
#: (launch, section, prefs branch) of one profile: the first launch of it, two more of the same page, two of the blended one, one with the product's prefs
LAUNCHES = ((1, "TEXT", "asis"), (2, "TEXT", "asis"), (3, "TEXT", "asis"), (4, "BLEND", "asis"), (5, "BLEND", "asis"), (6, "TEXT", "product"))


def page(section: str) -> bytes:
    source = PAGE_FILE.read_text(encoding="utf-8")
    head = source[: source.index(BANNER + "TEXT")]
    body = source[source.index(BANNER + section): source.index(BANNER + SECTIONS[section])]
    tail = (
        "await fetch('/out', {method: 'POST', body: JSON.stringify(G)});\n"
        "} )().catch(e => fetch('/out', {method: 'POST', body: JSON.stringify({error: String(e && e.stack || e)})}));\n</script>\n"
    )
    return (head + body + tail).encode("utf-8")


def parsed(served, scale: str) -> dict:
    read = json.loads(served.posted[0])
    if "error" in read:
        raise SystemExit("the page failed: %s" % read["error"])
    if read["meta"]["devicePixelRatio"] != float(scale):
        raise SystemExit("the page was drawn at %s, not at %s" % (read["meta"]["devicePixelRatio"], scale))
    return read["items"]


def keep(out: Path, meta: dict, items: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    name = "%(who)s-%(runner)s-s%(scale)s-%(section)s-%(branch)s-l%(launch)d.json.gz" % meta
    with gzip.open(out / name, "wt", encoding="utf-8") as f:
        json.dump({"meta": meta, "items": items}, f)
    print("  kept %s (%d leaves)" % (name, len(items)), flush=True)


def retail_launch(firefox: Path, prefs: dict, body: bytes, scale: str, profile: str) -> tuple:
    """One launch of the official build on `profile` (a new one when ""), ended the way a user's ends."""
    port = capture.free_port()
    served = capture.Served(body)
    browser, profile = capture.start(firefox, {**prefs, "marionette.port": port, "remote.prefs.recommended": False},
                                     ["-marionette", served.url + "?retail=1"], profile=profile)
    done = False
    try:
        why = served.wait(120, 420, alive=lambda: browser.poll() is None)
        if why:
            raise SystemExit("no reading: %s" % why)
        items = parsed(served, scale)
        capture.quit_browser(browser, port)
        done = True
    finally:
        served.close()
        if not done:
            capture.stop(browser, profile)
    return profile, items


def retail(folder: Path, out: Path) -> None:
    firefox = folder / "firefox.exe"
    runner = os.environ["RUNNER_LABEL"]
    base = {"who": "retail", "runner": runner, "application": capture.application(folder), "libraries": capture.libraries(folder), "host": capture.host(),
            "fonts": capture.fonts_of(Path(os.environ["SystemRoot"]) / "Fonts")}
    for scale in SCALES:
        profile = ""
        for launch, section, branch in LAUNCHES:
            print("retail %s scale %s launch %d %s %s" % (runner, scale, launch, section, branch), flush=True)
            prefs = {**capture.PREFS, **capture.BRANCHES[branch], "layout.css.devPixelsPerPx": scale}
            profile, items = retail_launch(firefox, prefs, page(section), scale, profile)
            keep(out, {**base, "scale": scale, "section": section, "branch": branch, "launch": launch}, items)
        shutil.rmtree(profile, ignore_errors=True)


def ours(binary: Path, out: Path) -> None:
    from invisible_playwright import InvisiblePlaywright

    runner = os.environ["RUNNER_LABEL"]
    base = {"who": "ours", "runner": runner, "application": capture.application(binary.parent), "libraries": capture.libraries(binary.parent),
            "host": capture.host(), "fonts": capture.fonts_of(binary.parent)}
    for scale, section in itertools.product(SCALES, SECTIONS):
        print("ours %s scale %s %s" % (runner, scale, section), flush=True)
        served = capture.Served(page(section))
        try:
            with InvisiblePlaywright(seed=0, headless=True, locale="en-US", timezone="America/New_York", pin={"screen.dpr": float(scale)},
                                     show_cursor=False, binary_path=str(binary)) as browser:
                tab = browser.new_page()
                tab.goto(served.url)
                for _ in range(1200):
                    if served.done.is_set():
                        break
                    tab.wait_for_timeout(500)
                else:
                    raise SystemExit("the page posted nothing")
            items = parsed(served, scale)
        finally:
            served.close()
        keep(out, {**base, "scale": scale, "section": section, "branch": "asis", "launch": 1}, items)


def moved_pixels(a, b) -> list:
    """The (x, y, largest channel difference) of the pixels that differ between two readings of an image leaf; None when they are not two images of one size."""
    if not (isinstance(a, dict) and isinstance(b, dict) and "data" in a and "data" in b and (a["w"], a["h"], a["enc"]) == (b["w"], b["h"], b["enc"])):
        return None
    x, y = base64.b64decode(a["data"]), base64.b64decode(b["data"])
    step = 4 if a["enc"] == "rgba8" else 1
    return [((i // step) % a["w"], (i // step) // a["w"], max(abs(p - q) for p, q in zip(x[i:i + step], y[i:i + step])))
            for i in range(0, len(x), step) if x[i:i + step] != y[i:i + step]]


def difference(one: dict, other: dict) -> dict:
    """The leaves that are not equal in two readings, each with its moved pixels."""
    return {name: moved_pixels(one.get(name), other.get(name)) for name in set(one) | set(other) if one.get(name) != other.get(name)}


def line(title: str, one: dict, other: dict) -> None:
    moved = difference(one, other)
    images = [v for v in moved.values() if v is not None]
    f367 = sum(1 for n in moved if n.startswith(("text.canvas.Arial", "text.canvas.Times", "text.canvas.serif", "text.canvas.sans-serif", "text.fallback.math")))
    print("%-66s %4d of %4d leaves (%3d images: %6d pixels, max %3d; %3d other); Arial/Times/serif/math %d" % (
        title, len(moved), len(set(one) | set(other)), len(images), sum(len(v) for v in images), max([p[2] for v in images for p in v] or [0]),
        len(moved) - len(images), f367))


def sha_of(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def compare(folders: list, records: Path = None) -> None:
    readings, metas = {}, {}
    for folder in folders:
        for path in sorted(Path(folder).rglob("*-l*.json.gz")):
            with gzip.open(path, "rt", encoding="utf-8") as f:
                kept = json.load(f)
            m = kept["meta"]
            readings[m["who"], m["runner"], m["scale"], m["section"], m["branch"], m["launch"]] = kept["items"]
            metas[m["who"], m["runner"]] = m
    retails = sorted({k[1] for k in readings if k[0] == "retail"})
    mine = sorted({k[1] for k in readings if k[0] == "ours"})
    for (who, runner), m in sorted(metas.items()):
        print("%-6s %-16s %s Windows %s, dwrite %s, %d font files" % (
            who, runner, m["application"], m["host"].get("windows"), m["host"].get("dwrite", {}).get("version"), len(m["fonts"])))
    for a, b in itertools.combinations(retails, 2):
        one, other = metas["retail", a]["fonts"], metas["retail", b]["fonts"]
        odd = sorted(n for n in set(one) & set(other) if one[n] != other[n])
        print("font files of the same name and other bytes, %s against %s: %d %s" % (a, b, len(odd), odd[:12]))

    def warm(runner, scale, section):
        return readings.get(("retail", runner, scale, section, "asis", 2 if section == "TEXT" else 4))

    for scale, section in itertools.product(SCALES, SECTIONS):
        print("\n== scale %s, %s" % (scale, section))
        for r in retails:
            again = readings.get(("retail", r, scale, section, "asis", 3 if section == "TEXT" else 5))
            if warm(r, scale, section) and again:
                line("retail %s: same machine, warm against warm" % r, warm(r, scale, section), again)
            first = readings.get(("retail", r, scale, section, "asis", 1))
            if first:
                line("retail %s: first launch of the profile against warm" % r, first, warm(r, scale, section))
            product = readings.get(("retail", r, scale, section, "product", 6))
            if product:
                line("retail %s: product prefs against default, warm" % r, warm(r, scale, section), product)
        for a, b in itertools.combinations(retails, 2):
            if warm(a, scale, section) and warm(b, scale, section):
                line("retail %s against retail %s, warm" % (a, b), warm(a, scale, section), warm(b, scale, section))
        everyone = [warm(r, scale, section) for r in retails if warm(r, scale, section)]
        if everyone:
            moving = {n for one in everyone[1:] for n in difference(everyone[0], one)}
            print("leaves on which the warm retails of the %d machines do not agree: %d" % (len(everyone), len(moving)))
        for o in mine:
            own = readings.get(("ours", o, scale, section, "asis", 1))
            if not own:
                continue
            for r in retails:
                if warm(r, scale, section):
                    line("ours %s against retail %s" % (o, r), own, warm(r, scale, section))
            if everyone:
                nowhere = sorted(n for n in own if all(own[n] != one.get(n) for one in everyone))
                print("ours %s: leaves that no warm retail reads as ours: %d" % (o, len(nowhere)))
                for n in nowhere[:80]:
                    near = [moved_pixels(own[n], one.get(n)) for one in everyone]
                    near = min((v for v in near if v is not None), key=len, default=None)
                    print("    %s: %s" % (n, "not an image" if near is None else "%d pixels from the nearest, (x, y, difference) %s" % (len(near), near[:6])))
    if records:
        print("\n== against the record of the test (sha256 of each leaf, as the test compares)")
        for name, section in (("text_leaves_retail_162", "TEXT"), ("blend_retail_162", "BLEND")):
            record = json.loads((records / (name + ".json")).read_text(encoding="utf-8"))
            for (who, runner, scale, kept_section, branch, launch), items in sorted(readings.items()):
                if kept_section != section or branch != "asis" or launch not in (1, 2, 4):
                    continue
                base = record["reading"][scale]
                server = record.get("reading_server_2025", {}).get(scale, {})
                for label, expected in (("record", base), ("record of Server 2025", {**base, **server} if server else None)):
                    if expected is None:
                        continue
                    odd = sorted(n for n in expected if n not in items or sha_of(items[n]) != expected[n])
                    print("%-6s %-16s scale %s launch %d against the %-22s %4d of %4d leaves differ %s" % (
                        who, runner, scale, launch, label, len(odd), len(expected), odd[:4]))


def main() -> None:
    what = sys.argv[1]
    if what == "retail":
        retail(Path(sys.argv[2]), Path(sys.argv[3]))
    elif what == "ours":
        ours(Path(sys.argv[2]), Path(sys.argv[3]))
    elif what == "compare":
        rest = sys.argv[2:]
        records = None
        if "--records" in rest:
            at = rest.index("--records")
            records = Path(rest[at + 1])
            del rest[at:at + 2]
        compare(rest, records)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
