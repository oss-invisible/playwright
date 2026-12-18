"""The ECH that a site of the dual-stack lab can read in the ClientHello of a browser (no browser, loopback only): the config the lab publishes, the value of the SvcParam ``ech``, and the reader of the first record.

* the ECHConfigList decodes field by field as NSS decodes it (``tls13ech.c`` ``tls13_DecodeEchConfigs`` and ``tls13_DecodeEchConfigContents``), is the same bytes on every call, and its public key is the X25519 key of the constant of the lab;
* the value of the SvcParam ``ech`` is that list, its text is its base64, and the key is 5;
* the reader reads the ClientHello that the ``ssl`` module of Python sends (no ECH: ``none``), and an ECH outer built byte by byte, ``real`` (the published config id and the public name as server name) and ``grease`` (another
  config id, or the real server name);
* a first record that is no ClientHello is an error that names the field, and the recorder serves each connection on a thread that was running before it connected, records the address and port it arrived at, and leaves no thread.
"""
from __future__ import annotations

import base64
import ipaddress
import socket
import ssl
import struct
import threading
from typing import List

import pytest

import _dualstack_ech as ech

pytestmark = pytest.mark.unit

#: A wait that has not finished in this many seconds is stuck, not slow: a bound for a failure message, never a pace.
DEAD_MAN = 30.0
LOOPBACK = "127.0.0.1"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the config

def _decode_list(data: bytes) -> dict:
    """The ECHConfigList of ``data`` read as NSS reads it, field by field, with the checks that NSS makes (one config of the version 0xfe0d that ends where its length says)."""
    (total,) = struct.unpack(">H", data[:2])
    assert total == len(data) - 2, "the list length is the rest of the bytes (tls13_DecodeEchConfigs: a list with bytes after its length is SEC_ERROR_BAD_DATA)"
    version, length = struct.unpack(">HH", data[2:6])
    assert version == 0xFE0D and length == total - 4, "one config, version 0xfe0d (TLS13_ECH_VERSION), and its length is the rest of the list"
    body, at = data[6:], 0
    config_id = body[at]
    at += 1
    kem_id, key_length = struct.unpack(">HH", body[at:at + 4])
    at += 4
    public_key = body[at:at + key_length]
    at += key_length
    (suites_length,) = struct.unpack(">H", body[at:at + 2])
    at += 2
    assert suites_length % 4 == 0 and suites_length >= 4, "cipher_suites<4..2^16-4> in pairs of kdf and aead"
    suites = [struct.unpack(">HH", body[at + i:at + i + 4]) for i in range(0, suites_length, 4)]
    at += suites_length
    maximum_name_length = body[at]
    at += 1
    name_length = body[at]
    at += 1
    public_name = body[at:at + name_length].decode("ascii")
    at += name_length
    (extensions_length,) = struct.unpack(">H", body[at:at + 2])
    at += 2
    extensions = body[at:at + extensions_length]
    at += extensions_length
    assert at == len(body), "the config ends with its extensions (tls13ech.c:319 refuses bytes left over)"
    return {"config_id": config_id, "kem_id": kem_id, "public_key": public_key, "suites": suites, "maximum_name_length": maximum_name_length, "public_name": public_name, "extensions": extensions}


def test_the_ech_config_list_decodes_field_by_field():
    decoded = _decode_list(ech.ech_config_list())
    assert decoded == {"config_id": ech.CONFIG_ID, "kem_id": 0x0020, "public_key": ech.ECH_PUBLIC_KEY, "suites": [(0x0001, 0x0001)], "maximum_name_length": 0,
                       "public_name": ech.PUBLIC_NAME, "extensions": b""}, decoded
    assert len(ech.ECH_PUBLIC_KEY) == 32, "an X25519 public key is 32 bytes"
    name = decoded["public_name"]
    assert name and all(c.isalnum() or c in "-." for c in name), "the public name is letters, digits and hyphens (tls13_IsLDH)"
    with pytest.raises(ValueError):
        ipaddress.ip_address(name)      # and is not an IP address (tls13_IsIp)


