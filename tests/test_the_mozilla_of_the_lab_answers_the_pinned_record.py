"""The Mozilla of the dual-stack lab (``_dualstack_mozilla``, ``_dualstack_services.MozillaServer``): the two production names that Nimbus needs lead to the lab, and what they answer is the record that is pinned.

Held, without a browser:

* the two names are those of ``PINNED.json`` (the server of Remote Settings and the host of the chain), the zone gives each the two addresses of the lab's server and no other name of Mozilla is in the zone;
* the list of the collections names the two collections of the record with their timestamps, filtered by what the browser names, empty for a browser that has the newest, ; the changeset of a collection is the pinned body byte for byte for a browser that has nothing and the newer records for one that has some; the chain is the pinned PEM; any other
  path or name is the 404 of the server of Remote Settings, and a method other than GET is refused;
* over TLS with the lab's CA, at the names of the production, on both families of the lab's address, the server answers the same, records each request (family, host, path, query, status), and a client that asks for
  another name than those of its certificate refuses it.
"""
from __future__ import annotations

import json
import socket
import ssl
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_lab as lab  # noqa: E402
import _dualstack_mozilla as mozilla  # noqa: E402
import _dualstack_services as services  # noqa: E402
import _nimbus_record as record  # noqa: E402

pytestmark = pytest.mark.unit

NOW = 1797400000.0
FIRST, SECOND = record.COLLECTIONS
LOOP4, LOOP6 = services.LOOPBACK4, services.LOOPBACK6
DEAD_MAN = 30.0


def _ask(path: str, host: str = None, method: str = "GET") -> Tuple[int, Dict[str, str], bytes]:
    status, headers, body = mozilla.answer(method, host or record.settings_host(), path, NOW)
    return status, dict(headers), body


# ---------------------------------------------------------------------------------------------------------------------------------------------- the names

def test_the_two_names_are_those_of_the_pinned_record_and_the_zone_gives_them_the_address_of_the_lab():
    assert mozilla.hosts() == tuple(sorted({"firefox.settings.services.mozilla.com", "content-signature-2.cdn.mozilla.net"}))
    assert set(mozilla.hosts()) == {record.settings_host(), record.x5u_host()}
    zone = services.build_zone()
    for host in mozilla.hosts():
        assert zone[host] == {"A": [services.MOZILLA4], "AAAA": [services.MOZILLA6]}
    assert sorted(h for h in zone if h.endswith("mozilla.com") or h.endswith("mozilla.net") or h.endswith("mozilla.org")) == list(mozilla.hosts()), "no other name of Mozilla is answered by the lab"
    plan = services.default_plan()
    assert plan.mozilla == (services.MOZILLA4, services.MOZILLA6) and plan.mozilla_port == 443 == services.HTTPS_PORT
    held = {address for _family, address in services.addresses_to_hold()}
    assert {services.MOZILLA4, services.MOZILLA6} <= held, "the lab holds the addresses of its Mozilla (the server namespace on Linux, the adapter on Windows)"


# ---------------------------------------------------------------------------------------------------------------------------------------------- what they answer

def test_the_list_of_the_collections_has_the_two_of_the_record_with_their_timestamps():
    status, headers, body = _ask(mozilla.CHANGES_PATH + "?_expected=0")
    stamps = {c: record.pinned()["collections"][c]["timestamp"] for c in record.COLLECTIONS}
    value = json.loads(body)
    assert status == 200 and headers["Content-Type"].startswith("application/json")
    assert {(e["bucket"], e["collection"], e["last_modified"], e["host"]) for e in value["changes"]} == {("main", c, t, record.settings_host()) for c, t in stamps.items()}
    assert value["timestamp"] == max(stamps.values()) and value["metadata"] == {"bucket": "monitor"} and "ETag" not in headers and headers["Cache-Control"] == "max-age=60"
    assert [e["last_modified"] for e in value["changes"]] == sorted((e["last_modified"] for e in value["changes"]), reverse=True)
    assert headers["Date"].endswith("GMT") and headers["Content-Length"] == str(len(body))


