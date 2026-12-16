"""The pinned record of Nimbus that the dual-stack lab serves, and what is checked of it (``tests/data/nimbus_rs``).

Nimbus reads two Remote Settings collections, ``nimbus-desktop-experiments`` and ``nimbus-secure-experiments``. The files are what the production server answered on 2026-12-16 for
``/buckets/main/collections/<collection>/changeset?_expected=0``: the whole body (``timestamp``, ``metadata`` with the signature and its ``x5u``, ``changes``), gzip-compressed with no file time so that the
bytes of the archive are the same on every machine. ``chain.pem`` is the certificate chain that ``x5u`` names (the signature of a collection is verified against it, and against Mozilla's own root, which the browser holds). ``PINNED.json``
holds, for each file, the timestamp, the number of records, the sha256 of the bytes and the sha256 of the canonical JSON of the records (the ``changes`` sorted by ``id``, written with sorted keys,
separators ``,`` and ``:``, no ASCII escapes, UTF-8: the form the core's selection test of the rollouts is pinned to), and for the chain its sha256 and the day its leaf certificate stops being valid.

The signature is verified at the time the browser runs, with the certificate of the chain: once the leaf is past its ``notAfter`` the record no longer verifies and Nimbus enrols nothing. ``leaf_days_left`` says how
many days remain, and ``expiry_problem`` is what a unit test says of it: a sentence from ``REFIX_DAYS`` (14) days before the day, with how the record is pinned again (``scripts/pin_nimbus_record.py``).
"""
from __future__ import annotations

import base64
import datetime
import gzip
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

DATA = Path(__file__).resolve().parent / "data" / "nimbus_rs"
PINNED_FILE = DATA / "PINNED.json"
#: The collections in the order the loader reads them.
COLLECTIONS = ("nimbus-desktop-experiments", "nimbus-secure-experiments")
#: From this many days before the day its leaf stops being valid the pinned record is a problem: time to pin it again before the signature stops verifying.
REFIX_DAYS = 14


def pinned() -> Dict[str, Any]:
    return json.loads(PINNED_FILE.read_text(encoding="utf-8"))


def changeset_bytes(collection: str) -> bytes:
    """The body of the changeset of ``collection`` as the production server sent it."""
    with gzip.open(DATA / pinned()["collections"][collection]["file"], "rb") as handle:
        return handle.read()


def chain_bytes() -> bytes:
    return (DATA / pinned()["chain"]["file"]).read_bytes()


