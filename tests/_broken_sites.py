"""The table of badly behaved sites, and what our browser and a retail Firefox do on each one.

Every row is a way a server can be broken or odd (TLS, timing, the shape of the answer, redirects, what a page does at load). Every row is opened in several ways (``goto`` with each ``wait_until``, a click on a link,
``window.open``, an iframe) on three roads (direct, an HTTP proxy, a SOCKS5 proxy), by our browser and by the retail Firefox 159.0 (Marionette, headed, a profile of a user). Nothing is expected by hand: the verdict is
that both read the same thing. The reading is what the site itself can see: the requests its server received, and in the document that ends up on screen its address, the events it got and its navigation timing entry.

Each way of each row uses names of its own, so that what one leaves in the browser (HSTS, the exceptions of HTTPS-First, connections, a service worker) does not reach the next one.

Both browsers trust the lab CA the way a user who installed a root does (the files of the certificate database in the profile before the start), never with ``ignore_https_errors``. The direct road resolves the names with
``network.dns.localDomains`` and sends the sockets of ports 80 and 443 to the lab with ``network.socket.forcePort``, so the URL keeps the default port that HTTPS-First upgrades; a refused 443 is a browser of its own,
because that preference is one for the whole browser.
"""
from __future__ import annotations

import base64
import datetime
import gzip
import ipaddress
import json
import math
import os
import re
import shutil
import socket
import ssl
import struct
import sys
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import _broken_sites_parts
import _retail_reference as retail
from _doh_servers import DOH_HOST, DOH_PROVIDER_PREFS, DohGateway, FakeDoh, relay
from _dualstack_cells import CellRetailSession, copy_trust_model, prepare_trust_model_by_retail
from _http_proxy import HttpProxy
from _lab_pki import LabCa
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client
from _servers import LISTEN_QUEUE
from _session_end import EndingPlaywright
from _waits import GESTURE_NEVER_EXPIRES, wait_until

#: Seconds after which a way that never settled is read as it is and marked stuck. A guard against a hang, never a measure: both browsers are judged the same way.
GUARD_S = 90.0
#: The client's wait in every reading, the same for ours and stock: a goto that never returns ends here (seen: ``wait_until="load"`` on a page that ends in an error).
CLIENT_S = 30.0
#: How long the button stays down in every click of the three sides: Firefox connects ahead on the press, so the same gesture gives the same connection timings.
CLICK_HOLD_MS = 100
#: How long after a page arrived our side is left open for a request retail Firefox made (the icon of the tab): the reading ends when it reaches the server.
LINGER_S = 10.0
#: The client's wait for the navigation that follows ``window.print()``.
PRINT_GOTO_S = 30.0
MODES = ("goto-commit", "goto-dcl", "goto-load", "click", "open", "iframe")
#: The ways of the two pages that call ``window.print()``: during the load, or from a click; then the client goes to another page.
PRINT_WAYS = ("print", "print-timer")
#: The way of the pages that show their own button and take one press of it, with no launcher in front.
PRESS_WAYS = ("press",)
#: A reading of ``nav`` or ``requests`` that differs is taken this many times on both sides, each time on a name of its own: retail Firefox itself does not always give the same one (a race of the network stack).
REPEATS = 10
_RACY = ("nav", "requests")
#: ``nav[_SECURE]`` is ``secureConnectionStart > 0``: whether the navigation took a connection already open or opened its own. Two speculative connections of the browser
#: (the one of the hover or press on the link and the one of the navigation) race, each one independently in both browsers, so a row whose ``nav`` differs there is read
#: SHARE_READINGS times a side and the two shares are compared with Fisher's exact test: red when p < SHARE_P, in this one run. No threshold is widened by hand.
_SECURE = 6
SHARE_READINGS = 30
SHARE_P = 0.001
#: The rows that stock Playwright also walks, on the same road and on its own Firefox, in the one way named: what a client gets on a page that ends in an error, or in no document, is Playwright's behaviour, not a site reading.
#: The readings of a way that reach the client: judged against stock Playwright where stock walks the way, never against the retail browser.
_CLIENT = {"goto-load": ("api", "client"), "goto-dcl": ("api", "client"), "open": ("uri", "ready", "title", "log", "nav", "windows", "stuck"), "print": ("api",), "print-timer": ("api",)}
STOCK = {"broken-gzip": "goto-load", "dropped-midway": "goto-load", "status-204": "open", "print-at-load": "print", "print-after-load": "print-timer",
         "brotli-json": "goto-load", "long-response-body": "goto-load", "frame-under-navigating-frame": "goto-dcl",
         "stopped-navigation": "goto-load", "networkidle-nested-frame": "goto-load", "goto-over-pending-load": "goto-load"}
#: The ``wait_until`` of each goto way.
WAIT_UNTIL = {"goto-commit": "commit", "goto-dcl": "domcontentloaded", "goto-load": "load"}
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"

#: What the page records, in the dataset of its root element, which both clients read the same way from their own world.
RECORDER = """<script>(function(){
var r=document.documentElement,L=[];
function log(e){L.push(e);r.dataset.log=L.join(' ')}
window.__log=log;
document.addEventListener('readystatechange',function(){log('rs:'+document.readyState)});
document.addEventListener('DOMContentLoaded',function(){log('dcl')});
window.addEventListener('pageshow',function(e){log('pageshow:'+e.persisted)});
window.addEventListener('beforeunload',function(){log('beforeunload')});
window.addEventListener('load',function(){log('load');setTimeout(function(){
var n=performance.getEntriesByType('navigation')[0];if(!n)return;
r.dataset.nav=JSON.stringify([n.type,n.redirectCount,n.nextHopProtocol,n.responseStatus,n.encodedBodySize,n.decodedBodySize,n.secureConnectionStart>0,n.redirectStart>0,n.domInteractive>0,n.loadEventEnd>0]);r.dataset.timing=JSON.stringify([n.fetchStart,n.connectStart,n.secureConnectionStart,n.requestStart].map(Math.round))},0)});
})();</script>"""


def html(body: str = "", title: str = "final") -> bytes:
    return ("<!doctype html><meta charset=utf-8><link rel=icon href=data:,>%s<title>%s</title><p id=p>%s</p>%s" % (RECORDER, title, title, body)).encode("utf-8")


# --------------------------------------------------------------------------------------------------------------------- the server

@dataclass
class Request:
    """One request as the server received it."""

    scheme: str
    host: str
    method: str
    path: str
    headers: Dict[str, str]
    sock: Any
    stop: threading.Event
    #: Set by a behaviour that resets the connection, once it has decided to.
    dropped: bool = False

    def send(self, data: bytes) -> None:
        self.sock.sendall(data)

    def reply(self, status: int = 200, body: bytes = b"", headers: Optional[List[Tuple[str, str]]] = None, content_type: Optional[str] = "text/html", length: Optional[int] = None,
              version: str = "HTTP/1.1") -> bool:
        """An answer. True when the connection can take another request."""
        out = [("Content-Type", content_type)] if content_type else []
        out += headers or []
        keep = version == "HTTP/1.1" and length is None and self.headers.get("connection", "").lower() != "close"
        out.append(("Content-Length", str(len(body) if length is None else length)))
        out.append(("Connection", "keep-alive" if keep else "close"))
        head = "%s %d X\r\n%s\r\n" % (version, status, "".join("%s: %s\r\n" % kv for kv in out))
        self.send(head.encode("latin-1") + (b"" if self.method == "HEAD" else body))
        return keep

    def page(self, body: str = "", title: str = "final", **kw: Any) -> bool:
        return self.reply(body=html(body, title), **kw)

    def redirect(self, location: str, status: int = 302) -> bool:
        return self.reply(status, headers=[("Location", location)], content_type=None)

    def hold(self) -> bool:
        """Nothing more until the lab closes or the browser leaves."""
        self.sock.settimeout(0.5)
        while not self.stop.is_set():
            try:
                if not self.sock.recv(65536):
                    break
            except socket.timeout:
                continue
            except (OSError, ValueError):
                break
        return False


def parse_sni(hello: bytes) -> Optional[str]:
    """The server name of a ClientHello, None when the bytes do not hold one yet."""
    try:
        i = 5 + 4 + 2 + 32                                  # record header, handshake header, version, random
        i += 1 + hello[i]                                   # session id
        i += 2 + int.from_bytes(hello[i:i + 2], "big")      # cipher suites
        i += 1 + hello[i]                                   # compression methods
        end = i + 2 + int.from_bytes(hello[i:i + 2], "big")
        i += 2
        while i + 4 <= min(end, len(hello)):
            kind, size = int.from_bytes(hello[i:i + 2], "big"), int.from_bytes(hello[i + 2:i + 4], "big")
            if kind == 0:
                length = int.from_bytes(hello[i + 7:i + 9], "big")
                name = hello[i + 9:i + 9 + length]
                return name.decode("ascii") if len(name) == length else None
            i += 4 + size
    except IndexError:
        pass
    return None


