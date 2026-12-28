"""The unit suite of one Linux Python in parts, for the short check of .github/workflows/tests.yml (jobs `unit-first` and `unit-judge`).

The argument file of the suite (scripts/ci_verdict.py args: options, then one entry per line) is dealt round-robin into parts, one runner each. Each part
writes its own junit; `merge` puts them in one file, which the judge of the suite reads as if one run had written it, so the exact count, the required
entries and the refusal of a skip hold on the whole suite.

    python scripts/ci_unit_parts.py split --args unit_args.txt --part 2 --of 5 --out part_args.txt
    python scripts/ci_unit_parts.py merge --of 5 --out unit-junit.xml DIR
"""
import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def split(lines, part, of):
    """The argument lines of part `part` (1-based) of `of`: every option, and every `of`-th entry."""
    options = [line for line in lines if not line.startswith("tests/")]
    entries = [line for line in lines if line.startswith("tests/")]
    if not 1 <= part <= of:
        raise SystemExit("FAIL there is no part %d of %d" % (part, of))
    mine = entries[part - 1::of]
    if not mine:
        raise SystemExit("FAIL part %d of %d has no entry: the suite has only %d" % (part, of, len(entries)))
    return options + mine


def merge(paths, of):
    """One <testsuites> holding every suite of the `of` junit files. A part that is missing, or ran nothing, is red."""
    if len(paths) != of:
        raise SystemExit("FAIL %d junit file(s) where %d parts run: %s" % (len(paths), of, ", ".join(p.name for p in paths) or "none"))
    root = ET.Element("testsuites")
    for path in paths:
        read = ET.parse(path).getroot()
        if next(read.iter("testcase"), None) is None:
            raise SystemExit("FAIL %s holds no test case: the part ran nothing" % path.name)
        root.extend([read] if read.tag == "testsuite" else list(read))
    return ET.ElementTree(root)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("split")
    one.add_argument("--args", required=True)
    one.add_argument("--part", type=int, required=True)
    one.add_argument("--of", type=int, required=True)
    one.add_argument("--out", required=True)
    all_ = sub.add_parser("merge")
    all_.add_argument("--of", type=int, required=True)
    all_.add_argument("--out", required=True)
    all_.add_argument("directory")
    ns = parser.parse_args(argv)
    if ns.cmd == "split":
        lines = Path(ns.args).read_text(encoding="utf-8").splitlines()
        # bytes, so that Windows does not turn the newlines into CRLF
        Path(ns.out).write_bytes("".join(line + "\n" for line in split(lines, ns.part, ns.of)).encode("utf-8"))
    else:
        merge(sorted(Path(ns.directory).rglob("*.xml")), ns.of).write(ns.out, encoding="utf-8", xml_declaration=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
