#!/usr/bin/env python3
"""Write tests/data/playwright_protocol.json from Playwright's protocol spec, and the list of
the commands `slow_mo` delays.

The JSON is what tests/test_every_protocol_parameter_is_decided.py holds the server
to: every command, every parameter, every flag of a command and every event a
Playwright client of these versions can use. It is taken from
packages/protocol/spec/*.yml of the release tags of microsoft/playwright, never
written by hand. `_juggler/slow_mo_commands.py` is written from the same spec, from
the `slowMo` flag, and the same test holds it to the JSON.

    python scripts/extract_playwright_protocol.py --out tests/data/playwright_protocol.json \\
        1.61.0 <commit of v1.61.0> <directory with its spec/*.yml> \\
        1.62.0 <commit of v1.62.0> <directory with its spec/*.yml>

A new Playwright release is added by one more triple. The file records the commit
and the sha256 of every yml it was made from, and a sha256 of its own content, so
that a value edited by hand is red in the test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

# How deep inside an object parameter the names are listed: `a`, `a.b`, `a.b.c`.
DEPTH = 2

SLOW_MO_MODULE = Path(__file__).resolve().parent.parent / "src/invisible_playwright/_juggler/slow_mo_commands.py"


def content_sha256(data: dict) -> str:
    """The sha256 of everything in the extract but the sha256 itself."""
    body = {k: v for k, v in data.items() if k != "content_sha256"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parameters(doc: dict, spec: dict | None, prefix: str = "", depth: int = 0) -> list[str]:
    """The paths of the parameters of one command, with mixins expanded."""
    found: list[str] = []
    for name, kind in (spec or {}).items():
        if name.startswith("$mixin"):
            found += _parameters(doc, doc[kind]["properties"], prefix, depth)
            continue
        path = prefix + name
        found.append(path)
        if depth >= DEPTH or not isinstance(kind, dict):
            continue
        written = str(kind.get("type", "object"))
        if written.startswith("object") and "properties" in kind:
            found += _parameters(doc, kind["properties"], path + ".", depth + 1)
        elif written.startswith("array"):
            items = kind.get("items")
            if isinstance(items, dict) and "properties" in items:
                found += _parameters(doc, items["properties"], path + "[].", depth + 1)
    return found


def _members(doc: dict, name: str, section: str) -> dict:
    """The commands or the events of an interface, with what it inherits."""
    interface = doc[name]
    found: dict = {}
    if interface.get("extends") in doc:
        found.update(_members(doc, interface["extends"], section))
    found.update(interface.get(section) or {})
    return found


def extract(docs: dict[str, dict]) -> dict:
    """``{version: the merged yml of that version}`` -> the commands and events.

    Each command, parameter, flag and event carries the versions that have it.
    """
    commands: dict[str, dict] = {}
    events: dict[str, list[str]] = {}
    for version in sorted(docs):
        doc = docs[version]
        for type_, interface in doc.items():
            if interface.get("type") != "interface":
                continue
            for method, spec in _members(doc, type_, "commands").items():
                entry = commands.setdefault(f"{type_}.{method}", {"versions": [], "params": {}, "flags": {}})
                entry["versions"].append(version)
                for flag, on in ((spec or {}).get("flags") or {}).items():
                    if on:
                        entry["flags"].setdefault(flag, []).append(version)
                for path in _parameters(doc, (spec or {}).get("parameters")):
                    entry["params"].setdefault(path, []).append(version)
            for event in _members(doc, type_, "events"):
                events.setdefault(f"{type_}.{event}", []).append(version)
    return {"commands": commands, "events": events}


def slow_mo_module(commands: dict) -> str:
    """The source of the module the server reads: the commands flagged `slowMo`."""
    flagged = sorted(tuple(name.split(".", 1)) for name, entry in commands.items() if "slowMo" in entry["flags"])
    return "".join([
        '"""The commands whose reply `slow_mo` holds: the ones Playwright\'s protocol flags `slowMo`.\n\n',
        "Written by scripts/extract_playwright_protocol.py from the protocol spec, never by hand;\n",
        "tests/test_every_protocol_parameter_is_decided.py holds it to tests/data/playwright_protocol.json.\n",
        '"""\n\n',
        "SLOW_MO_COMMANDS = frozenset({\n",
        *('    ("%s", "%s"),\n' % pair for pair in flagged),
        "})\n",
    ])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--slow-mo-module", default=SLOW_MO_MODULE, type=Path)
    parser.add_argument("triples", nargs="+", help="version commit directory, repeated")
    args = parser.parse_args(argv)
    if len(args.triples) % 3:
        parser.error("give triples: version, commit, directory")

    import yaml  # only the person rebuilding the file needs it

    docs: dict[str, dict] = {}
    sources: dict[str, dict] = {}
    for version, commit, directory in zip(*[iter(args.triples)] * 3):
        files = sorted(Path(directory).glob("*.yml"))
        if not files:
            parser.error(f"no yml in {directory}")
        doc: dict = {}
        shas: dict[str, str] = {}
        for path in files:
            raw = path.read_bytes()
            shas[path.name] = hashlib.sha256(raw).hexdigest()
            doc.update(yaml.safe_load(raw.decode("utf-8")) or {})
        docs[version] = doc
        sources[version] = {"commit": commit, "files": shas}

    data = {
        "source": "microsoft/playwright packages/protocol/spec/*.yml",
        "versions": sources,
        **extract(docs),
    }
    data["content_sha256"] = content_sha256(data)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")
    args.slow_mo_module.write_text(slow_mo_module(data["commands"]), encoding="utf-8", newline="\n")
    print(f"{args.out}: {len(data['commands'])} commands, {len(data['events'])} events")


if __name__ == "__main__":
    main()