def canonical_records_sha256(changes: List[Dict[str, Any]]) -> str:
    ordered = sorted(changes, key=lambda record: record["id"])
    return hashlib.sha256(json.dumps(ordered, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def problems() -> List[str]:
    """What is wrong with the files against ``PINNED.json``, each as a sentence; empty when every byte is the pinned one."""
    found: List[str] = []
    pin = pinned()
    for collection in COLLECTIONS:
        entry = pin["collections"][collection]
        raw = changeset_bytes(collection)
        if len(raw) != entry["bytes"] or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            found.append("%s: the bytes are not the pinned ones (%d bytes, sha256 %s; pinned %d bytes, %s)" % (collection, len(raw), hashlib.sha256(raw).hexdigest(), entry["bytes"], entry["sha256"]))
            continue
        body = json.loads(raw)
        if body["timestamp"] != entry["timestamp"]:
            found.append("%s: timestamp %s, pinned %s" % (collection, body["timestamp"], entry["timestamp"]))
        if len(body["changes"]) != entry["records"]:
            found.append("%s: %d records, pinned %d" % (collection, len(body["changes"]), entry["records"]))
        if canonical_records_sha256(body["changes"]) != entry["records_canonical_sha256"]:
            found.append("%s: the canonical records are not the pinned ones" % collection)
        if [s["x5u"] for s in body["metadata"]["signatures"]] != entry["x5u"]:
            found.append("%s: the x5u of the signatures is not the pinned one" % collection)
    chain = chain_bytes()
    if len(chain) != pin["chain"]["bytes"] or hashlib.sha256(chain).hexdigest() != pin["chain"]["sha256"]:
        found.append("chain.pem: %d bytes, sha256 %s; pinned %d bytes, %s" % (len(chain), hashlib.sha256(chain).hexdigest(), pin["chain"]["bytes"], pin["chain"]["sha256"]))
    return found


def leaf_not_after(chain: Optional[bytes] = None) -> datetime.date:
    """The day the first certificate of the chain (the leaf that signs the collections) stops being valid, read from the certificate."""
    from cryptography import x509

    text = (chain if chain is not None else chain_bytes()).decode("ascii")
    bodies = re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", text, re.S)
    if not bodies:
        raise ValueError("the chain holds no certificate")
    return x509.load_der_x509_certificate(base64.b64decode("".join(bodies[0].split()))).not_valid_after_utc.date()


def leaf_days_left(today: Optional[datetime.date] = None, chain: Optional[bytes] = None) -> int:
    """How many days remain from ``today`` (the day of the machine by default, UTC) until the leaf of the chain stops being valid; negative once it has."""
    day = today if today is not None else datetime.datetime.now(datetime.timezone.utc).date()
    return (leaf_not_after(chain) - day).days


def expiry_problem(today: Optional[datetime.date] = None, chain: Optional[bytes] = None) -> Optional[str]:
    """``None`` while the leaf of the chain has more than ``REFIX_DAYS`` days left; from then on the sentence that says what to do."""
    left = leaf_days_left(today, chain)
    if left > REFIX_DAYS:
        return None
    day = leaf_not_after(chain).isoformat()
    state = "has %d days left" % left if left >= 0 else "stopped being valid %d days ago" % -left
    return (
        "the certificate that signs the pinned record of Nimbus (tests/data/nimbus_rs/chain.pem) is valid until %s and %s: from %d days before that day the record no longer verifies in the browser and Nimbus enrols nothing. "
        "Pin the record again: run `python scripts/pin_nimbus_record.py` (it reads the two changesets and the chain from the production server and rewrites tests/data/nimbus_rs, PINNED.json with the new sha256 among them), "
        "put the new sha256, timestamps and counts in tests/test_the_pinned_nimbus_record_is_the_one_that_was_signed.py, and commit the files together." % (day, state, REFIX_DAYS)
    )


def settings_url() -> str:
    """The server of Remote Settings the record was read from, without its path: ``https://<host>`` (the form of ``PINNED.json``'s ``source``)."""
    parts = urlsplit(pinned()["source"])
    return "%s://%s" % (parts.scheme, parts.netloc)


def settings_host() -> str:
    """The name of the production server of Remote Settings, from ``PINNED.json``: what a browser that is not given another server asks for the record."""
    return urlsplit(pinned()["source"]).hostname or ""


#: The versions of the API of the server of Remote Settings the lab answers. ``v1`` is the one ``PINNED.json`` was read from; ``v2`` is the one Firefox 159 asks (``AppConstants.REMOTE_SETTINGS_SERVER_URLS``,
#: ``https://firefox.settings.services.mozilla.com/v2``, toolkit/modules/AppConstants.sys.mjs:211-216). The production server answered the same bytes at both on the day the record was pinned.
API_VERSIONS = ("v1", "v2")


def server_path(collection: str, version: str = "v1") -> str:
    """The path at which the production server answers the changeset of ``collection`` (``/<version>/buckets/main/collections/<collection>/changeset``), from ``PINNED.json``'s ``source``."""
    return urlsplit(pinned()["source"]).path.replace("<collection>", collection).replace("/v1/", "/%s/" % version, 1)


def x5u() -> str:
    """The one URL the signatures of the two collections name for their certificate chain (a record whose collections name two is refused)."""
    urls = {url for collection in COLLECTIONS for url in pinned()["collections"][collection]["x5u"]}
    if len(urls) != 1:
        raise ValueError("the signatures of the pinned record name %d chains, not one" % len(urls))
    return urls.pop()


def x5u_host() -> str:
    return urlsplit(x5u()).hostname or ""


def x5u_path() -> str:
    return urlsplit(x5u()).path
