"""The Mozilla of the dual-stack lab: what the two production names that Nimbus needs answer, with the record that is pinned (``_nimbus_record``, ``tests/data/nimbus_rs``).

A Firefox of a user that has run before has the rollouts Nimbus enrolled it in (Happy Eyeballs among them), and Nimbus reads them from Remote Settings, from whatever Mozilla serves that day. The lab answers
for itself: its DNS gives the lab's address to the names the browser asks for the record, and this module is what the server at that address says. Nothing here is a pref of the browser or an override of its
server: the browser asks the production names, at the production paths, over TLS with the lab's CA (as it does for ``.test``), and gets the production record as it was read on the day it was pinned.

THE NAMES (``HOSTS``, from ``PINNED.json``, never typed here): the server of Remote Settings (``_nimbus_record.settings_host``) and the host of the chain that signs the collections (``x5u_host``).

WHAT THEY ANSWER (the paths the browser asks, ``services/settings/Utils.sys.mjs`` ``CHANGES_PATH``, ``RemoteSettingsClient._fetchChangeset`` and ``ContentSignatureVerifier``):

* ``/v2/buckets/monitor/collections/changes/changeset`` (``/v1/`` too: ``_nimbus_record.API_VERSIONS``; Firefox 159 asks ``/v2/``): the list of the collections of the record and the timestamp of each (the two of ``_nimbus_record.COLLECTIONS``), filtered by the ``bucket`` and
  ``collection`` the browser names; with ``_since`` at or after the newest timestamp the list is empty.
* ``/v2/buckets/main/collections/<collection>/changeset`` of each collection of the record: the pinned body, byte for byte, when the browser has nothing (no ``_since``) and, when it has, the records newer than
  what it has (none when it has the pinned timestamp).
* the path of the chain (``x5u_path``): the pinned certificate chain, PEM, as ``text/plain``.
* every other path of these names, and any other name: 404 with the body the server of Remote Settings writes for an unknown resource, never a made-up answer. No name of Mozilla besides these two is answered
  by the lab (its DNS says NXDOMAIN): what the browser asks of the others goes nowhere, as it would on a network with no route to Mozilla for them.

``answer`` is the pure function from a request to a response; the TLS server that speaks it is ``_dualstack_services.MozillaServer``.
"""
from __future__ import annotations

import email.utils
import json
import os
import uuid
from typing import Dict, List, Mapping, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

import _nimbus_record as record

CHANGES_PATH = "/v1/buckets/monitor/collections/changes/changeset"
#: The paths of the list of the collections, one for each version of the API the lab answers (``_nimbus_record.API_VERSIONS``: the version of the pinned record and the one Firefox 159 asks).
CHANGES_PATHS = tuple(CHANGES_PATH.replace("/v1/", "/%s/" % version, 1) for version in record.API_VERSIONS)
#: The headers the production names answer with, read on 2026-12-16: the changesets and the list of the collections are ``application/json`` with ``max-age`` 3600 and 60 and no ``ETag`` on the CDN; the chain is
#: ``text/plain; charset=utf-8`` with ``public,max-age=86400`` (Firefox refuses a chain served as anything but ``text/plain``: ``CertFetchError: Unexpected content-type``).
JSON_TYPE = "application/json"
CHAIN_TYPE = "text/plain; charset=utf-8"
#: What the server of Remote Settings writes for a path it does not know (Kinto's 404).
NOT_FOUND = {"code": 404, "errno": 111, "error": "Not Found", "message": "The resource you are looking for could not be found."}
#: The namespace of the identifiers the lab gives the entries of the list of collections: the same collection always has the same identifier.
_NAMESPACE = uuid.UUID("8c3f0a4e-5d1b-4a0e-9a57-2f0b6c1d7e11")

Response = Tuple[int, List[Tuple[str, str]], bytes]

#: The variable that says the dispatch made Mozilla unreachable from the runner (the input ``mozilla_unreachable`` of the e2e workflow; ``scripts/dualstack_mozilla_unreachable.py`` does it, before the lab), and the values that mean on.
UNREACHABLE_OPTION = "DUALSTACK_MOZILLA_UNREACHABLE"
_ON = ("1", "true", "yes", "on")


