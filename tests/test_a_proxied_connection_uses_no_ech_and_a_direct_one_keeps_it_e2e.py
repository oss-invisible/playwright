"""E2E: behind a proxy ours sends no real ECH, so a site with ECH in its HTTPS record opens; a direct connection of the same browser keeps it.

What a site, or a proxy on the way, can read: the ClientHello. With the ECH configuration of an HTTPS record its server name is the outer name of the configuration and not the name of the page. A proxy that reads the
ClientHello and does not know that outer name answers the tunnel in clear text (``HTTP/1.1 403 Forbidden``), and the browser fails the page with ``SSL_ERROR_RX_RECORD_TOO_LONG``. The retail Firefox behind a proxy never
has the configuration (it resolves no name there): its ClientHello carries the name of the page and the GREASE ECH of a Firefox with no configuration.

The lab. One server (``_EchDoor``) ends every connection to the site: it reads the ClientHello before TLS, and a connection that comes from a lab proxy and carries the outer name is refused as such a proxy refuses it
(seen by the browser, the refusal of the proxy and of this server are the same bytes on the tunnel); any other is served over TLS. The HTTPS record of the name, answered by the FakeDoh, carries a well formed ECH
configuration whose key nobody holds: what the browser sends is what is read, no server decrypts.

One browser, two contexts, both behind a lab proxy of the same kind: the context of the launch leaves the name ``direct`` out of its proxy (``bypass``), the new context leaves nothing out.

* ``new context, direct name``: through the proxy of the new context; the page opens, with the name in the ClientHello;
* ``launch context, direct name``: the same name, left out of the proxy of this context, so a direct connection; the ClientHello carries the outer name, as before (the control that the record's ECH is one the browser uses);
* ``launch context, other name``: through the proxy of the launch; as the first.

The reference for the ECH extension of the proxied ClientHellos is retail Firefox 159 with no configuration (a name of the same length with no HTTPS record): the same extensions, and a GREASE ECH of the same length.
"""
from __future__ import annotations

import contextlib
import os
import socket
import ssl
import struct
import threading
from typing import Any, Dict, List
from unittest import mock

import pytest

import _proxy_lab as lab_of
import _trr_columns as shared
import _wire_capture as wc
from _doh_servers import QTYPE_HTTPS
from _dualstack_dns import encode_https
from _proxy_lab import Lab, retail_tab

pytestmark = pytest.mark.e2e

OUTER = "cover.%s" % lab_of.ZONE
ECH_EXTENSION = wc.EXTENSION_NAMES.get(0xFE0D, "ext_%d" % 0xFE0D)
BODY = b"<!doctype html><p>opened</p>"


def _ech_config_list(public_name: str) -> bytes:
    """An ``ECHConfigList`` of one configuration (version 0xfe0d): DHKEM(X25519), HKDF-SHA256, AES-128-GCM, the public key any 32 bytes."""
    key = bytes(range(1, 33))
    name = public_name.encode("ascii")
    contents = (struct.pack(">BHH", 7, 0x0020, len(key)) + key + struct.pack(">HHH", 4, 0x0001, 0x0001)
                + struct.pack(">BB", 64, len(name)) + name + struct.pack(">H", 0))
    config = struct.pack(">HH", 0xFE0D, len(contents)) + contents
    return struct.pack(">H", len(config)) + config


def _record_with_ech() -> bytes:
    ech = _ech_config_list(OUTER)
    return encode_https("1 . alpn=http/1.1") + struct.pack(">HH", 5, len(ech)) + ech     # key 5 (ech) goes after key 1 (alpn): ascending


class _EchDoor:
    """The end of every connection to the site. ``hellos`` is ``(from a proxy, ClientHello)`` in the order read."""

    def __init__(self, lab: Lab) -> None:
        self.proxies: List[Any] = []
        self.hellos: List[Any] = []
        self._tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._tls.load_cert_chain(str(lab.site_certificate[0]), str(lab.site_certificate[1]))
        self._tls.set_alpn_protocols(["http/1.1"])
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                connection, _peer = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(connection,), daemon=True).start()

    def _serve(self, connection: socket.socket) -> None:
        with contextlib.suppress(OSError, ssl.SSLError, wc.NotAClientHello), connection:
            hello = wc.parse_client_hello(wc.peek_client_hello(connection))
            proxied = any(connection.getpeername()[:2] in proxy._upstream_peers for proxy in self.proxies)
            self.hellos.append((proxied, hello))
            connection.settimeout(30)
            if proxied and hello["extensions"].get("server_name") == OUTER:
                connection.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            with self._tls.wrap_socket(connection, server_side=True) as tls:
                request = b""
                while b"\r\n\r\n" not in request:
                    data = tls.recv(4096)
                    if not data:
                        return
                    request += data
                tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(BODY), BODY))

    def close(self) -> None:
        self._listener.close()


