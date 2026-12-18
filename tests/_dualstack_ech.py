"""What a site of the dual-stack lab can tell of the ECH in the ClientHello a browser sends: real ECH, ECH GREASE or none (no browser; the config and the reader use the standard library only).

* THE CONFIG (:func:`ech_config_list`): an ECHConfigList (draft-ietf-tls-esni, version 0xfe0d) that is the same bytes in every run: KEM DHKEM(X25519, HKDF-SHA256) 0x0020, KDF HKDF-SHA256 0x0001, AEAD AES-128-GCM
  0x0001, ``CONFIG_ID``, ``PUBLIC_NAME``, ``maximum_name_length`` 0 and no extension. The layout is the one NSS decodes (``security/nss/lib/ssl/tls13ech.c``: ``tls13_DecodeEchConfigs`` 354-420 reads the list as a ``uint16`` length and then, for each config, ``uint16`` version
  (0xfe0d, ``TLS13_ECH_VERSION`` of ``tls13ech.h:24``, tested at 402) and ``uint16`` length; ``tls13_DecodeEchConfigContents`` 167-330 reads ``config_id`` (1 byte, 183-190), ``kem_id`` (2, 192-197), ``public_key``
  (``uint16`` length, 199-207), ``cipher_suites`` (``uint16`` length, a multiple of 4: KDF then AEAD, 2 + 2, 209-245), ``maximum_name_length`` (1, 247-252), ``public_name`` (``uint8`` length, 1 to 255, letters digits and
  hyphens, never an IP address, 254-275) and the extensions (``uint16`` length; each a type and a ``uint16``-length value, a type with its top bit set is mandatory and makes the client ignore the config, 276-317), and the
  config must end there (319)).
* THE RECORD PARAMETER (:func:`ech_param_value`, :func:`ech_param_text`): the value of the SvcParam ``ech`` (key 5, RFC 9460 section 14.3.2 and draft-ietf-tls-svcb-ech) is the whole ECHConfigList; its presentation form is base64.
* THE READER (:func:`parse_client_hello`): a pure function on the first TLS record of a connection; ``ech_kind`` says what the site can tell: ``none`` (no extension 0xfe0d), ``real`` (the config id is the one the lab
  published and the server name of the outer hello is its ``PUBLIC_NAME``), ``grease`` (any other ECH extension: a client that GREASEs sends a random config id and the real server name).
* THE RECORDER (:class:`ClientHelloRecorder`): a TCP server of the lab (``_dualstack_services._TcpService``: the connections go to workers that were running before the first one) that reads the first TLS record of
  each connection, up to ``RECORD_LIMIT`` bytes, records what the reader says with the address and port the connection arrived at, and closes it without a word. It is the "site" of a ClientHello read, not a TLS server.

``ECH_PRIVATE_KEY`` is a constant of the LAB: the server side of a real ECH is never played here (the recorder does not decrypt), the key is in the module only so that the public key of the config is a fixed, checkable
value. It protects nothing, it is published with the code, and no real site is ever given a config made from it.
"""
from __future__ import annotations

import base64
import ipaddress
import socket
import struct
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_services as services  # noqa: E402
from _servers import LISTEN_QUEUE  # noqa: E402

# ---------------------------------------------------------------------------------------------------------------------------------------------- the config

#: The version of the config, ``TLS13_ECH_VERSION`` of NSS (draft-ietf-tls-esni, ECHConfig.version); also the type of the TLS extension that carries ECH in a ClientHello.
ECH_VERSION = 0xFE0D
EXT_ECH = 0xFE0D
EXT_SNI = 0
EXT_ALPN = 16
#: The SvcParamKey of ``ech`` (RFC 9460 section 14.3.2).
SVC_PARAM_ECH = 5
KEM_X25519 = 0x0020
KDF_HKDF_SHA256 = 0x0001
AEAD_AES_128_GCM = 0x0001
#: The lab's own values: a config id that a client that GREASEs chooses by chance only once in 256 (and then the server name tells them apart), and a public name that is a name of the lab's ``.test`` zone.
CONFIG_ID = 0x5A
PUBLIC_NAME = "ech-public.test"
MAXIMUM_NAME_LENGTH = 0
#: A key of the LAB, fixed so that every run publishes the same bytes: the sha256 of the text "invisible dual-stack lab, ECH key of the lab" (X25519, the private key is any 32 bytes). Only for the lab, see the docstring.
ECH_PRIVATE_KEY = bytes.fromhex("342087a0a60f1086d4ed91da2c89dd7abf119bcc2cf834a4c39a3b6207542506")
#: The X25519 public key of ``ECH_PRIVATE_KEY`` (RFC 7748 scalar multiplication of the base point); a test derives it again with ``cryptography``.
ECH_PUBLIC_KEY = bytes.fromhex("84aacb56a93aa8453756af3c907b885ed9d0db8c27f27eba8d926ddb2ed1e76e")


