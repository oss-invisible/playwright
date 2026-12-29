"""GitHub, played by this machine, for the tests of the install path.

The hosts file of the runner sends ``github.com`` and ``api.github.com`` to a server of this module on 127.0.0.1, whose certificate is signed by a root the
tests make and give to the installed product through ``SSL_CERT_FILE``. The engine served is the real release asset, taken once before the redirection (the GeoIP database is the one of the repository, _install_machine.py). A
fault decides, per request, how the server misbehaves. Nothing of the product is changed: it asks the same names it asks on a user's machine.

Only for a throwaway CI runner: it edits the machine's hosts file (and restores it). ``redirected`` refuses to run unless ``CI`` is set.
"""
from __future__ import annotations

import contextlib
import datetime
import ipaddress
import json
import os
import shutil
import ssl
import time
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from _servers import LISTEN_QUEUE

NAMES = ("github.com", "api.github.com")
HOSTS = Path(r"C:\Windows\System32\drivers\etc\hosts") if os.name == "nt" else Path("/etc/hosts")

#: What a fault returns: None serves the asset well.
GATEWAY, CUT, TRICKLE, HOLD = "504", "cut", "trickle", "hold"


class Release:
    """One release of a repository: its tag and its asset files."""

    def __init__(self, repo: str, tag: str, files: list[Path]) -> None:
        self.repo, self.tag = repo, tag
        self.files = {f.name: f for f in files}


def gh_release(repo: str, asset: str, into: Path, tag: str) -> Release:
    """Take one real asset from GitHub with ``gh`` (the runner's token), before the names are redirected. Asked up to three times: this is the lab's own
    supply, not the product under test."""
    into.mkdir(parents=True, exist_ok=True)

    def gh(*args: str) -> str:
        last = None
        for _ in range(3):
            last = subprocess.run(["gh", *args], check=False, capture_output=True, text=True, timeout=600)
            if last.returncode == 0:
                return last.stdout.strip()
        raise AssertionError("gh {} failed: {}".format(" ".join(args), last.stderr[-1000:]))

    gh("release", "download", tag, "-R", repo, "-p", asset, "-D", str(into), "--clobber")
    return Release(repo, tag, [into / asset])