def rows_of_this_part(road: str) -> List[str]:
    """The rows a leg of CI walks: ``BROKEN_SITES_PART`` is ``n/of``; without it, every row."""
    part, _, of = os.environ.get("BROKEN_SITES_PART", "1/1").partition("/")
    mine = set(_broken_sites_parts.rows(road, int(part), int(of)))
    return [name for name in ROWS if name in mine]


def labels(host: str) -> Tuple[str, str]:
    """``(way, row)`` of a name ``<way>.<row>.sites.test``."""
    parts = host.split(".")
    return (parts[0], parts[1]) if len(parts) >= 4 else ("", "")


class BrokenServers:
    """The two servers of every site (plain and TLS), one behaviour per name."""

    def __init__(self, directory: Path, rows: Dict[str, "Row"]):
        self.rows = rows
        self.stop = threading.Event()
        self.hits: List[Request] = []
        #: Every connection accepted: when, the name it asked for and how many requests it carried.
        self.accepted: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self.ca = LabCa(directory)
        other = LabCa(directory, "unknown CA")
        self.contexts: Dict[str, ssl.SSLContext] = {}
        for name, row in rows.items():
            names = ["*.%s.sites.test" % name]
            if row.cert == "wrong-name":
                pair = self.ca.leaf(name, ["other.test"], [], None)
            elif row.cert == "expired":
                pair = _expired_leaf(self.ca, directory, name, names)
            elif row.cert == "self-signed":
                pair = other.leaf(name, names, [], None)
            else:
                pair = self.ca.leaf(name, names, [], None)
            self.contexts[name] = _context(pair)
        self.launcher_context = _context(self.ca.leaf("other", ["*.%s.other.test" % name for name in rows], [], None))
        self.plain = self._listen(None)
        self.tls = self._listen("tls")

    def _listen(self, kind: Optional[str]) -> int:
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(LISTEN_QUEUE)
        server.settimeout(0.5)

        def accept() -> None:
            while not self.stop.is_set():
                try:
                    conn = server.accept()[0]
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self._serve, args=(conn, kind), daemon=True).start()
            server.close()

        threading.Thread(target=accept, daemon=True).start()
        return server.getsockname()[1]

    def _serve(self, conn: socket.socket, kind: Optional[str]) -> None:
        record: Dict[str, Any] = {"at": time.monotonic(), "tls": bool(kind), "name": "", "requests": 0}
        with self._lock:
            self.accepted.append(record)
        try:
            conn.settimeout(120)
            scheme = "http"
            if kind:
                scheme = "https"
                name = None
                for _ in range(200):
                    peeked = conn.recv(8192, socket.MSG_PEEK)
                    name = parse_sni(peeked)
                    if name or not peeked:
                        break
                    time.sleep(0.02)
                record["name"] = name or ""
                row = self.rows.get(labels(name or "")[1])
                if row is not None and row.tls == "silent":
                    self.stop.wait(GUARD_S * 2)
                    return
                if row is not None and row.tls == "reset":
                    conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH" if sys.platform == "win32" else "ii", 1, 0))
                    return
                context = self.contexts[row.name] if row is not None and (name or "").endswith(".sites.test") else self.launcher_context
                conn = context.wrap_socket(conn, server_side=True)
            buffer = b""
            while not self.stop.is_set():
                while b"\r\n\r\n" not in buffer:
                    data = conn.recv(65536)
                    if not data:
                        return
                    buffer += data
                head, _, buffer = buffer.partition(b"\r\n\r\n")
                lines = head.decode("latin-1").split("\r\n")
                method, target = lines[0].split(" ")[:2]
                headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
                size = int(headers.get("content-length", "0"))
                while len(buffer) < size:
                    data = conn.recv(65536)
                    if not data:
                        return
                    buffer += data
                buffer = buffer[size:]
                if target.startswith("http://"):
                    target = "/" + target.split("/", 3)[3]
                host = headers.get("host", "").split(":")[0]
                request = Request(scheme, host, method, target, headers, conn, self.stop)
                with self._lock:
                    self.hits.append(request)
                    record["name"] = record["name"] or host
                    record["requests"] += 1
                if not self._answer(request):
                    return
        except (OSError, ssl.SSLError, ValueError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _answer(self, request: Request) -> bool:
        if request.host.endswith(".start.test"):
            return launcher(request)
        row = self.rows.get(labels(request.host)[1])
        if row is None:
            return request.reply(404, b"no such site")
        return row.serve(request)

    def mark(self) -> int:
        """Where the next request will be: ``seen`` from here is what one browser sent."""
        with self._lock:
            return len(self.hits)

    def seen(self, host: str, since: int) -> List[List[str]]:
        """What the server of ``host`` (and of the other site of the same way and row) received, sorted: the order of parallel requests is not a reading."""
        way, row = labels(host)
        names = ("%s.%s.sites.test" % (way, row), "%s.%s.other.test" % (way, row))
        with self._lock:
            hits = [h for h in self.hits[since:] if h.host in names]
        return sorted([h.scheme, "other" if h.host.endswith("other.test") else "site", h.method, h.path, h.headers.get("upgrade-insecure-requests", ""), h.headers.get("sec-fetch-dest", ""),
                       h.headers.get("sec-fetch-mode", ""), h.headers.get("sec-fetch-user", "")] for h in hits)

    def connections(self, host: str, began: float) -> List[List[Any]]:
        """``[ms after began, tls, requests]`` of each connection for ``host`` (or with no name yet) accepted from ``began`` on."""
        with self._lock:
            return [[round((c["at"] - began) * 1000), c["tls"], c["requests"]] for c in self.accepted if c["at"] >= began and c["name"] in ("", host)]

    def dropped(self, host: str, since: int) -> bool:
        """Whether the server of ``host`` has reset a connection of a request received from ``since`` on."""
        with self._lock:
            return any(h.dropped for h in self.hits[since:] if h.host == host)

    def close(self) -> None:
        self.stop.set()


def _context(pair: Tuple[Path, Path]) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(pair[0]), str(pair[1]))
    context.set_alpn_protocols(["http/1.1"])
    return context


