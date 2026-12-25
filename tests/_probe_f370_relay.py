"""Probe F370, Windows only: the distance between a browser that goes direct and the site, in user space. A relay in front of the site answers the SYN after the delay (conditional accept: the
connect of the client takes it) and delivers each byte towards the site that long after it arrived; what the site sends comes back at once. It is what a netem delay on the egress of the client does.

``python _probe_f370_relay.py <site port> <milliseconds>``: prints the port it listens on (IPv4 and IPv6, any address) and serves until its standard input ends. A connection goes to the address it
was made to, at the site port."""
import ctypes
import itertools
import json
import os
import socket
import sys
import threading
import time
from ctypes import wintypes

SO_CONDITIONAL_ACCEPT = 0x3002
CF_ACCEPT, CF_DEFER = 0, 2
COND = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t)


class WSABUF(ctypes.Structure):
    _fields_ = [("len", wintypes.ULONG), ("buf", ctypes.c_void_p)]


def main() -> None:
    import _dualstack_proxies as proxies

    site, delay = int(sys.argv[1]), int(sys.argv[2]) / 1000.0
    ctypes.WinDLL("winmm").timeBeginPeriod(1)
    ws2 = ctypes.WinDLL("ws2_32", use_last_error=True)
    ws2.WSAAccept.restype = ctypes.c_size_t
    ws2.WSAAccept.argtypes = [ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, COND, ctypes.c_size_t]
    stop_r, _stop_w = socket.socketpair()
    numbers, lock = itertools.count(), threading.Lock()
    out = open(os.environ["F370_TRACE"], "a", encoding="utf-8") if os.environ.get("F370_TRACE") else None

    def listener(family, host, port):
        sock = socket.socket(family, socket.SOCK_STREAM)
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock.setsockopt(socket.SOL_SOCKET, SO_CONDITIONAL_ACCEPT, 1)
        sock.bind((host, port))
        sock.listen(128)
        return sock

    def carry(conn, family):
        number, seen = next(numbers), [0]

        def trace(direction, how, size):
            if out is None or seen[0] >= 16:
                return
            seen[0] += 1
            with lock:
                out.write(json.dumps({"c": number, "f": 6 if family == socket.AF_INET6 else 4, "d": direction, "e": how, "n": size, "t": round(time.time() * 1000, 1)}) + "\n")
                out.flush()

        trace("-", "accept", 0)
        try:
            upstream = socket.socket(family, socket.SOCK_STREAM)
            upstream.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            upstream.connect((conn.getsockname()[0], site))
            try:
                proxies.relay(conn, upstream, stop_r, delay, trace)
            finally:
                upstream.close()
        except OSError as failure:
            print("relay: %s" % type(failure).__name__, file=sys.stderr, flush=True)
        finally:
            conn.close()

    def serve(sock, family):
        first_seen = {}
        deferred = [None]

        def condition(caller_id, *_rest):
            held = ctypes.cast(caller_id, ctypes.POINTER(WSABUF)).contents
            key = ctypes.string_at(held.buf, held.len)
            if time.perf_counter() - first_seen.setdefault(key, time.perf_counter()) >= delay:
                del first_seen[key]
                return CF_ACCEPT
            return CF_DEFER

        function = COND(condition)
        while True:
            handle = ws2.WSAAccept(sock.fileno(), None, None, function, 0)
            if handle == ctypes.c_size_t(-1).value:
                time.sleep(0.0005)
                continue
            conn = socket.socket(family, socket.SOCK_STREAM, 0, handle)
            threading.Thread(target=carry, args=(conn, family), daemon=True).start()

    first = listener(socket.AF_INET, "0.0.0.0", 0)
    port = first.getsockname()[1]
    second = listener(socket.AF_INET6, "::", port)
    for sock, family in ((first, socket.AF_INET), (second, socket.AF_INET6)):
        threading.Thread(target=serve, args=(sock, family), daemon=True).start()
    print(port, flush=True)
    sys.stdin.read()


if __name__ == "__main__":
    main()
