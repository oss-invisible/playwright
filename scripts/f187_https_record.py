"""Study script: DnsQuery_A for HTTPS (65) records, next to a raw UDP query to the same server."""
import ctypes as C
import os
import platform
import random
import socket
import struct
import subprocess
from ctypes import wintypes as W

HTTPS, A = 65, 1


class Record(C.Structure):
    pass


Record._fields_ = [
    ("next", C.POINTER(Record)), ("name", C.c_char_p), ("type", W.WORD),
    ("length", W.WORD), ("flags", W.DWORD), ("ttl", W.DWORD), ("reserved", W.DWORD),
]

dns = C.WinDLL("dnsapi")


def api(name, rtype, options):
    head = C.POINTER(Record)()
    status = dns.DnsQuery_A(name.encode(), W.WORD(rtype), W.DWORD(options), None, C.byref(head), None)
    records, node = [], head
    while status == 0 and node:
        r = node.contents
        records.append((r.name.decode(), r.type, r.length, r.ttl))
        node = r.next
    if status == 0 and head:
        dns.DnsRecordListFree(head, 1)
    return status, records


def udp(server, name, rtype):
    ident = random.randrange(65536)
    q = struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0)
    q += b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0"
    q += struct.pack(">HH", rtype, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(5)
    try:
        s.sendto(q, (server, 53))
        data = s.recv(4096)
        return "rcode=%d answers=%d bytes=%d" % (data[3] & 15, struct.unpack(">H", data[6:8])[0], len(data))
    except OSError as e:
        return "error %s" % e
    finally:
        s.close()


build = platform.version()
out = subprocess.run(["powershell", "-NoProfile", "-Command",
                      "(Get-DnsClientServerAddress -AddressFamily IPv4).ServerAddresses"],
                     capture_output=True, text=True).stdout.split()
print("build", build, "servers", out)
for name in ("cloudflare.com", "crypto.cloudflare.com", "blog.cloudflare.com"):
    for options, label in ((0, "standard"), (8, "bypass-cache")):
        for attempt in range(3):
            print("api", build, name, "HTTPS", label, attempt, api(name, HTTPS, options))
    print("api", build, name, "A standard", api(name, A, 0))
    for server in (out[:1] + ["1.1.1.1"]):
        print("udp", build, name, server, "HTTPS", udp(server, name, HTTPS))
