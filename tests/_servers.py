"""The local HTTP server the tests serve their pages from: ONE class.

⛔ THREADED, BECAUSE A SINGLE-THREADED SERVER CAN BE HELD BY ONE CONNECTION.
`socketserver.TCPServer` and `http.server.HTTPServer` serve one connection at a
time: a connection the browser opens and leaves without a request (a
speculative connect, a keep-alive) holds the only thread, so the next request
waits behind it and `shutdown()` waits for it. That is a candidate for
[B277], a Windows e2e worker that stopped for 420 s on the screencast test, and
it was in 35 servers of 18 files, each its own copy. A thread per connection,
and daemon threads, so neither a request nor the shutdown can be held.

⛔ A LISTEN QUEUE OF 128, BECAUSE A FULL QUEUE COSTS A PAGE 250 OR 500 MS.
The `socketserver` default is 5. A page that opens many connections together
fills that queue when the thread that does `accept` is slow: the test of the
bodies of the responses loads 100 scripts over HTTP/1.0, 6 at a time, a new
connection per script, and this server, in the process of the test, shares
the GIL with the server of the wrapper. A connect that finds the queue full
is retried by Windows after 250 ms and then after 500 ms, and the page reads
it in `connectStart`/`connectEnd` of the resource timing and in
`loadEventStart`. Measured on Windows with the binary of a candidate: with 5,
a connect of 250/500 ms in 4 runs of 5 of our browser and in 1 of 5 of retail
Firefox; with 128, 0 of 10. With the server in a process of its own, already 0
even with 5. 128 is the queue the sites of `tests/fakeweb` already have
(`sites.py`, `journey_site.py`). Every fake server of `tests/` takes it from `LISTEN_QUEUE`: the in-process SOCKS proxy that
listened with 16 was refused a connect on Windows, because a SYN that finds a full queue for about two seconds (two retries) gets a RST.

Same interface as the classes it replaces (`serve_forever`, `shutdown`,
`server_address`, the `with` block), so a test changes only its constructor.
Not `http.server.ThreadingHTTPServer`: its `server_bind` asks `getfqdn` for
the address, a reverse lookup that can take seconds on Windows.
"""
from __future__ import annotations

import socketserver

#: The listen queue of a real server. Every fake server of `tests/` listens with it, whatever it is made of (a socket or a `socketserver`
#: class): a full queue costs a connect 250 or 500 ms on Windows and, held for about 2 s, a refused connect.
LISTEN_QUEUE = 128


def taken_or_reset(open_connection, *args, **kwargs):
    """What ``open_connection`` gives, or None when the far end took the connection and reset it before the call came back.

    A real proxy has already answered success by then and closes the tunnel: a lab proxy does the same with None. Without this
    the answer depends on which of the RST and the return of ``connect`` comes first. A refused connect still raises.
    """
    try:
        return open_connection(*args, **kwargs)
    except ConnectionResetError:
        return None


class LocalServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    # What `http.server.HTTPServer` sets, for the tests that bind a port they
    # picked rather than 0.
    allow_reuse_address = True
    # The listen backlog: `socketserver` asks for 5, and a full queue costs a
    # page a connect of 250 or 500 ms (see the docstring of the module).
    request_queue_size = LISTEN_QUEUE

    def server_bind(self):
        """`server_name` and `server_port`, which `http.server.HTTPServer`
        gives and tests read, without its `getfqdn`."""
        socketserver.ThreadingTCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


__all__ = ["LISTEN_QUEUE", "LocalServer"]