def _vector(length_bytes: int, body: bytes) -> bytes:
    return len(body).to_bytes(length_bytes, "big") + body


def ech_config() -> bytes:
    """The one ECHConfig of the lab: version, length and the ECHConfigContents (the order NSS reads, see the docstring of the module)."""
    contents = (
        bytes([CONFIG_ID])                                                      # config_id
        + struct.pack(">H", KEM_X25519)                                         # kem_id
        + _vector(2, ECH_PUBLIC_KEY)                                            # public_key
        + _vector(2, struct.pack(">HH", KDF_HKDF_SHA256, AEAD_AES_128_GCM))     # cipher_suites
        + bytes([MAXIMUM_NAME_LENGTH])                                          # maximum_name_length
        + _vector(1, PUBLIC_NAME.encode("ascii"))                               # public_name
        + _vector(2, b"")                                                       # extensions: none
    )
    return struct.pack(">H", ECH_VERSION) + _vector(2, contents)


def ech_config_list() -> bytes:
    """The ECHConfigList: a ``uint16`` length and the configs (here one)."""
    return _vector(2, ech_config())


def ech_param_value() -> bytes:
    """The value of the SvcParam ``ech`` (key 5): the ECHConfigList as it is."""
    return ech_config_list()


def ech_param_text() -> str:
    """The presentation form of the SvcParam ``ech``: the base64 (RFC 4648 section 4, padded) of the list; what ``ech=`` of a record of the lab is given."""
    return base64.b64encode(ech_param_value()).decode("ascii")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the reader

class _Reader:
    """A cursor over bytes that raises ValueError, naming what it was reading, when the data ends early."""

    def __init__(self, data: bytes, what: str) -> None:
        self.data, self.at, self.what = data, 0, what

    def take(self, size: int, field: str) -> bytes:
        if self.at + size > len(self.data):
            raise ValueError("%s: %s needs %d byte(s) at offset %d and the data has %d" % (self.what, field, size, self.at, len(self.data)))
        out = self.data[self.at:self.at + size]
        self.at += size
        return out

    def number(self, size: int, field: str) -> int:
        return int.from_bytes(self.take(size, field), "big")

    def vector(self, length_bytes: int, field: str) -> bytes:
        return self.take(self.number(length_bytes, field + " length"), field)

    def remaining(self) -> int:
        return len(self.data) - self.at


def _ech_extension(body: bytes) -> Dict[str, Any]:
    """The ECHClientHello of an extension 0xfe0d: ``type`` 0 (outer: kdf, aead, config id, the length of ``enc`` and of the payload) or 1 (inner: nothing else)."""
    reader = _Reader(body, "ECH extension")
    kind = reader.number(1, "type")
    if kind == 1:
        return {"type": 1, "kdf": None, "aead": None, "config_id": None, "enc_len": None, "payload_len": None}
    if kind != 0:
        raise ValueError("ECH extension: type %d is neither outer (0) nor inner (1)" % kind)
    kdf, aead = reader.number(2, "kdf_id"), reader.number(2, "aead_id")
    config_id = reader.number(1, "config_id")
    enc = reader.vector(2, "enc")
    payload = reader.vector(2, "payload")
    return {"type": 0, "kdf": kdf, "aead": aead, "config_id": config_id, "enc_len": len(enc), "payload_len": len(payload)}


def parse_client_hello(data: bytes) -> Dict[str, Any]:
    """What the first TLS record of a connection says of its ClientHello: ``sni`` (str or None), ``alpn`` (list of str), ``ech`` (None, or ``type``, ``kdf``, ``aead``, ``config_id``, ``enc_len``, ``payload_len``) and
    ``ech_kind`` (``none``, ``grease`` or ``real``, see the module). ValueError, naming the field, when the bytes are not a whole ClientHello in one record."""
    record = _Reader(data, "TLS record")
    content_type = record.number(1, "content type")
    if content_type != 22:
        raise ValueError("TLS record: content type %d is not a handshake (22)" % content_type)
    record.take(2, "record version")
    fragment = _Reader(record.vector(2, "record fragment"), "handshake")
    if fragment.number(1, "handshake type") != 1:
        raise ValueError("handshake: the first message is not a ClientHello (1)")
    hello = _Reader(fragment.take(fragment.number(3, "handshake length"), "ClientHello"), "ClientHello")
    hello.take(2, "legacy_version")
    hello.take(32, "random")
    hello.vector(1, "legacy_session_id")
    hello.vector(2, "cipher_suites")
    hello.vector(1, "legacy_compression_methods")
    extensions = _Reader(hello.vector(2, "extensions"), "extensions") if hello.remaining() else _Reader(b"", "extensions")
    sni: Optional[str] = None
    alpn: List[str] = []
    ech: Optional[Dict[str, Any]] = None
    while extensions.remaining():
        kind = extensions.number(2, "extension type")
        body = extensions.vector(2, "extension %d" % kind)
        if kind == EXT_SNI:
            names = _Reader(_Reader(body, "server_name").vector(2, "server_name_list"), "server_name_list")
            while names.remaining():
                name_type = names.number(1, "name type")
                name = names.vector(2, "host name")
                if name_type == 0 and sni is None:
                    sni = name.decode("ascii")
        elif kind == EXT_ALPN:
            protocols = _Reader(_Reader(body, "alpn").vector(2, "protocol_name_list"), "protocol_name_list")
            while protocols.remaining():
                alpn.append(protocols.vector(1, "protocol name").decode("ascii"))
        elif kind == EXT_ECH:
            ech = _ech_extension(body)
    if ech is None:
        ech_kind = "none"
    elif ech["config_id"] == CONFIG_ID and sni == PUBLIC_NAME:
        ech_kind = "real"
    else:
        ech_kind = "grease"
    return {"sni": sni, "alpn": alpn, "ech": ech, "ech_kind": ech_kind}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the recorder