def test_the_list_is_filtered_by_what_the_browser_names_and_empty_for_a_browser_that_has_the_newest():
    value = json.loads(_ask(mozilla.CHANGES_PATH + "?collection=%s&bucket=main&_expected=0" % SECOND)[2])
    assert [e["collection"] for e in value["changes"]] == [SECOND]
    assert json.loads(_ask(mozilla.CHANGES_PATH + "?collection=hijack-blocklists&bucket=main")[2])["changes"] == []
    assert json.loads(_ask(mozilla.CHANGES_PATH + "?bucket=security-state")[2])["changes"] == []
    newest = max(record.pinned()["collections"][c]["timestamp"] for c in record.COLLECTIONS)
    assert json.loads(_ask(mozilla.CHANGES_PATH + "?_expected=0&_since=%%22%d%%22" % newest)[2])["changes"] == []
    older = json.loads(_ask(mozilla.CHANGES_PATH + "?_since=%%22%d%%22" % (newest - 1))[2])["changes"]
    assert [e["last_modified"] for e in older] == [newest]


@pytest.mark.parametrize("collection", record.COLLECTIONS)
def test_the_changeset_of_a_collection_is_the_pinned_body_byte_for_byte(collection):
    status, headers, body = _ask(record.server_path(collection) + "?_expected=0")
    assert status == 200 and body == record.changeset_bytes(collection)
    assert headers["Content-Type"] == "application/json" and headers["Cache-Control"] == "max-age=3600", "the headers the production answered with"
    assert _ask(record.server_path(collection) + "?_expected=123&_since=0")[2] == body


def test_a_browser_that_has_some_of_the_record_gets_the_newer_records_and_one_that_has_all_gets_none():
    stamp = record.pinned()["collections"][FIRST]["timestamp"]
    whole = json.loads(record.changeset_bytes(FIRST))
    middle = sorted(r["last_modified"] for r in whole["changes"])[len(whole["changes"]) // 2]
    partial = json.loads(_ask(record.server_path(FIRST) + "?_since=%%22%d%%22" % middle)[2])
    assert {r["id"] for r in partial["changes"]} == {r["id"] for r in whole["changes"] if r["last_modified"] > middle}
    assert partial["timestamp"] == stamp and partial["metadata"] == whole["metadata"], "the signature of the whole collection comes with the records that are newer"
    assert json.loads(_ask(record.server_path(FIRST) + "?_since=%%22%d%%22" % stamp)[2])["changes"] == []


def test_the_chain_is_the_pinned_pem_at_the_path_of_the_signature():
    status, headers, body = _ask(record.x5u_path(), record.x5u_host())
    assert status == 200 and body == record.chain_bytes() and headers["Content-Type"] == mozilla.CHAIN_TYPE == "text/plain; charset=utf-8"
    for collection in record.COLLECTIONS:
        assert urlparse_path(record.pinned()["collections"][collection]["x5u"][0]) == record.x5u_path()


def urlparse_path(url: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(url).path


def test_any_other_path_or_name_is_the_404_of_the_server_of_remote_settings_and_a_post_is_refused():
    for host, path in ((record.settings_host(), "/v1/"), (record.settings_host(), "/v1/buckets/main/collections/hijack-blocklists/changeset"), (record.settings_host(), record.x5u_path()),
                       (record.x5u_host(), mozilla.CHANGES_PATH), ("example.org", mozilla.CHANGES_PATH), ("", "/")):
        status, headers, body = _ask(path, host)
        assert status == 404 and json.loads(body) == mozilla.NOT_FOUND and headers["Content-Type"] == mozilla.JSON_TYPE, (host, path, status)
    assert _ask(mozilla.CHANGES_PATH, method="POST")[0] == 405
    assert _ask(mozilla.CHANGES_PATH, host=record.settings_host() + ":443")[0] == 200, "a host with its port is the same host"


def test_the_version_firefox_159_asks_is_answered_as_the_one_the_record_was_read_from():
    """Firefox 159 asks ``/v2/`` (``AppConstants.REMOTE_SETTINGS_SERVER_URLS``, toolkit/modules/AppConstants.sys.mjs:211-216; measured on the retail build: the first request is ``GET /v2/``), the record was read at ``/v1/``,
    and the production server answered the same bytes at both."""
    assert record.API_VERSIONS == ("v1", "v2") and mozilla.CHANGES_PATHS == ("/v1/buckets/monitor/collections/changes/changeset", "/v2/buckets/monitor/collections/changes/changeset")
    for collection in record.COLLECTIONS:
        assert record.server_path(collection, "v2") == "/v2/buckets/main/collections/%s/changeset" % collection
        assert _ask(record.server_path(collection, "v2") + "?_expected=0") == _ask(record.server_path(collection, "v1") + "?_expected=0")
    first, second = (_ask(path + "?_expected=0") for path in mozilla.CHANGES_PATHS)
    assert first[0] == second[0] == 200 and first[2] == second[2]


# ---------------------------------------------------------------------------------------------------------------------------------------------- over TLS

@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory):
    group = services.Services(services.loopback_plan(), tmp_path_factory.mktemp("mozilla-services"), namespace="unit")
    ports = group.start()
    try:
        yield group, ports
    finally:
        assert group.stop() == []


def _get(address: str, port: int, bundle: Path, name: str, target: str, host: str = None) -> Tuple[int, Dict[str, str], bytes]:
    context = ssl.create_default_context(cafile=str(bundle))
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as raw:
        raw.settimeout(DEAD_MAN)
        raw.connect((address, port))
        with context.wrap_socket(raw, server_hostname=name) as tls:
            tls.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % (target, host or name)).encode("ascii"))
            data = b""
            while True:
                chunk = tls.recv(65536)
                if not chunk:
                    break
                data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode("ascii").split("\r\n")
    headers = {k.lower(): v for k, v in (line.split(": ", 1) for line in lines[1:])}
    return int(lines[0].split(" ")[1]), headers, body


