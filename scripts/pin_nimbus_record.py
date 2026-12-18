"""Pin again the record of Nimbus that the dual-stack lab serves (``tests/data/nimbus_rs``).

    python scripts/pin_nimbus_record.py

reads from the production server of Remote Settings the changeset of each collection of ``tests/_nimbus_record.COLLECTIONS`` (the whole body, ``?_expected=0``) and the chain its signature names
(``x5u``), writes the two changesets as gzip with no file time, writes ``chain.pem`` and writes ``PINNED.json`` with the new sha256, sizes, timestamps, record counts and the day the leaf of the chain stops being valid.
The test that turns red 14 days before that day (``tests/test_the_pinned_nimbus_record_is_the_one_that_was_signed.py``) goes green again when this has run and the files are committed. Nothing else needs to change:
the numbers the tests compare with come from ``PINNED.json`` and from the certificate, except the sha256 and timestamps written once more in that test file, which are changed by hand with the files (that is their purpose).
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import hashlib
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

import _nimbus_record as record  # noqa: E402

SERVER = "https://firefox.settings.services.mozilla.com/v1"
CHANGESET = SERVER + "/buckets/main/collections/%s/changeset?_expected=0"


def build_pinned(bodies: Dict[str, bytes], chain: bytes, read_date: str, files: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """The content of ``PINNED.json`` for the whole bodies of the changesets (by collection) and the chain, read on ``read_date``."""
    collections: Dict[str, Any] = {}
    for collection in record.COLLECTIONS:
        raw = bodies[collection]
        body = json.loads(raw)
        collections[collection] = {
            "bytes": len(raw),
            "file": (files or {}).get(collection, "%s.changeset.json.gz" % collection),
            "records": len(body["changes"]),
            "records_canonical_sha256": record.canonical_records_sha256(body["changes"]),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "timestamp": body["timestamp"],
            "x5u": [s["x5u"] for s in body["metadata"]["signatures"]],
        }
    text = chain.decode("ascii")
    return {
        "chain": {
            "bytes": len(chain),
            "certificates": text.count("-----BEGIN CERTIFICATE-----"),
            "file": "chain.pem",
            "leaf_not_after": record.leaf_not_after(chain).isoformat(),
            "leaf_subject": _leaf_subject(chain),
            "sha256": hashlib.sha256(chain).hexdigest(),
        },
        "collections": collections,
        "format": "nimbus-rs-record/1",
        "read_date": read_date,
        "source": SERVER + "/buckets/main/collections/<collection>/changeset?_expected=0",
    }


def _leaf_subject(chain: bytes) -> str:
    import base64
    import re

    from cryptography import x509

    first = re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", chain.decode("ascii"), re.S)[0]
    return x509.load_der_x509_certificate(base64.b64decode("".join(first.split()))).subject.rfc4514_string()


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args(argv)
    bodies = {collection: _get(CHANGESET % collection) for collection in record.COLLECTIONS}
    urls = {s["x5u"] for raw in bodies.values() for s in json.loads(raw)["metadata"]["signatures"]}
    if len(urls) != 1:
        print("the signatures of the collections name %d chains, not one: %s" % (len(urls), sorted(urls)), file=sys.stderr)
        return 1
    chain = _get(urls.pop())
    pinned = build_pinned(bodies, chain, datetime.datetime.now(datetime.timezone.utc).date().isoformat())
    for collection, raw in bodies.items():
        (record.DATA / pinned["collections"][collection]["file"]).write_bytes(gzip.compress(raw, mtime=0))
    (record.DATA / "chain.pem").write_bytes(chain)
    record.PINNED_FILE.write_text(json.dumps(pinned, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print("pinned: leaf valid until %s; the sha256 written in tests/test_the_pinned_nimbus_record_is_the_one_that_was_signed.py are changed by hand" % pinned["chain"]["leaf_not_after"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