def _visit(door: _EchDoor, page: Any, name: str) -> Dict[str, Any]:
    """The navigation to the site under ``name``: what the page reads (or the browser's error), and the ClientHellos the server read for it."""
    mark = len(door.hellos)
    try:
        page.goto("https://%s:%d/" % (name, door.port), wait_until="load", timeout=45000)
        text = page.evaluate("() => document.body.textContent")
    except Exception as exc:  # noqa: BLE001 - the reading of a failed navigation is its message
        text = "error: %s" % str(exc).splitlines()[0][:200]
    return {"text": text, "hellos": [(proxied, hello) for proxied, hello in door.hellos[mark:] if hello["extensions"].get("server_name") in (name, OUTER)]}


def _shape(hello: Dict[str, Any]) -> Any:
    """The extensions of a ClientHello without their order (NSS permutes it), and the length of the ECH one."""
    return sorted(hello["extension_order"]), hello["extension_lengths"].get(ECH_EXTENSION)


def _summary(reading: Dict[str, Any]) -> str:
    return "%s; ClientHellos (from a proxy, server name, ECH length): %s" % (
        reading["text"], [(proxied, hello["extensions"].get("server_name"), hello["extension_lengths"].get(ECH_EXTENSION)) for proxied, hello in reading["hellos"]])


@pytest.mark.parametrize("kind", ["socks5", "http"])
def test_behind_a_proxy_no_ech_is_sent_and_a_direct_connection_of_the_same_browser_keeps_it(tmp_path, kind):
    lab = Lab(tmp_path)
    door = _EchDoor(lab)
    proxies: List[Any] = []
    try:
        direct, other, plain = shared.new_name(lab), shared.new_name(lab), shared.new_name(lab)
        for name in (direct, other):
            lab.doh.records[(shared.https_question(door.port, name), QTYPE_HTTPS)] = _record_with_ech()
        shared.name_without_https_record(lab, door.port, plain)

        with retail_tab(lab, shared.RETAIL_USER_PREFS) as (evaluate, _pause, goto):
            mark = len(door.hellos)
            goto("https://%s:%d/" % (plain, door.port))
            retail = [hello for _proxied, hello in door.hellos[mark:] if hello["extensions"].get("server_name") == plain]
        assert retail and _shape(retail[0])[1], "control: retail Firefox 159 with no ECH configuration sent no GREASE ECH to the server of the lab"

        model = lab.trust_model()
        for label, udp in (("launch", None), ("context", lab_of.dsp.UDP_NONE)):
            extra = {} if udp is None else {"udp": udp}
            proxy = lab_of._start_proxy(lab, kind, "%s-%s" % (kind, label), **extra)
            proxy.serve_hosts([direct, other], ("127.0.0.1", door.port), door.port)
            proxies.append(proxy)
        door.proxies = proxies
        launch_proxy, context_proxy = proxies

        session = lab_of.EndingPlaywright(42, headless=True, humanize=False, show_cursor=False, timezone="America/New_York", locale="en-US",
                                          proxy={"server": "%s://127.0.0.1:%d" % (kind, launch_proxy.port), "bypass": direct},
                                          extra_prefs=lab.provider_prefs(), binary_path=os.environ.get("INVPW_BINARY_PATH") or None,
                                          profile_dir=lab_of.cells.copy_trust_model(model, lab_of.ours_profile(tmp_path, kind)))
        with mock.patch.dict(os.environ, {lab_of.cells.CA_BUNDLE_VARIABLE: str(lab.echo_trust())}), session as launched:
            root = launched.browser
            session._patch_new_context_defaults(root)
            launch_page = root.new_page(ignore_https_errors=True)
            context_page = root.new_context(proxy={"server": "%s://127.0.0.1:%d" % (kind, context_proxy.port)}, ignore_https_errors=True).new_page()
            readings = {
                "new context, direct name": _visit(door, context_page, direct),
                "launch context, other name": _visit(door, launch_page, other),
                "launch context, direct name": _visit(door, launch_page, direct),
            }
        listing = "\n  ".join("%s: %s" % (label, _summary(reading)) for label, reading in readings.items())

        kept = readings["launch context, direct name"]["hellos"]
        assert kept and not kept[0][0] and kept[0][1]["extensions"]["server_name"] == OUTER, (
            "a host left out of the proxy of its context is a direct connection, and its first ClientHello must carry the outer name of the ECH configuration of its record\n  %s" % listing)
        for label, name in (("new context, direct name", direct), ("launch context, other name", other)):
            reading = readings[label]
            assert reading["text"] == "opened", "%s: a site with ECH in its HTTPS record did not open behind a %s proxy\n  %s" % (label, kind, listing)
            assert all(proxied and hello["extensions"]["server_name"] == name for proxied, hello in reading["hellos"]), "%s: a ClientHello through the proxy did not carry the name of the site\n  %s" % (label, listing)
            assert _shape(reading["hellos"][0][1]) == _shape(retail[0]), (
                "%s: the ClientHello behind the proxy is not that of a Firefox with no ECH configuration: %s, retail %s\n  %s" % (label, _shape(reading["hellos"][0][1]), _shape(retail[0]), listing))
    finally:
        for proxy in proxies:
            proxy.stop()
        door.close()
        lab.close()