def make_root(into: Path) -> tuple[Path, Path, Path]:
    """A root of this run and a server certificate for NAMES signed by it: (root.pem, server.pem, server.key)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = datetime.datetime.now(datetime.UTC)
    start, end = now - datetime.timedelta(days=1), now + datetime.timedelta(days=2)

    def build(subject, issuer, public, signer, *extensions):
        builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(public)
                   .serial_number(x509.random_serial_number()).not_valid_before(start).not_valid_after(end))
        for value, critical in extensions:
            builder = builder.add_extension(value, critical=critical)
        return builder.sign(signer, hashes.SHA256())

    def usage(**on):
        names = ("digital_signature", "content_commitment", "key_encipherment", "data_encipherment", "key_agreement", "key_cert_sign", "crl_sign",
                 "encipher_only", "decipher_only")
        return x509.KeyUsage(**{n: on.get(n, False) for n in names})

    root_key, leaf_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "install lab root")])
    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, NAMES[0])])
    root_id = x509.SubjectKeyIdentifier.from_public_key(root_key.public_key())
    root = build(root_name, root_name, root_key.public_key(), root_key,
                 (x509.BasicConstraints(ca=True, path_length=None), True), (usage(key_cert_sign=True, crl_sign=True), True), (root_id, False))
    leaf = build(leaf_name, root_name, leaf_key.public_key(), root_key,
                 (x509.BasicConstraints(ca=False, path_length=None), True), (usage(digital_signature=True), True),
                 (x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False),
                 (x509.SubjectAlternativeName([x509.DNSName(n) for n in NAMES] + [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False),
                 (x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(root_id), False))
    into.mkdir(parents=True, exist_ok=True)
    paths = into / "root.pem", into / "server.pem", into / "server.key"
    paths[0].write_bytes(root.public_bytes(serialization.Encoding.PEM))
    paths[1].write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    paths[2].write_bytes(leaf_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return paths


class FakeGitHub(ThreadingHTTPServer):
    """The routes of GitHub the product asks: the release index by tag and latest, the asset's API URL, the direct download and the latest/download redirect.

    ``fault(release, asset, route, hit)`` returns how to misbehave (route is "index", "api" or "direct"; hit counts from 1 per route and asset). ``log``
    holds (route, asset, outcome) of every request, in order (the latest/download redirect
    is ("permalink", repository, "302")).
    """

    daemon_threads = True
    request_queue_size = LISTEN_QUEUE

    def __init__(self, releases: list[Release], cert: Path, key: Path) -> None:
        self.releases = {r.repo: r for r in releases}
        self.fault = lambda release, asset, route, hit: None
        self.log: list[tuple[str, str, str]] = []
        self.hits: dict[tuple[str, str], int] = {}
        self.stopping = threading.Event()
        self.held, self.release = threading.Event(), threading.Event()     # a HOLD answer has arrived / may now be given
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", 443), _Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert), str(key))
        self.socket = context.wrap_socket(self.socket, server_side=True, do_handshake_on_connect=False)

    def reset(self, fault=None) -> None:
        with self.lock:
            self.fault = fault or (lambda release, asset, route, hit: None)
            self.log, self.hits = [], {}
        self.held.clear()
        self.release.clear()

    def handle_error(self, request, client_address) -> None:
        pass                                    # a client that gave up mid-body is what several tests are about

    def decide(self, release: Release, asset: str, route: str) -> str | None:
        with self.lock:
            hit = self.hits[route, asset] = self.hits.get((route, asset), 0) + 1
            how = self.fault(release, asset, route, hit)
            self.log.append((route, asset, how or "ok"))
        return how


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

    def log_message(self, *args) -> None:
        pass

    def do_HEAD(self) -> None:
        self.do_GET(head=True)

    def do_GET(self, head: bool = False) -> None:
        parts = self.path.split("?")[0].strip("/").split("/")
        host = (self.headers.get("Host") or "").split(":")[0]
        server: FakeGitHub = self.server
        if host == "api.github.com" and parts[0] == "repos" and len(parts) >= 5:
            release = server.releases.get("/".join(parts[1:3]))
            if release is not None and parts[3] == "releases":
                if parts[4] == "latest" or (parts[4] == "tags" and parts[5:] == [release.tag]):
                    return self._index(release, head)
                if parts[4] == "assets" and len(parts) == 6 and parts[5] in release.files:
                    return self._asset(release, parts[5], "api", head)
        elif host == "github.com" and len(parts) >= 5 and parts[2] == "releases":
            release = server.releases.get("/".join(parts[:2]))
            if release is not None:
                if parts[3:5] == ["latest", "download"] and parts[5:] and parts[5] in release.files:
                    location = f"https://github.com/{release.repo}/releases/download/{release.tag}/{parts[5]}"
                    with server.lock:            # asking which release is the latest is a question to GitHub too: a test of "asks nothing" reads it
                        server.log.append(("permalink", release.repo, "302"))
                    return self._send(302, b"", head, Location=location)
                if parts[3] == "download" and parts[4] == release.tag and parts[5:] and parts[5] in release.files:
                    return self._asset(release, parts[5], "direct", head)
        with server.lock:
            server.log.append(("unknown", f"{host} {self.path}", "404"))
        self._send(404, b"not found", head)

    def _send(self, status: int, body: bytes, head: bool, **headers) -> None:
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _index(self, release: Release, head: bool) -> None:
        if self.server.decide(release, "", "index") == GATEWAY:
            return self._send(504, b"gateway time-out", head)
        assets = [{"name": n, "url": f"https://api.github.com/repos/{release.repo}/releases/assets/{n}"} for n in release.files]
        self._send(200, json.dumps({"tag_name": release.tag, "assets": assets}).encode(), head, **{"Content-Type": "application/json"})

    def _asset(self, release: Release, name: str, route: str, head: bool) -> None:
        how = self.server.decide(release, name, route)
        if how == GATEWAY:
            return self._send(504, b"gateway time-out", head)
        path = release.files[name]
        size = path.stat().st_size
        if how == HOLD:
            self.server.held.set()
            self.server.release.wait(600)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        if head:
            return
        with open(path, "rb") as source:
            if how == TRICKLE:                  # one byte a second, for ever as far as this file goes: well inside any per-read timeout
                while not self.server.stopping.wait(1.0):
                    self.wfile.write(source.read(1))
                    self.wfile.flush()
                return
            if how == CUT:
                self.wfile.write(source.read(size // 2))
                self.close_connection = True
                return
            shutil.copyfileobj(source, self.wfile, 1 << 20)


def _named_by(hosts: bytes) -> str | None:
    """The address a hosts file gives to the first of NAMES, or None."""
    for line in hosts.splitlines():
        words = line.split(b"#")[0].split()
        if NAMES[0].encode() in words[1:]:
            return words[0].decode()
    return None


def _wait_for_the_resolver(address: str | None) -> None:
    """Block until every one of NAMES resolves to ``address``. A resolver daemon (systemd-resolved on Linux) rereads the hosts file a moment after
    it changes, and a client started before that is still answered with the previous address."""
    if address is None:
        return
    end = time.monotonic() + 30
    while any({info[4][0] for info in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)} != {address} for name in NAMES):
        assert time.monotonic() < end, f"the resolver still does not answer {address} for {NAMES}"
        time.sleep(0.2)


def _hosts_write(data: bytes) -> None:
    if os.name == "nt":
        HOSTS.write_bytes(data)
    else:
        subprocess.run(["sudo", "-n", "tee", str(HOSTS)], input=data, stdout=subprocess.DEVNULL, check=True, timeout=60)


@contextlib.contextmanager
def nobody_listens(port: int = 443, addresses=tuple(f"127.0.0.{last}" for last in range(2, 41))):
    """A loopback address where ``port`` refuses for as long as the block lasts: the address is held by a socket that is bound and never listens.

    No address is free by name: a hosted Linux runner can have a process of its own listening on 127.0.0.2:443, and a download sent there
    went through it. An address that cannot be bound is skipped, and with none left this fails and says why."""
    taken = []
    for address in addresses:
        held = socket.socket()
        try:
            held.bind((address, port))
            # Windows binds an address under a neighbour that listens on every address, and the neighbour answers there.
            socket.create_connection((address, port), timeout=30).close()
        except ConnectionRefusedError:
            pass
        except OSError as refused:
            held.close()
            taken.append(f"{address}: {refused}")
            continue
        else:
            held.close()
            taken.append(f"{address}: a neighbour answers there")
            continue
        with held:
            yield address
        return
    raise AssertionError(f"no loopback address has port {port} to hold: " + "; ".join(taken))


@contextlib.contextmanager
def redirected(address: str = "127.0.0.1"):
    """NAMES resolve to ``address`` for the whole machine inside this block, and the hosts file is put back byte for byte after it."""
    assert os.environ.get("CI"), "this edits the machine's hosts file: it runs on a throwaway CI runner only"
    before = HOSTS.read_bytes()
    lines = "".join(f"{address} {name}\n" for name in NAMES)
    # A name listed twice resolves to both addresses, and a client refused by the first walks on to the second: drop the earlier lines of these names.
    kept = b"".join(line for line in before.splitlines(keepends=True) if not set(line.split(b"#")[0].split()[1:]) & {n.encode() for n in NAMES})
    try:
        _hosts_write(lines.encode() + kept)
        _wait_for_the_resolver(address)
        yield
    finally:
        _hosts_write(before)
        _wait_for_the_resolver(_named_by(before))


@contextlib.contextmanager
def serving(releases: list[Release], cert: Path, key: Path):
    server = FakeGitHub(releases, cert, key)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.stopping.set()
        server.release.set()
        server.shutdown()
        server.server_close()