#: The most of a first record that is read: a ClientHello is at most one record of 2^14 bytes plus its header (RFC 8446 section 5.1).
RECORD_LIMIT = 16 * 1024
#: How long a connection may take to send its record: a bound for a client that sends nothing, never a pace.
READ_TIMEOUT = 10.0


class ClientHelloRecorder:
    """A server at ``address``:``port`` (port 0: the system's) that reads the first TLS record of every connection, records ``{"dst": (address, port), "source": (address, port), **parse_client_hello(...)}`` (or
    ``{"dst", "source", "error": text}`` when the bytes are not a ClientHello) and closes the connection. ``hellos()`` is the list so far in the order of arrival; ``wait_for(n, timeout)`` waits until it has ``n``."""

    def __init__(self, address: str, port: int = 0, record: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        self._on_record = record      # called with each record as it is made (the services of the lab write it in their log); None: kept in memory only
        self.address = str(ipaddress.ip_address(address))
        family = socket.AF_INET6 if ":" in self.address else socket.AF_INET
        listener = socket.socket(family, socket.SOCK_STREAM)
        try:
            if family == socket.AF_INET6:
                listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            if sys.platform != "win32":      # on Windows SO_REUSEADDR is "share the port": it would bind over a listener that is there
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((self.address, port))
            listener.listen(LISTEN_QUEUE)
        except BaseException:
            listener.close()
            raise
        self.port: int = listener.getsockname()[1]
        self._listener = listener
        self._condition = threading.Condition()
        self._hellos: List[Dict[str, Any]] = []
        self._failures: List[Tuple[str, BaseException]] = []
        self._service = services._TcpService("ech", listener, self._serve, lambda name, failure: self._failures.append((name, failure)))

    def _serve(self, connection: socket.socket, peer: Tuple[Any, ...], _track: Any, _token: Any) -> None:
        connection.settimeout(READ_TIMEOUT)
        data = b""
        while len(data) < RECORD_LIMIT:
            if data and data[0] != 22:
                break      # not a handshake record: the reader names it, there is nothing more to wait for
            if len(data) >= 5 and len(data) >= 5 + struct.unpack(">H", data[3:5])[0]:
                break      # the first record is whole
            try:
                chunk = connection.recv(RECORD_LIMIT - len(data))
            except socket.timeout:
                break      # the client sent no more: what came is read as it is, and the reader says what is missing
            if not chunk:
                break
            data += chunk
        where = {"dst": connection.getsockname()[:2], "source": peer[:2]}
        try:
            result: Dict[str, Any] = dict(where, **parse_client_hello(data))
        except ValueError as failure:
            result = dict(where, error=str(failure))
        with self._condition:
            self._hellos.append(result)
            self._condition.notify_all()
        if self._on_record is not None:
            self._on_record(result)

    def start(self) -> "ClientHelloRecorder":
        self._service.start()
        return self

    def stop(self) -> List[str]:
        """Closes the listener and every connection; the names of the threads that outlived the close (empty when all ended)."""
        return self._service.stop()

    def hellos(self) -> List[Dict[str, Any]]:
        with self._condition:
            return list(self._hellos)

    def failures(self) -> List[Tuple[str, BaseException]]:
        return list(self._failures)

    def wait_for(self, count: int, timeout: float) -> bool:
        """True when ``count`` connections are recorded, false when ``timeout`` seconds pass first."""
        with self._condition:
            return self._condition.wait_for(lambda: len(self._hellos) >= count, timeout)

    def __enter__(self) -> "ClientHelloRecorder":
        return self.start()

    def __exit__(self, *_exc: Any) -> None:
        self.stop()