def test_the_ech_config_list_is_the_same_bytes_every_time():
    assert ech.ech_config_list() == ech.ech_config_list() == ech.ech_param_value()
    assert ech.ech_config_list().hex() == ech.ech_config_list().hex()
    whole = ech.ech_config_list()
    assert whole[:6] == struct.pack(">HHH", len(whole) - 2, 0xFE0D, len(whole) - 6) and len(whole) == 6 + 1 + 2 + 2 + 32 + 2 + 4 + 1 + 1 + len(ech.PUBLIC_NAME) + 2


def test_the_public_key_of_the_config_is_the_x25519_key_of_the_private_key_of_the_lab():
    x25519 = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.x25519")
    from cryptography.hazmat.primitives import serialization
    key = x25519.X25519PrivateKey.from_private_bytes(ech.ECH_PRIVATE_KEY)
    assert key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw) == ech.ECH_PUBLIC_KEY


def test_the_ech_param_is_the_list_and_its_text_is_its_base64():
    assert ech.SVC_PARAM_ECH == 5
    assert ech.ech_param_value() == ech.ech_config_list()
    text = ech.ech_param_text()
    assert base64.b64decode(text, validate=True) == ech.ech_param_value() and text.endswith("=") == (len(ech.ech_param_value()) % 3 != 0)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the reader

def _client_hello(sni: str, alpn: List[str], ech_extension: bytes = b"") -> bytes:
    """A TLS 1.3 ClientHello in one record, built byte by byte: the server name, the ALPN list and, when given, the extension 0xfe0d with this body."""
    def extension(kind: int, body: bytes) -> bytes:
        return struct.pack(">HH", kind, len(body)) + body

    name = sni.encode("ascii")
    server_name = struct.pack(">HBH", len(name) + 3, 0, len(name)) + name
    protocols = b"".join(bytes([len(p)]) + p.encode("ascii") for p in alpn)
    extensions = extension(0, server_name) + extension(16, struct.pack(">H", len(protocols)) + protocols) + extension(43, b"\x02\x03\x04")
    if ech_extension:
        extensions += extension(ech.EXT_ECH, ech_extension)
    body = (b"\x03\x03" + bytes(range(32)) + b"\x00" + struct.pack(">H", 2) + b"\x13\x01" + b"\x01\x00" + struct.pack(">H", len(extensions)) + extensions)
    handshake = b"\x01" + len(body).to_bytes(3, "big") + body
    return b"\x16\x03\x01" + struct.pack(">H", len(handshake)) + handshake


def _outer(config_id: int, enc: int = 32, payload: int = 144) -> bytes:
    """The body of an ECHClientHello of type outer: kdf HKDF-SHA256, aead AES-128-GCM, the config id, ``enc`` and the payload of the given lengths."""
    return b"\x00" + struct.pack(">HHB", 1, 1, config_id) + struct.pack(">H", enc) + bytes(enc) + struct.pack(">H", payload) + bytes(payload)


def test_the_reader_reads_the_hello_with_no_ech_that_python_sends():
    with ech.ClientHelloRecorder(LOOPBACK) as recorder:
        context = ssl.create_default_context()
        context.set_alpn_protocols(["h2", "http/1.1"])
        with pytest.raises((ssl.SSLError, OSError)):      # the recorder closes without a word: the handshake cannot end
            with socket.create_connection((LOOPBACK, recorder.port), timeout=DEAD_MAN) as raw:
                context.wrap_socket(raw, server_hostname="site.test").close()
        assert recorder.wait_for(1, DEAD_MAN), "no hello was recorded in %.0f s" % DEAD_MAN
        (hello,) = recorder.hellos()
    assert (hello["sni"], hello["alpn"], hello["ech"], hello["ech_kind"]) == ("site.test", ["h2", "http/1.1"], None, "none"), hello
    assert hello["dst"] == (LOOPBACK, recorder.port) and hello["source"][0] == LOOPBACK, "the record says where the connection arrived: %s" % hello