def unreachable(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the run is one of the dispatch with Mozilla unreachable from the runner: ``DUALSTACK_MOZILLA_UNREACHABLE`` is ``1``, ``true``, ``yes`` or ``on`` (the environment of the process when ``environ`` is None). The report of
    the matrix says it, so that the two runs of the proof (a) of the closed lab are told apart; nothing in the lab changes with it."""
    return (os.environ if environ is None else environ).get(UNREACHABLE_OPTION, "").strip().lower() in _ON


def hosts() -> Tuple[str, ...]:
    """The two names the lab answers for Mozilla, sorted."""
    return tuple(sorted({record.settings_host(), record.x5u_host()}))


def _timestamps() -> Dict[str, int]:
    pin = record.pinned()["collections"]
    return {collection: int(pin[collection]["timestamp"]) for collection in record.COLLECTIONS}


def _number(text: Optional[str]) -> int:
    """The number of a ``_since`` (the server of Remote Settings writes and reads it quoted, ``"123"``); 0 when there is none or it is not a number."""
    try:
        return int((text or "").strip('"'))
    except ValueError:
        return 0


def _headers(content_type: str, body: bytes, now: float, max_age: int = 0) -> List[Tuple[str, str]]:
    return [("Content-Type", content_type), ("Content-Length", str(len(body))), ("Date", email.utils.formatdate(now, usegmt=True)),
            ("Cache-Control", ("max-age=%d" % max_age) if max_age else "private, no-store"), ("Connection", "close")]


def _json(status: int, value: object, now: float, max_age: int = 0) -> Response:
    body = json.dumps(value, separators=(",", ":")).encode("utf-8")
    return status, _headers(JSON_TYPE, body, now, max_age), body


def not_found(now: float) -> Response:
    return _json(404, NOT_FOUND, now)


def changes(query: Dict[str, List[str]], now: float) -> Response:
    """The list of the collections of the record the browser does not have yet (``changes`` of the monitor)."""
    bucket, wanted = query.get("bucket", [None])[0], query.get("collection", [None])[0]
    since = _number(query.get("_since", [None])[0])
    stamps = _timestamps()
    entries = [{"id": str(uuid.uuid5(_NAMESPACE, collection)), "last_modified": stamp, "bucket": "main", "collection": collection, "host": record.settings_host()}
               for collection, stamp in stamps.items() if stamp > since and bucket in (None, "main") and wanted in (None, collection)]
    entries.sort(key=lambda e: -e["last_modified"])
    newest = max(stamps.values())
    return _json(200, {"timestamp": newest, "metadata": {"bucket": "monitor"}, "changes": entries}, now, 60)


def changeset(collection: str, query: Dict[str, List[str]], now: float) -> Response:
    """The pinned changeset of ``collection``: the whole body as it was read when the browser has nothing, the records after ``_since`` when it has some."""
    raw = record.changeset_bytes(collection)
    stamp = _timestamps()[collection]
    since = _number(query.get("_since", [None])[0])
    if since <= 0:
        return 200, _headers(JSON_TYPE, raw, now, 3600), raw
    body = json.loads(raw)
    body["changes"] = [change for change in body["changes"] if change.get("last_modified", 0) > since]
    return _json(200, body, now, 3600)


def chain(now: float) -> Response:
    body = record.chain_bytes()
    return 200, _headers(CHAIN_TYPE, body, now, 86400), body


def answer(method: str, host: str, target: str, now: float) -> Response:
    """The response to ``method`` ``target`` asked of ``host`` (the ``Host`` header, with or without a port) at the time ``now``; only the names of ``hosts()`` have an answer other than 404."""
    name = host.rsplit(":", 1)[0].lower() if not host.startswith("[") else host.lower()
    if method != "GET":
        _status, headers, body = not_found(now)
        return 405, headers, body
    parts = urlsplit(target)
    query = parse_qs(parts.query)
    if name == record.settings_host():
        if parts.path in CHANGES_PATHS:
            return changes(query, now)
        for collection in record.COLLECTIONS:
            if parts.path in [record.server_path(collection, version) for version in record.API_VERSIONS]:
                return changeset(collection, query, now)
    if name == record.x5u_host() and parts.path == record.x5u_path():
        return chain(now)
    return not_found(now)