def _expired_leaf(ca: LabCa, directory: Path, tag: str, names: List[str]) -> Tuple[Path, Path]:
    """A leaf of the lab CA that stopped being valid yesterday."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = datetime.datetime.now(datetime.timezone.utc)
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])])).issuer_name(ca._name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=30)).not_valid_after(now - datetime.timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
            .sign(ca._key, hashes.SHA256()))
    cert_path, key_path = directory / ("%s-expired.pem" % tag), directory / ("%s-expired.key" % tag)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return cert_path, key_path


def launcher(request: Request) -> bool:
    """The page a user starts from: a link and a button for the address of the query, or an iframe of it."""
    query = request.path.partition("?")[2]
    way, _, encoded = query.partition("=")
    url = base64.urlsafe_b64decode(encoded.encode()).decode() if encoded else ""
    # __opener is the page's own answer: a comparison of window objects made by the script of a client could cross the wrappers of the client.
    body = "<script>window.__opener=function(){try{return String(window.__w.opener===window)}catch(e){return e.name}}</script>"
    body += "<a id=go href='%s'>go</a> <button id=open onclick=\"window.__w=window.open('%s')\">open</button>" % (url, url)
    if way == "iframe":
        body += "<script>addEventListener('load',function(){var f=document.createElement('iframe');f.src='%s';document.body.appendChild(f);window.__log('framed')})</script>" % url
    return request.page(body, "launcher")


# ------------------------------------------------------------------------------------------------------------------------ the rows

@dataclass
class Row:
    """One behaviour of a server. ``serve`` answers each request; ``scheme`` and ``path`` make the address that is opened; ``done`` says when the document has arrived where the server sends it."""

    name: str
    serve: Callable[[Request], bool]
    scheme: str = "https"
    path: str = "/"
    #: ``silent`` / ``reset``: what the TLS port does; ``refused``: port 443 is closed.
    tls: str = ""
    cert: str = ""
    #: The goto ways that can end (a page that never fires ``load`` has no ``goto-load``).
    modes: Tuple[str, ...] = MODES
    #: The text the log of the final document holds once it is as far as it will ever get (a page that never loads).
    mark: str = ""
    #: Looks in a row, 0.2 s apart, that must agree before the reading is taken: more where the browser asks again after a delay of its own.
    looks: int = 5
    #: The end of the address of the final document, when the server sends the browser on.
    ends: str = ""
    #: The answer never becomes a document (204, a download): settled once the server answered.
    no_document: bool = False
    #: The server resets the connection after a while: nothing is read as settled before it did.
    drops: bool = False
    #: Readings of each browser when a first one differs: fewer on a page whose reading takes long.
    readings: int = REPEATS
    #: The page the share of navigations on a connection of their own is judged on: ``SHARE_READINGS`` of each browser, whatever the first ones say.
    share: bool = False
    #: What a client reads besides the page, on the way of ``STOCK``: called with the page before the way, it returns the reading taken once the page is settled.
    client: Optional[Callable[[Any, str], Callable[[], str]]] = None


def _final(r: Request) -> bool:
    return r.page()


def _status(code: int, over: str = "https") -> Callable[[Request], bool]:
    def serve(r: Request) -> bool:
        if r.scheme == over:
            return r.page(title="error %d" % code, status=code)
        return r.page()
    return serve


def _to_http(r: Request) -> bool:
    if r.scheme == "https":
        return r.redirect("http://%s/final" % r.host) if r.path == "/" else r.page()
    return r.page()


def _back_and_forth(r: Request) -> bool:
    if r.scheme == "http" and r.path == "/":
        return r.redirect("https://%s/a" % r.host)
    if r.path == "/a":
        return r.redirect("http://%s/b" % r.host)
    if r.path == "/b" and r.scheme == "http":
        return r.redirect("https://%s/final" % r.host)
    return r.page()


def _hsts(r: Request) -> bool:
    if r.path == "/":
        return r.page("<script>addEventListener('load',function(){setTimeout(function(){location.href='http://%s/final'},100)})</script>" % r.host, "set",
                      headers=[("Strict-Transport-Security", "max-age=3600")])
    return r.page()


def _slow(r: Request) -> bool:
    time.sleep(3)
    return r.page()


def _chunked(r: Request) -> bool:
    r.send(b"HTTP/1.1 200 X\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n")
    body = html("<p>end</p>")
    step = len(body) // 5 + 1
    for i in range(0, len(body), step):
        piece = body[i:i + step]
        r.send(b"%x\r\n%s\r\n" % (len(piece), piece))
        time.sleep(0.3)
    r.send(b"0\r\n\r\n")
    return True


def _never_ends(r: Request) -> bool:
    body = html("<script>window.__log('mark')</script>" + " " * 4096)
    r.send(b"HTTP/1.1 200 X\r\nContent-Type: text/html\r\nContent-Length: %d\r\n\r\n%s" % (len(body) + 100, body))
    return r.hold()


def _drops(r: Request) -> bool:
    body = html("<script>window.__log('mark')</script>" + " " * 4096)
    r.send(b"HTTP/1.1 200 X\r\nContent-Type: text/html\r\nContent-Length: %d\r\n\r\n%s" % (len(body) + 5000, body))
    time.sleep(1)
    r.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH" if sys.platform == "win32" else "ii", 1, 0))
    r.dropped = True
    return False


def _resource(tag: str) -> Callable[[Request], bool]:
    def serve(r: Request) -> bool:
        if r.path == "/never":
            return r.hold()
        return r.page(tag + "<script>window.__log('mark')</script>")
    return serve


def _http10(r: Request) -> bool:
    return r.page(version="HTTP/1.0")


def _no_type(r: Request) -> bool:
    return r.page(content_type=None)


def _length(delta: int) -> Callable[[Request], bool]:
    def serve(r: Request) -> bool:
        body = html("<p>0123456789012345678901234567890123456789</p>")
        r.reply(body=body, length=len(body) + delta)
        return False
    return serve


def _broken_gzip(r: Request) -> bool:
    packed = gzip.compress(html("<p>x</p>" * 200), mtime=0)
    return r.reply(body=packed[:20] + b"\xff" * 40 + packed[60:], headers=[("Content-Encoding", "gzip")])


def _empty(r: Request) -> bool:
    return r.reply(body=b"")


def _no_content(r: Request) -> bool:
    return r.reply(204, content_type=None)


def _big(r: Request) -> bool:
    return r.page("<!--" + "x" * (50 * 1024 * 1024) + "--><p>end</p>")


def _many(r: Request) -> bool:
    if r.path.startswith("/r"):
        return r.reply(body=b"x", content_type="text/plain")
    return r.page("<script>var left=5000,ok=0;for(var i=0;i<5000;i++)fetch('/r?'+i).then(function(x){ok+=x.ok},function(){}).finally(function(){if(!--left){window.__log('fetched:'+ok);window.__log('mark')}})</script>")


def _loop(r: Request) -> bool:
    return r.redirect("/b" if r.path == "/a" else "/a")


def _chain(r: Request) -> bool:
    step = int(r.path[2:]) if r.path.startswith("/r") else 0
    if r.path == "/final" or step >= 25:
        return r.page()
    return r.redirect("/r%d" % (step + 1))


def _meta(r: Request) -> bool:
    return r.page() if r.path == "/final" else r.page("<meta http-equiv=refresh content='1;url=/final'>", "first")


def _js(when: str) -> Callable[[Request], bool]:
    def serve(r: Request) -> bool:
        if r.path == "/final":
            return r.page()
        jump = "location.href='/final'"
        return r.page("<script>%s</script>" % (jump if when == "now" else "addEventListener('load',function(){setTimeout(function(){%s},100)})" % jump), "first")
    return serve


def _auth(r: Request) -> bool:
    return r.page(title="401", status=401, headers=[("WWW-Authenticate", "Basic realm=\"lab\"")])


def _download(r: Request) -> bool:
    return r.reply(body=b"data", content_type="application/octet-stream", headers=[("Content-Disposition", "attachment; filename=\"a.bin\"")])


def _popup(r: Request) -> bool:
    if r.path == "/popup":
        return r.page(title="popup")
    return r.page("<script>var w=window.open('/popup');window.__log('popup:'+(w===null?'null':'window'))</script>")


def _unload(r: Request) -> bool:
    if r.path == "/final":
        return r.page()
    return r.page("<script>addEventListener('beforeunload',function(e){e.preventDefault();e.returnValue=''});addEventListener('load',function(){setTimeout(function(){location.href='/final'},100)})</script>", "first")


def _dialog(r: Request) -> bool:
    return r.page("<script>window.__log('before');alert('a');window.__log('after:'+confirm('c'));window.__log('mark')</script>")


def _frame_silent(r: Request) -> bool:
    if r.host.endswith(".other.test"):
        return r.hold()
    return r.page("<iframe src='http://%s/x'></iframe><script>window.__log('mark')</script>" % r.host.replace(".sites.test", ".other.test"))


def _worker(r: Request) -> bool:
    if r.path == "/sw.js":
        js = b"self.addEventListener('install',e=>skipWaiting());self.addEventListener('activate',e=>e.waitUntil(clients.claim()));self.addEventListener('fetch',e=>{if(e.request.url.endsWith('/final'))e.respondWith(new Response('<!doctype html><title>worker</title><script>document.documentElement.dataset.log=\"load mark\"</script>',{headers:{'Content-Type':'text/html'}}))})"
        return r.reply(body=js, content_type="application/javascript")
    if r.path == "/final":
        return r.page(title="network")
    return r.page("<script>navigator.serviceWorker.register('/sw.js').then(function(){return navigator.serviceWorker.ready}).then(function(){return new Promise(function(ok){if(navigator.serviceWorker.controller)ok();else navigator.serviceWorker.oncontrollerchange=ok})}).then(function(){location.href='/final'},function(e){window.__log('sw:'+e.name);window.__log('mark')})</script>", "first")


# A page stopped by its modal print answers no command: both print pages say what happens to them by ``sendBeacon``, and are judged at the server alone.
def _print_at_load(r: Request) -> bool:
    if r.path == "/next":
        return r.page(title="next")
    return r.page("<script>function e(n){navigator.sendBeacon('/ev/'+n)}addEventListener('beforeprint',function(){e('beforeprint')});"
                  "addEventListener('afterprint',function(){e('afterprint')});e('before');window.print();e('returned')</script>", "first")


# window.print() asks for no activation: the page calls it itself once its load is over, when a fetch of its own answers. What the page sees goes to
# the server by beacons, and a worker says whether the document answers it some time after the call (the server holds its two requests, no timer in
# the page): a modal print keeps the main thread, so no client command could ask the page.
_PRINT_AFTER_LOAD = ("<script>function e(n){navigator.sendBeacon('/ev/'+n)}"
                     "addEventListener('beforeprint',function(){e('beforeprint');e(matchMedia('print').matches?'media-print':'media-screen')});"
                     "addEventListener('afterprint',function(){e('afterprint')});addEventListener('blur',function(){e('blur')});"
                     "document.addEventListener('visibilitychange',function(){e('visibility-'+document.visibilityState)});"
                     "var w=new Worker('/worker.js');w.onmessage=function(m){if(m.data==='ping')w.postMessage('pong')};"
                     "addEventListener('load',function(){fetch('/go').then(function(){w.postMessage('calling');e('before');window.print();e('returned')})})</script>")
_PRINT_WORKER = (b"var answered=false;function held(){return fetch('/held')}onmessage=function(m){if(m.data==='pong'){answered=true}else{"
                 b"held().then(function(){postMessage('ping');return held()}).then(function(){return fetch(answered?'/ev/running':'/ev/stopped')})}}")
#: How long the lab holds each of the worker's two requests, in seconds.
_HELD_S = 1.0


def _print_after_load(r: Request) -> bool:
    if r.path == "/worker.js":
        return r.reply(body=_PRINT_WORKER, content_type="application/javascript")
    if r.path == "/held":
        r.stop.wait(_HELD_S)
    return r.page(_PRINT_AFTER_LOAD, "first")


def _css_late(r: Request) -> bool:
    if r.path == "/s.css":
        r.stop.wait(1.0)
        return r.reply(body=b"#p{display:block;width:123px}", content_type="text/css")
    return r.page("<link rel=stylesheet href=/s.css><script>window.__log('w:'+document.getElementById('p').offsetWidth)</script>")


def _brotli_stored(data: bytes) -> bytes:
    """A Brotli stream of one uncompressed block, for at most 256 bytes."""
    return bytes((0x0B, len(data) - 1, 0x80)) + data + bytes((0x03,))


def _brotli_json(r: Request) -> bool:
    if r.path == "/j":
        return r.reply(body=_brotli_stored(b'{"a":"b"}'), content_type="application/json", headers=[("Content-Encoding", "br")])
    return r.page("<script>fetch('/j').then(function(x){return x.json()}).then(function(j){window.__log('json:'+j.a);window.__log('mark')},"
                  "function(e){window.__log(e.name);window.__log('mark')})</script>")


#: Longer than the ten seconds after which an operation on a long answer was once given up.
_LONG_S = 15


def _long_body(r: Request) -> bool:
    if r.path == "/long":
        r.send(b"HTTP/1.1 200 X\r\nContent-Type: text/plain\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % _LONG_S)
        for _ in range(_LONG_S):
            r.stop.wait(1.0)
            r.send(b"x")
        return False
    return r.page("<script>fetch('/long').then(function(x){return x.text()}).then(function(t){window.__log('got:'+t.length);window.__log('mark')})</script>")


def _frame_under_navigating(r: Request) -> bool:
    if r.path == "/inner":
        return r.page("<script>parent.parent.__log('mark')</script>", "inner")
    if r.path == "/outer":
        # The answer of the outer frame never ends: its document is still navigating while the frame under it has loaded.
        head = b"<!doctype html><title>outer</title><iframe src=/inner></iframe>" + b" " * 4096
        r.send(b"HTTP/1.1 200 X\r\nContent-Type: text/html\r\nConnection: close\r\n\r\n" + head)
        return r.hold()
    return r.page("<iframe src=/outer></iframe>")


def _popup_bar(r: Request) -> bool:
    if r.path == "/popup":
        return r.page(title="popup")
    # The bar of a blocked popup takes height from the page: the button comes with that resize, and its click says where in the button it fell.
    # The popup is asked for when a fetch after the load answers, with no gesture and no timer.
    return r.page("<script>addEventListener('resize',function(){var b=document.createElement('button');b.id='t';b.textContent='t';"
                  "b.style.cssText='position:fixed;left:0;bottom:0;width:200px;height:20px';b.onclick=function(e){var r=b.getBoundingClientRect();"
                  "window.__log('at:'+Math.round(e.clientX-r.left)+','+Math.round(e.clientY-r.top));window.__log('mark')};document.body.appendChild(b)},{once:true});"
                  "addEventListener('load',function(){fetch('/go').then(function(){window.open('/popup')})})</script>")


def _four_popups(r: Request) -> bool:
    if r.path.startswith("/popup"):
        return r.page("<script>addEventListener('load',function(){opener.postMessage('up','*')})</script>", "popup")
    return r.page("<button id=t>t</button><script>var w=[],up=0;addEventListener('message',function(){if(++up<w.filter(Boolean).length)return;"
                  "w.forEach(function(x){window.__log(x?[x.innerWidth,x.innerHeight,x.screenX,x.screenY].join('x'):'null')});window.__log('mark')});"
                  "document.getElementById('t').onclick=function(){w=[1,2,3,4].map(function(n){return window.open('/popup'+n,'_blank','left=100,top=100,width=300,height=200')})}</script>")


#: Set when the navigation that is stopped has reached the server, one for each host.
_REACHED: Dict[str, threading.Event] = {}


def _stopped_navigation(r: Request) -> bool:
    reached = _REACHED.setdefault(r.host, threading.Event())
    if r.path == "/held-nav":
        reached.set()
        return r.hold()
    if r.path == "/reached":
        reached.wait(GUARD_S)
        return r.page()
    # Retail and ours open the same name one after the other: each load of the page starts with the navigation not arrived.
    reached.clear()
    return r.page("<script>addEventListener('load',function(){location.href='/held-nav';fetch('/reached').then(function(){window.stop();window.__log('mark')})})</script>")


def _nested_late(r: Request) -> bool:
    if r.path == "/a":
        return r.page("<script>fetch('/quiet').then(function(){var f=document.createElement('iframe');f.src='/b';document.body.appendChild(f)})</script>", "a")
    if r.path == "/b":
        return r.page("<img src=/slow>", "b")
    if r.path == "/slow":
        r.stop.wait(1.0)
        return r.reply(body=b"", content_type="image/png")
    if r.path == "/quiet":
        # The server holds the answer: the frame below comes after a quiet time, with no timer in the page.
        r.stop.wait(0.3)
        return r.page()
    return r.page("<script>addEventListener('load',function(){fetch('/quiet').then(function(){var f=document.createElement('iframe');f.src='/a';document.body.appendChild(f);window.__log('mark')})})</script>")


def _pending_load(r: Request) -> bool:
    if r.path.startswith("/slow"):
        r.stop.wait(2.0 if r.path == "/slow1" else 4.0)
        return r.reply(body=b"", content_type="image/png")
    if r.path in ("/one", "/two"):
        return r.page("<img src=/slow%d>" % (1 if r.path == "/one" else 2), r.path[1:])
    return r.page()


def _said(call: Callable[[], Any]) -> str:
    try:
        return str(call())
    except Exception as error:      # noqa: BLE001 - what the client raised is the reading
        return " ".join(_outcome([_first_line(error)]))


def _reads_response(path: str, of: Callable[[Any], Any]) -> Callable[[Any, str], Callable[[], str]]:
    def watch(page: Any, url: str) -> Callable[[], str]:
        got: List[Any] = []
        page.on("response", lambda one: got.append(one) if one.url.endswith(path) else None)
        return lambda: _said(lambda: of(got[0]))
    return watch


def _reads_frames(page: Any, url: str) -> Callable[[], str]:
    return lambda: _said(lambda: [frame.wait_for_function("() => document.title", timeout=CLIENT_S * 1000).json_value() for frame in page.frames[1:]])


def _reads_events(page: Any, url: str) -> Callable[[], str]:
    seen: List[str] = []
    for name in ("request", "requestfinished", "requestfailed"):
        page.on(name, lambda one, name=name: seen.append("%s %s" % (name, one.url.rpartition("/")[2])) if one.url.endswith("held-nav") else None)
    page.on("framenavigated", lambda frame: seen.append("framenavigated %s" % frame.url.rpartition("/")[2]))
    return lambda: str(seen)


def _reads_networkidle(page: Any, url: str) -> Callable[[], str]:
    return lambda: _said(lambda: (page.goto(url, wait_until="networkidle", timeout=CLIENT_S * 1000), [frame.url.rpartition("/")[2] for frame in page.frames])[1])


def _reads_goto_over_load(page: Any, url: str) -> Callable[[], str]:
    def read() -> str:
        page.goto(url + "one", wait_until="commit", timeout=CLIENT_S * 1000)
        page.goto(url + "two", wait_until="load", timeout=CLIENT_S * 1000)
        return "%s %s" % (page.url.rpartition("/")[2], page.evaluate("document.readyState"))
    return lambda: _said(read)


_NO_LOAD = ("goto-commit", "goto-dcl", "click", "open", "iframe")
_NO_DCL = ("goto-commit", "click", "open", "iframe")
_TOP = ("goto-commit", "goto-dcl", "goto-load", "click", "open")

ROWS: Dict[str, Row] = {row.name: row for row in (
    Row("control", _final),
    # A light page, two ways: the race of the two speculative connections (``secureConnectionStart > 0``) is read here and nowhere else.
    # F231: ours opens the secure connection ahead in more readings than retail. Red until it is fixed.
    Row("secure-connection-share", _final, modes=("goto-load", "click"), share=True),
    Row("refused-443", _final, scheme="http", tls="refused"),
    Row("silent-443", _final, scheme="http", tls="silent"),
    Row("reset-443", _final, scheme="http", tls="reset"),
    Row("cert-expired", _final, cert="expired"),
    Row("cert-expired-http", _final, scheme="http", cert="expired"),
    Row("cert-wrong-name", _final, cert="wrong-name"),
    Row("cert-wrong-name-http", _final, scheme="http", cert="wrong-name"),
    Row("cert-self-signed", _final, cert="self-signed"),
    Row("cert-self-signed-http", _final, scheme="http", cert="self-signed"),
    Row("https-404", _status(404), scheme="http"),
    Row("https-502", _status(502), scheme="http"),
    Row("to-http", _to_http, ends="/final"),
    Row("back-and-forth", _back_and_forth, scheme="http", ends="/final"),
    Row("hsts", _hsts, ends="/final"),
    Row("slow-first", _slow),
    Row("slow-chunks", _chunked),
    Row("body-never-ends", _never_ends, modes=_NO_DCL, mark="mark"),
    Row("dropped-midway", _drops, mark="mark", drops=True),
    Row("image-never-ends", _resource("<img src=/never>"), modes=_NO_LOAD, mark="mark"),
    Row("script-never-ends", _resource("<script src=/never defer></script>"), modes=_NO_DCL, mark="mark"),
    Row("http-1-0", _http10, scheme="http"),
    Row("no-content-type", _no_type),
    Row("length-short", _length(50), modes=_NO_LOAD, mark="pageshow:"),
    Row("length-long", _length(-30), mark="rs:"),
    # F232: the icon request of this page is cancelled by the error page in both browsers; ours reaches the server in fewer readings. Red until it is fixed.
    # Two rows, one per kind of way: together they are longer than a leg may be.
    Row("broken-gzip", _broken_gzip, modes=("goto-commit", "goto-dcl", "goto-load"), mark="rs:", readings=3),
    Row("broken-gzip-gesture", _broken_gzip, modes=("click", "open", "iframe"), mark="rs:", readings=3),
    Row("empty-page", _empty, no_document=True),
    Row("status-204", _no_content, no_document=True),
    Row("page-50mb", _big),
    # Two rows, one page: the ways of the goto and the ways of a gesture, so that neither is the whole time of a leg of CI.
    Row("requests-5000", _many, modes=MODES[:3], mark="mark", readings=3),
    Row("requests-5000-gesture", _many, modes=MODES[3:], mark="mark", readings=3),
    Row("redirect-loop", _loop, path="/a"),
    Row("redirect-chain-25", _chain),
    Row("meta-refresh", _meta, ends="/final"),
    Row("script-redirect-now", _js("now"), ends="/final"),
    Row("script-redirect-after-load", _js("load"), ends="/final"),
    Row("auth-401", _auth),
    Row("download", _download, no_document=True),
    Row("popup-at-load", _popup),
    Row("beforeunload", _unload, ends="/final"),
    Row("dialog-at-load", _dialog, mark="mark"),
    Row("frame-of-a-silent-site", _frame_silent, modes=_NO_LOAD, mark="mark"),
    # Firefox updates a service worker about a second after a navigation it served: 3 s of quiet counts that request on every side.
    Row("service-worker", _worker, ends="/final", mark="load", looks=15),
    Row("css-late", _css_late),
    Row("brotli-json", _brotli_json, modes=("goto-load",), mark="mark", client=_reads_response("/j", lambda one: one.json())),
    Row("long-response-body", _long_body, modes=("goto-load",), mark="mark", client=_reads_response("/long", lambda one: len(one.body()))),
    Row("frame-under-navigating-frame", _frame_under_navigating, modes=("goto-dcl",), mark="mark", client=_reads_frames),
    Row("popup-bar-click", _popup_bar, modes=("press",), mark="mark"),
    Row("four-popups", _four_popups, modes=("press",), mark="mark"),
    Row("stopped-navigation", _stopped_navigation, modes=("goto-load",), mark="mark", client=_reads_events),
    Row("networkidle-nested-frame", _nested_late, modes=("goto-load",), mark="mark", client=_reads_networkidle),
    Row("goto-over-pending-load", _pending_load, modes=("goto-load",), client=_reads_goto_over_load),
    Row("print-at-load", _print_at_load, modes=("print",), ends="/next"),
    Row("print-after-load", _print_after_load, modes=("print-timer",)),
)}


# ----------------------------------------------------------------------------------------------------------------------- the roads

class _SiteHttpProxy(HttpProxy):
    """The lab's HTTP proxy in front of the sites: every name it knows goes to the server of its port."""

    def __init__(self, doh: FakeDoh, lab: "Road"):
        self.lab = lab
        super().__init__("sites", doh, tunnels_port_80=False)

    def _connect(self, conn: socket.socket, host: str, port: int, authorization: Optional[str]) -> None:
        if host not in self.lab.names:
            return super()._connect(conn, host, port, authorization)
        target = self.lab.target(host, port)
        if target is None:
            self._record("CONNECT", host, port, authorization, 502)
            self._answer(conn, 502)
            return
        with socket.create_connection(("127.0.0.1", target), timeout=30) as upstream:
            self._record("CONNECT", host, port, authorization, 200)
            self._answer(conn, 200)
            relay(conn, upstream)

    def _forward(self, conn, host, port, authorization, split, headers, rest):
        if host not in self.lab.names:
            return super()._forward(conn, host, port, authorization, split, headers, rest)
        target = self.lab.target(host, port)
        return super()._forward(conn, "127.0.0.1", target, authorization, split, headers, rest)