@pytest.mark.parametrize("address", [LOOP4, LOOP6])
def test_the_server_answers_the_pinned_record_over_tls_with_the_lab_ca_at_the_production_names(running, address):
    group, ports = running
    status, headers, body = _get(address, ports["mozilla"], group.ca_bundle, record.settings_host(), record.server_path(SECOND) + "?_expected=0")
    assert status == 200 and body == record.changeset_bytes(SECOND) and int(headers["content-length"]) == len(body)
    status, _headers, body = _get(address, ports["mozilla"], group.ca_bundle, record.x5u_host(), record.x5u_path())
    assert status == 200 and body == record.chain_bytes()


def test_the_server_records_each_request_and_a_client_that_asks_for_another_name_refuses_the_certificate(running):
    group, ports = running
    before = len(lab.read_jsonl(group.out / services.LOG_NAME))
    _get(LOOP6, ports["mozilla"], group.ca_bundle, record.settings_host(), mozilla.CHANGES_PATH + "?collection=%s&_expected=0" % FIRST)
    _get(LOOP4, ports["mozilla"], group.ca_bundle, record.settings_host(), "/v1/")
    seen: List[Dict[str, Any]] = [{k: v for k, v in r.items() if k not in ("seq", "ns", "client")} for r in lab.read_jsonl(group.out / services.LOG_NAME)[before:] if r.get("service") == "mozilla" and "status" in r]
    assert seen == [{"service": "mozilla", "family": 6, "host": record.settings_host(), "path": mozilla.CHANGES_PATH, "query": "?collection=%s&_expected=0" % FIRST, "status": 200},
                    {"service": "mozilla", "family": 4, "host": record.settings_host(), "path": "/v1/", "query": "", "status": 404}], seen
    with pytest.raises(ssl.SSLCertVerificationError):
        _get(LOOP4, ports["mozilla"], group.ca_bundle, "example.org", "/", host="example.org")