def test_an_ech_outer_of_the_published_config_to_the_public_name_is_real():
    hello = ech.parse_client_hello(_client_hello(ech.PUBLIC_NAME, ["h2", "http/1.1"], _outer(ech.CONFIG_ID)))
    assert hello == {"sni": ech.PUBLIC_NAME, "alpn": ["h2", "http/1.1"], "ech_kind": "real",
                     "ech": {"type": 0, "kdf": 1, "aead": 1, "config_id": ech.CONFIG_ID, "enc_len": 32, "payload_len": 144}}, hello


@pytest.mark.parametrize("sni, config_id, why", [
    ("site.test", ech.CONFIG_ID, "the config id of the lab but the real server name: nothing was encrypted for the public name"),
    (ech.PUBLIC_NAME, ech.CONFIG_ID ^ 0xFF, "the public name but another config id"),
    ("site.test", 0x07, "a random config id and the real server name: what GREASE sends"),
])
def test_an_ech_outer_that_is_not_the_published_config_to_its_public_name_is_grease(sni, config_id, why):
    hello = ech.parse_client_hello(_client_hello(sni, ["h2"], _outer(config_id, enc=32, payload=240)))
    assert hello["ech_kind"] == "grease", why
    assert hello["ech"] == {"type": 0, "kdf": 1, "aead": 1, "config_id": config_id, "enc_len": 32, "payload_len": 240}, hello


def test_the_recorder_reads_a_hand_built_hello_that_arrives_in_pieces():
    data = _client_hello(ech.PUBLIC_NAME, ["h2"], _outer(ech.CONFIG_ID))
    with ech.ClientHelloRecorder(LOOPBACK) as recorder:
        with socket.create_connection((LOOPBACK, recorder.port), timeout=DEAD_MAN) as client:
            client.sendall(data[:7])
            client.sendall(data[7:])
            assert recorder.wait_for(1, DEAD_MAN), "no hello was recorded in %.0f s" % DEAD_MAN
        (hello,) = recorder.hellos()
    assert hello["ech_kind"] == "real" and hello["sni"] == ech.PUBLIC_NAME and "error" not in hello, hello


@pytest.mark.parametrize("data, field", [
    (b"GET / HTTP/1.1\r\n\r\n", "content type"),
    (_client_hello("site.test", ["h2"])[:20], "record fragment"),
    (b"\x16\x03\x01\x00\x04\x02\x00\x00\x00", "first message is not a ClientHello"),
])
def test_a_first_record_that_is_no_client_hello_is_an_error_that_names_the_field(data, field):
    with pytest.raises(ValueError, match=field):
        ech.parse_client_hello(data)


def test_the_recorder_records_an_error_for_bytes_that_are_no_hello():
    with ech.ClientHelloRecorder(LOOPBACK) as recorder:
        with socket.create_connection((LOOPBACK, recorder.port), timeout=DEAD_MAN) as client:
            client.sendall(b"GET / HTTP/1.1\r\n\r\n")
            assert recorder.wait_for(1, DEAD_MAN)
        (hello,) = recorder.hellos()
    assert "content type" in hello["error"] and hello["dst"] == (LOOPBACK, recorder.port), hello


def test_a_connection_of_the_recorder_is_served_by_a_thread_that_lived_before_it_and_no_thread_outlives_it():
    seen: List[threading.Thread] = []
    recorder = ech.ClientHelloRecorder(LOOPBACK)
    original = recorder._serve

    def serve(*args):
        seen.append(threading.current_thread())
        return original(*args)

    recorder._service._handle = serve
    recorder.start()
    try:
        before = set(threading.enumerate())
        with socket.create_connection((LOOPBACK, recorder.port), timeout=DEAD_MAN) as client:
            client.sendall(_client_hello("site.test", ["h2"]))
            assert recorder.wait_for(1, DEAD_MAN)
        assert seen and seen[0] in before, "the connection was served by %r, born after the client was about to connect" % (seen[:1],)
    finally:
        survivors = recorder.stop()
    assert survivors == [] and recorder.failures() == [], "survivors %s, failures %s" % (survivors, recorder.failures())