class _SiteGateway(DohGateway):
    """The lab's SOCKS5 gateway in front of the sites: it carries the DoH, and every name of a site goes to the server of its port. A closed port answers "connection refused"."""

    def __init__(self, doh: FakeDoh, lab: "Road"):
        self.lab = lab
        super().__init__("sites", doh)

    def _connect(self, c: socket.socket, host: str, port: int) -> None:
        if host not in self.lab.names:
            return super()._connect(c, host, port)
        self.connects.append((host, port))
        target = self.lab.target(host, port)
        if target is None:
            self._send(c, self._reply(5))
            return
        with socket.create_connection(("127.0.0.1", target), timeout=30) as upstream:
            self._send(c, self._reply(0))
            relay(c, upstream)


def _pump() -> None:
    """The pause between two looks of a condition with a deadline."""
    time.sleep(0.1)


class Road:
    """The sites, the road to them and the two browsers on it."""

    def __init__(self, name: str, firefox_binary: str, directory: Path):
        self.name, self.binary, self.directory = name, firefox_binary, directory
        self.sites = BrokenServers(directory, ROWS)
        self.closers: List[Callable[[], None]] = [self.sites.close]
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        self.closed_port = closed.getsockname()[1]
        self.closers.append(closed.close)
        self.hosts = self._names_of(ROWS, MODES + PRINT_WAYS + PRESS_WAYS)
        again = ["%s-%d" % (way, n) for way in MODES + PRINT_WAYS + PRESS_WAYS for n in range(1, SHARE_READINGS)]
        self.again = {row: self._names_of([row], again) for row in ROWS}
        #: The row whose extra names the direct road resolves now ("" for the names of the table): the preference that lists them is not one to fill with every row's.
        self.repeating = ""
        self.names = frozenset(self.hosts).union(*self.again.values())
        self.doh = self.proxy = None
        if name != "direct":
            self.doh = FakeDoh({h: "127.0.0.1" for h in self.names})
            self.closers.append(self.doh.close)
            # The DoH of the lab is signed by the lab CA, which both profiles trust: the lookups of the default context cannot be made to ignore HTTPS errors.
            self.doh.use_certificate(*self.sites.ca.leaf("doh", [DOH_HOST], ["127.0.0.1"], None))
            # No exit is declared for this proxy, so the road is not measured and the browser names each destination to it, as a retail Firefox does: the table of the lab is a table of names.
            self.proxy = _SiteHttpProxy(self.doh, self) if name == "http" else _SiteGateway(self.doh, self)
            self.closers.append(self.proxy.close)
        model = directory / "trust"
        prepare_trust_model_by_retail(retail.retail_executable(), str(self.sites.ca.ca_pem), model)
        self.model = model
        #: The browsers, launched at first use. One pair at a time: ``refused`` (the direct road with 443 closed) needs its own prefs, and a second sync Playwright cannot start while the first runs.
        self._pair: Optional[Tuple[Tuple[bool, str], Tuple[Any, Any]]] = None
        self._pair_closers: List[Callable[[], None]] = []

    @staticmethod
    def _names_of(rows: Any, ways: Any) -> List[str]:
        return ["%s.%s.%s" % (way, row, site) for row in rows for way in ways for site in ("sites.test", "other.test", "start.test")]

    def target(self, host: str, port: int) -> Optional[int]:
        """The port of the lab for ``host:port``; None when that port is closed."""
        row = ROWS.get(labels(host)[1])
        if port == 443:
            return None if row is not None and row.tls == "refused" and host.endswith(".sites.test") else self.sites.tls
        return self.sites.plain

    def _retail_prefs(self, refused: bool) -> Dict[str, Any]:
        if self.name == "direct":
            return {**GESTURE_NEVER_EXPIRES, "network.dns.localDomains": ",".join(self.again[self.repeating] if self.repeating else self.hosts),
                    "network.socket.forcePort": "80=%d;443=%d" % (self.sites.plain, self.closed_port if refused else self.sites.tls)}
        prefs: Dict[str, Any] = {**GESTURE_NEVER_EXPIRES, "network.proxy.type": 1, "network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}
        port = int(self.proxy.server.rsplit(":", 1)[1])
        if self.name == "http":
            prefs.update({"network.proxy.http": "127.0.0.1", "network.proxy.http_port": port, "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": port})
        else:
            prefs.update({"network.proxy.socks": "127.0.0.1", "network.proxy.socks_port": port, "network.proxy.socks_version": 5, "network.proxy.socks_remote_dns": True})
        return prefs

    def pair(self, refused: bool) -> Tuple[Any, Any]:
        """``(our browser, retail session)`` for this road."""
        key = (refused, self.repeating if self.name == "direct" else "")
        if self._pair is None or self._pair[0] != key:
            self._close_pair()
            prefs = self._retail_prefs(refused)
            theirs = CellRetailSession(retail.retail_executable(), prefs, {}, trust_model=self.model,
                                       session_parameters={"pageLoadStrategy": "none", "unhandledPromptBehavior": "ignore"})
            theirs.__enter__()
            self._pair_closers.append(lambda t=theirs: t.__exit__(None, None, None))
            profile = Path(tempfile.mkdtemp(prefix="invpw-broken-", dir=self.directory))
            self._pair_closers.append(lambda p=profile: shutil.rmtree(p, ignore_errors=True))
            copy_trust_model(self.model, profile)
            launch: Dict[str, Any] = {"extra_prefs": prefs} if self.name == "direct" else {
                "proxy": self.proxy.proxy, "extra_prefs": {**GESTURE_NEVER_EXPIRES, "network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}}
            session = EndingPlaywright(seed=42, binary_path=self.binary, headless=True, humanize=False, timezone="America/New_York", locale="en-US", profile_dir=profile, **launch)
            context = session.__enter__()
            self._pair_closers.append(lambda s=session: s.__exit__(None, None, None))
            browser = context.browser
            session._patch_new_context_defaults(browser)
            self._pair = (key, (browser, theirs))
        return self._pair[1]

    def _close_pair(self) -> None:
        errors = []
        for close in reversed(self._pair_closers):
            try:
                close()
            except Exception as error:      # noqa: BLE001 - every closer runs; the first error is raised below
                errors.append(error)
        self._pair, self._pair_closers = None, []
        if errors:
            raise errors[0]

    def close(self) -> None:
        errors = []
        for close in [self._close_pair] + self.closers[::-1]:
            try:
                close()
            except Exception as error:      # noqa: BLE001 - every closer runs; the first error is raised below
                errors.append(error)
        if errors:
            raise errors[0]

    # ------------------------------------------------------------------------------------------------------------- one way of one row

    def addresses(self, row: Row, way: str, again: int = 0) -> Tuple[str, str, str]:
        """``(host, address of the row, address of the launcher)``; ``again`` > 0 is another name for the same row and way, one no browser of the pair has seen."""
        label = "%s-%d" % (way, again) if again else way
        host = "%s.%s.sites.test" % (label, row.name)
        url = "%s://%s%s" % (row.scheme, host, row.path)
        start = "http://%s.%s.start.test:%d/?%s=%s" % (label, row.name, self.sites.plain, way, base64.urlsafe_b64encode(url.encode()).decode())
        return host, url, start

    def settle(self, row: Row, host: str, read: Callable[[], Dict[str, Any]], poke: Callable[[], None], since: int, expect: Tuple[Tuple[str, ...], ...] = ()) -> Dict[str, Any]:
        """The reading once it is where the server sends it and ``row.looks`` looks in a row agree, with the requests of ``expect`` at the server or ``LINGER_S`` gone by."""
        deadline = time.monotonic() + GUARD_S
        before, same, arrived = None, 0, 0.0
        while True:
            poke()
            now = read()
            now["requests"] = self.sites.seen(host, since)
            if _arrived(row, now) and (not row.drops or self.sites.dropped(host, since)):
                arrived = arrived or time.monotonic()
                same = same + 1 if now == before else 1
                if same >= row.looks:
                    seen = {tuple(one[:4]) for one in now["requests"]}
                    if set(expect) <= seen or time.monotonic() - arrived >= LINGER_S:
                        return now
            else:
                same = 0
            before = now
            if time.monotonic() > deadline:
                now["stuck"] = True
                return now
            time.sleep(0.2)

    def ours(self, row: Row, way: str, again: int = 0, expect: Tuple[Tuple[str, ...], ...] = ()) -> Dict[str, Any]:
        browser = self.pair(self.name == "direct" and row.tls == "refused")[0]
        context = browser.new_context()
        try:
            return self._drive(context, context.new_page, row, way, again, expect)
        finally:
            context.close()

    def stock(self, row: Row, way: str, again: int = 0) -> Dict[str, Any]:
        """The same steps by stock Playwright on its own Firefox (the pin of scripts/playwright_pin.txt), with the profile and the prefs of the direct road."""
        def run() -> Dict[str, Any]:
            profile = Path(tempfile.mkdtemp(prefix="invpw-broken-stock-", dir=self.directory))
            try:
                copy_trust_model(self.model, profile)
                with stock_client()() as playwright:
                    context = playwright.firefox.launch_persistent_context(str(profile), headless=True, locale="en-US", timezone_id="America/New_York",
                                                                           firefox_user_prefs=self._retail_prefs(False))
                    try:
                        first = context.pages[0] if context.pages else context.new_page()
                        return self._drive(context, lambda: first, row, way, again)
                    finally:
                        context.close()
            finally:
                shutil.rmtree(profile, ignore_errors=True)

        return in_a_thread_of_its_own(run)

    def _drive(self, context: Any, new_page: Callable[[], Any], row: Row, way: str, again: int, expect: Tuple[Tuple[str, ...], ...] = ()) -> Dict[str, Any]:
        """One way of one row by a Playwright client, ours or stock."""
        host, url, start = self.addresses(row, way, again)
        api: List[str] = []
        since = self.sites.mark()
        page = new_page()
        began = time.monotonic()
        wait = CLIENT_S * 1000
        asked = row.client(page, url) if row.client and STOCK.get(row.name) == way else None
        try:
            if way in WAIT_UNTIL:
                page.goto(url, wait_until=WAIT_UNTIL[way], timeout=wait)
            elif way in PRINT_WAYS:
                page.goto(url, wait_until="commit" if way == "print" else "load", timeout=wait)
                self._until_printing(host, since, way)
                if way == "print":
                    page.goto(url + "next", wait_until="load", timeout=PRINT_GOTO_S * 1000)
            elif way == "press":
                page.goto(url, wait_until="load", timeout=wait)
                page.click("#t", delay=CLICK_HOLD_MS, timeout=wait)
            else:
                page.goto(start, wait_until="load", timeout=wait)
                if way == "click":
                    page.click("#go", delay=CLICK_HOLD_MS, no_wait_after=True, timeout=wait)
                elif way == "open":
                    page.click("#open", delay=CLICK_HOLD_MS, timeout=wait)
        except Exception as error:      # noqa: BLE001 - what the client raised is one of the readings
            api.append(_first_line(error))
        took = round(time.monotonic() - began, 1)

        def target() -> Any:
            if way == "open":
                return context.pages[1] if len(context.pages) > 1 else None
            if way == "iframe":
                return page.frames[1] if len(page.frames) > 1 else None
            return page

        def opener() -> Dict[str, Any]:
            if way != "open":
                return {}
            try:
                seen = page.evaluate(OPENER_JS)
            except Exception as error:      # noqa: BLE001
                seen = "unreadable: %s" % _first_line(error)
            return {"windows": len(context.pages), "opener": seen}

        def read() -> Dict[str, Any]:
            extra = opener()
            where = target()
            if where is None:
                return {"uri": "no %s" % way, **extra}
            try:
                return {**json.loads(where.evaluate(READ_JS)), **extra}
            except Exception as error:      # noqa: BLE001
                return {"uri": "unreadable: %s" % _first_line(error), **extra}

        def poke() -> None:
            page.wait_for_timeout(1)

        # A page stopped by its modal print answers no command: these ways are read at the server alone.
        out = {"requests": self._beacons(host, since, way)} if way in PRINT_WAYS else self.settle(row, host, read, poke, since, expect)
        out["api"], out["took"], out["connections"] = api, took, self.sites.connections(host, began)
        if asked:
            out["client"] = asked()
        return out

    def _until_printing(self, host: str, since: int, way: str) -> None:
        """Returns once the page said it is about to call ``window.print()``; on ``print-timer``, once the worker said whether the document still answers."""
        said = ("/ev/running", "/ev/stopped") if way == "print-timer" else ("/ev/before",)
        if not wait_until(lambda: any(one[3] in said for one in self.sites.seen(host, since)), GUARD_S, _pump):
            raise RuntimeError("the page of %s never reached window.print()" % host)

    def _beacons(self, host: str, since: int, way: str) -> List[List[str]]:
        """What the server got of a page that prints, in no order of its own: the beacons race each other. A print at load is read once ``print()`` returned."""
        if way == "print":
            wait_until(lambda: any(one[3] == "/ev/returned" for one in self.sites.seen(host, since)), CLIENT_S, _pump)
        return sorted(self.sites.seen(host, since))

    def theirs(self, row: Row, way: str, again: int = 0) -> Dict[str, Any]:
        session = self.pair(self.name == "direct" and row.tls == "refused")[1]
        host, url, start = self.addresses(row, way, again)

        def command(name: str, params: Optional[Dict[str, Any]] = None) -> Any:
            out = session.call("content", name, params or {})
            return out["value"] if isinstance(out, dict) and "value" in out else out

        def attempt(name: str, params: Optional[Dict[str, Any]] = None) -> Optional[Any]:
            try:
                return command(name, params)
            except RuntimeError:
                return None

        def dismiss() -> None:
            attempt("WebDriver:DismissAlert")

        def script(text: str) -> Any:
            return command("WebDriver:ExecuteScript", {"script": text, "args": []})

        first = command("WebDriver:GetWindowHandle")
        since = self.sites.mark()

        def press(selector: str) -> None:
            element = command("WebDriver:FindElement", {"using": "css selector", "value": selector})
            command("WebDriver:PerformActions", {"actions": [{"type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"}, "actions": [
                {"type": "pointerMove", "duration": 0, "origin": {ELEMENT: element[ELEMENT]}, "x": 0, "y": 0},
                {"type": "pointerDown", "button": 0}, {"type": "pause", "duration": CLICK_HOLD_MS}, {"type": "pointerUp", "button": 0}]}]})

        def loaded(element_id: str) -> bool:
            script = "return document.readyState === 'complete' && !!document.getElementById(arguments[0])"
            return attempt("WebDriver:ExecuteScript", {"script": script, "args": [element_id]}) is True

        def go() -> None:
            command("WebDriver:Navigate", {"url": url if way in WAIT_UNTIL or way in PRINT_WAYS or way == "press" else start})
            if way in WAIT_UNTIL:
                return
            if way in PRINT_WAYS:
                self._until_printing(host, since, way)
                if way == "print":
                    attempt("WebDriver:Navigate", {"url": url + "next"})
                return
            if way == "press":
                if not wait_until(lambda: loaded("t"), GUARD_S, _pump):
                    raise RuntimeError("the retail browser did not show the button of %s, no finding about ours" % host)
                press("#t")
                return
            # A frame that asks for a password opens its prompt while the launcher loads, and the session answers nothing until it is closed.
            if not wait_until(lambda: loaded("go"), GUARD_S, lambda: (dismiss(), _pump())):
                raise RuntimeError("the retail browser did not load the launcher of %s, no finding about ours" % host)
            if way in ("click", "open"):
                press("#go" if way == "click" else "#open")

        def read() -> Dict[str, Any]:
            extra: Dict[str, Any] = {}
            try:
                command("WebDriver:SwitchToWindow", {"handle": first})
                if way == "open":
                    handles = command("WebDriver:GetWindowHandles")
                    others = [h for h in handles if h != first]
                    extra = {"windows": len(handles), "opener": script("return (%s)()" % OPENER_JS)}
                    if not others:
                        return {"uri": "no open", **extra}
                    command("WebDriver:SwitchToWindow", {"handle": others[0]})
                if way == "iframe":
                    frames = command("WebDriver:FindElements", {"using": "css selector", "value": "iframe"})
                    if not frames:
                        return {"uri": "no iframe"}
                    command("WebDriver:SwitchToFrame", {"element": frames[0][ELEMENT]})
                return {**json.loads(script("return (%s)()" % READ_JS)), **extra}
            except (RuntimeError, ValueError, TypeError) as error:
                return {"uri": "unreadable: %s" % _first_line(error), **extra}

        try:
            began = time.monotonic()
            go()
            out = {"requests": self._beacons(host, since, way)} if way in PRINT_WAYS else self.settle(row, host, read, dismiss, since)
            out["connections"] = self.sites.connections(host, began)
            # Recorded, not compared: which windows are there, and whether the one the way began in is one of them.
            handles = command("WebDriver:GetWindowHandles")
            out["handles"] = [len(handles), first in handles]
            return out
        finally:
            dismiss()
            handles = command("WebDriver:GetWindowHandles")
            keep = first if first in handles else handles[0]
            if way in PRINT_WAYS:
                # After window.print() a handle of the list can be gone by the time it is used (seen: the session lost the one it was about to keep): the next row
                # gets a new tab, and every other one is closed.
                for handle in handles:
                    try:
                        command("WebDriver:SwitchToWindow", {"handle": handle})
                        break
                    except RuntimeError:
                        continue
                keep = command("WebDriver:NewWindow", {"type": "tab"})["handle"]
                handles = command("WebDriver:GetWindowHandles")
            for handle in handles:
                if handle != keep:
                    try:
                        command("WebDriver:SwitchToWindow", {"handle": handle})
                    except RuntimeError:
                        continue            # gone already: closing now would close the window the session is on
                    attempt("WebDriver:CloseWindow")
            command("WebDriver:SwitchToWindow", {"handle": keep})
            command("WebDriver:Navigate", {"url": "about:blank"})
            if way in PRINT_WAYS:
                # The page this cleanup leaves says so by a beacon, sent after the command returns: without waiting for it, it reaches the next reading of the same name.
                wait_until(lambda: any(one[3] == "/ev/visibility-hidden" for one in self.sites.seen(host, since)), LINGER_S, _pump)


#: What the page that called ``window.open`` reads of the window it got. ``wrappedJSObject`` is the page's own window from a Marionette script; a Playwright script is already in it.
OPENER_JS = """() => {
const w = (window.wrappedJSObject || window).__w;
if (w === undefined) return 'not called';
if (w === null) return 'null';
let href; try { href = w.location.href } catch (e) { href = e.name }
const own = (window.wrappedJSObject || window).__opener();
return 'closed=' + w.closed + ' opener=' + own + ' href=' + href.replace(/^(https?:\\/\\/)[^.]+\\./, '$1way.');
}"""


#: What is read of the document on screen. An error page of Firefox is its address up to the parameters: the class of the error is ``e``.
READ_JS = """() => {
const d = document; let uri = d.documentURI;
if (uri.startsWith('about:neterror') || uri.startsWith('about:certerror')) {
  return JSON.stringify({uri: uri.split('?')[0] + '?e=' + new URLSearchParams(uri.split('?')[1]).get('e')});
}
return JSON.stringify({uri: uri.replace(/^(https?:\\/\\/)[^.]+\\./, '$1way.').replace(/\\?.*$/, ''), ready: d.readyState, title: d.title, log: d.documentElement.dataset.log || '', nav: d.documentElement.dataset.nav || '', timing: d.documentElement.dataset.timing || ''});
}"""


def _first_line(error: BaseException) -> str:
    return (str(error).strip().splitlines() or [type(error).__name__])[0][:160]


def _arrived(row: Row, now: Dict[str, Any]) -> bool:
    uri = now.get("uri", "")
    if uri.startswith(("about:neterror", "about:certerror")):
        return True
    if uri.startswith("no "):
        return False
    if row.no_document:
        return bool(now["requests"])
    if uri.startswith("unreadable"):
        return False
    if row.ends and not uri.endswith(row.ends):
        return False
    log = now.get("log", "").split()
    if row.mark:
        return any(entry.startswith(row.mark) for entry in log) and (row.mark != "rs:" or now.get("ready") == "complete")
    return now.get("ready") == "complete" and bool(now.get("nav"))


#: The readings of ``ours`` that are the client's and not the site's: judged only as "a page the retail browser opens gives no error".
def differences(row: Row, way: str, ours: Dict[str, Any], theirs: Dict[str, Any], stock: Optional[Dict[str, Any]] = None) -> List[str]:
    """One sentence per reading of the site that is not the retail one, and one when the client raised where retail opened a page."""
    out = []
    client = _CLIENT[way] if stock is not None else ()
    for key in client:
        mine, other = ours.get(key), stock.get(key)
        if key == "api":
            mine, other = _outcome(mine), _outcome(other)
        if mine != other:
            out.append("%s: ours %r, stock Playwright %r" % (key, ours.get(key), stock.get(key)))
    for key in ("uri", "ready", "title", "log", "nav", "requests", "windows", "opener", "stuck"):
        if key not in client and ours.get(key) != theirs.get(key):
            out.append("%s: ours %r, retail %r" % (key, ours.get(key), theirs.get(key)))
    reached = {"goto-load": ("complete",), "goto-dcl": ("interactive", "complete")}.get(way)
    opened = "uri" in theirs and not theirs["uri"].startswith(("about:neterror", "about:certerror", "unreadable", "no ")) and not row.no_document and not theirs.get("stuck") and (reached is None or theirs.get("ready") in reached)
    if ours.get("api") and opened:
        out.append("the client raised %s on a page retail opens" % ours["api"])
    return out


def _outcome(api: Optional[List[str]]) -> List[str]:
    """What a client call ended with, without the words of the client: a time-out, an error code of Firefox or the text itself."""
    out = []
    for one in api or []:
        found = re.search(r"NS_[A-Z_]+", one)
        out.append("time-out" if re.search(r"Timeout|not reached in", one) else found.group(0) if found else one)
    return out


def _requests(reading: Dict[str, Any]) -> Tuple[Tuple[str, ...], ...]:
    return tuple(tuple(one[:4]) for one in reading.get("requests", []))


def judge(road: Road, row: Row) -> List[str]:
    """Every way of ``row`` on ``road``, ours against retail; the differences, one line each."""
    found: List[str] = []
    theirs_goto: Optional[Dict[str, Any]] = None
    for way in row.modes:
        if way in WAIT_UNTIL:
            # The retail browser has no ``wait_until``: its one navigation is the reference of the three goto ways.
            theirs_goto = theirs_goto or road.theirs(row, way)
            theirs = theirs_goto
        else:
            theirs = road.theirs(row, way)
        ours = road.ours(row, way, expect=_requests(theirs))
        stock = road.stock(row, way) if STOCK.get(row.name) == way else None
        lines = differences(row, way, ours, theirs, stock)
        if lines and way in WAIT_UNTIL and way != next(w for w in row.modes if w in WAIT_UNTIL):
            # The body of a page can carry its host name, and the reference was read on the host of another way: read it on this one.
            theirs = road.theirs(row, way)
            lines = differences(row, way, ours, theirs, stock)
        # ``secureConnectionStart`` alone is a race of the network, judged on the share page only.
        if not row.share and _without_secure(ours.get("nav")) == _without_secure(theirs.get("nav")):
            lines = [line for line in lines if not line.startswith("nav:")]
        more: Dict[str, Any] = {}
        if row.share or (lines and all(line.split(":", 1)[0] in _RACY for line in lines)):
            road.repeating = row.name
            try:
                pairs = [(ours, theirs)]
                for n in range(1, SHARE_READINGS if row.share else row.readings):
                    retail_reading = road.theirs(row, way, n)
                    pairs.append((road.ours(row, way, n, _requests(retail_reading)), retail_reading))
                # The third side says whose a race is: recorded in the evidence, judging nothing.
                stocks = [road.stock(row, way, n) for n in range(min(row.readings, REPEATS))] if road.name == "direct" else []
            finally:
                road.repeating = ""
            lines, more = over_the_readings(row, way, pairs, stock)
            if stocks:
                more["stock_values"] = {key: Counter(json.dumps(one.get(key)) for one in stocks) for key in _RACY}
        if stock is not None:
            more["stock"] = stock
        _record(road.name, row.name, way, ours, theirs, lines, more)
        found.extend("%s %s: %s" % (row.name, way, line[:600]) for line in lines)
    return found


def _nav(reading: Any) -> Optional[List[Any]]:
    try:
        value = json.loads(reading) if isinstance(reading, str) and reading else None
    except ValueError:
        return None
    return value if isinstance(value, list) and len(value) > _SECURE else None


def _secure(reading: Dict[str, Any]) -> Optional[bool]:
    """``secureConnectionStart > 0`` of a reading; None when it has no navigation entry."""
    value = _nav(reading.get("nav"))
    return None if value is None else bool(value[_SECURE])


def _without_secure(nav: Any) -> Any:
    """``nav`` with the one flag that is judged as a share left out; anything else as it is."""
    value = _nav(nav)
    return nav if value is None else json.dumps(value[:_SECURE] + value[_SECURE + 1:])


def fisher_exact(a: int, n: int, b: int, m: int) -> float:
    """Two-sided Fisher exact p of ``a`` of ``n`` against ``b`` of ``m``."""
    hits = a + b
    weight = lambda x: math.comb(n, x) * math.comb(m, hits - x)
    observed = weight(a)
    return sum(w for w in (weight(x) for x in range(max(0, hits - m), min(n, hits) + 1)) if w <= observed) / math.comb(n + m, hits)


def over_the_readings(row: Row, way: str, pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]], stock: Optional[Dict[str, Any]] = None) -> Tuple[List[str], Dict[str, Any]]:
    """The differences of a row over several readings of both: a key that races is different when ours gives a value retail never gave; every other key is judged reading by reading."""
    lines: List[str] = []
    for ours, theirs in pairs:
        lines += [line for line in differences(row, way, ours, theirs, stock) if line.split(":", 1)[0] not in _RACY and line not in lines]
    seen: Dict[str, Any] = {}
    for key in _RACY:
        mine = Counter(json.dumps(_without_secure(ours.get(key)) if key == "nav" else ours.get(key)) for ours, _ in pairs)
        retail_gave = Counter(json.dumps(_without_secure(theirs.get(key)) if key == "nav" else theirs.get(key)) for _, theirs in pairs)
        seen[key] = {"ours": mine, "retail": retail_gave}
        only_ours = sorted(set(mine) - set(retail_gave))
        if only_ours:
            lines.append("%s: in %d readings each, ours gives %s, retail only %s" % (key, len(pairs), only_ours, sorted(retail_gave)))
    with_secure = [(_secure(ours), _secure(theirs)) for ours, theirs in pairs]
    mine_open, retail_open = sum(a is True for a, _ in with_secure), sum(b is True for _, b in with_secure)
    total_mine, total_retail = sum(a is not None for a, _ in with_secure), sum(b is not None for _, b in with_secure)
    if row.share and total_mine and total_retail:
        p = fisher_exact(mine_open, total_mine, retail_open, total_retail)
        seen["secureConnectionStart>0"] = {"ours": [mine_open, total_mine], "retail": [retail_open, total_retail], "p": p}
        if p < SHARE_P:
            lines.append("nav: secureConnectionStart > 0 in %d of %d readings of ours and %d of %d of retail (Fisher p=%.2g)" % (mine_open, total_mine, retail_open, total_retail, p))
    return lines, {"values": seen}


def _record(road: str, row: str, way: str, ours: Dict[str, Any], theirs: Dict[str, Any], lines: List[str], more: Dict[str, Any]) -> None:
    """One line of the table in the evidence the job uploads."""
    folder = os.environ.get("RUNNER_TEMP")
    if not folder:
        return
    path = Path(folder) / "invpw-evidence"
    path.mkdir(parents=True, exist_ok=True)
    with (path / ("broken-sites-%s.jsonl" % road)).open("a", encoding="utf-8") as out:
        out.write(json.dumps({"road": road, "row": row, "way": way, "differs": lines, "ours": ours, "retail": theirs, **more}) + "\n")
