"""TCP_NODELAY on the TCP sockets that only OUR browser's runs traverse in the dual-stack lab, as the real servers the lab imitates set it.

Retail runs directly, without the relay of a proxy, without the session DoH and without the echo the core asks for its exit; ours goes through them. A socket of the lab that keeps
Nagle's algorithm shows, on Linux, a stall of 40 ms (Nagle and the delayed ACK of the peer) on small writes made back to back, which the real server does not have. What the real servers do:

* Firefox, client side, sets NoDelay on every socket: ``netwerk/base/nsSocketTransport2.cpp:1504-1509`` (``nsSocketTransport::InitiateSocket``, outgoing) and ``:912-919``
  (``InitWithConnectedSocket``), FIREFOX_159_0_RELEASE.
* Go ``net`` (DoH servers and SOCKS5 proxies written in Go): ``src/net/tcpsock.go`` (go1.25.0), ``newTCPConn`` calls ``setNoDelay(fd, true)`` at :290; the doc of ``TCPConn.SetNoDelay`` at :261:
  "The default is true (no delay)".
* nginx stream (a TCP proxy): ``tcp_nodelay`` is on by default (``src/stream/ngx_stream_core_module.c:755``), set on the client connection (``:454``) and on the proxied connection
  (``ngx_stream_proxy_module.c:795``); https://nginx.org/en/docs/stream/ngx_stream_core_module.html#tcp_nodelay: "enabled for both client and proxied server connections". nginx http has it on too.
* Squid (an HTTP proxy): ``src/comm.cc:535-537`` (SQUID_6_10, ``comm_apply_flags``) sets TCP_NODELAY on every SOCK_STREAM socket it opens.

``no_delay(sock)`` sets it on a TCP socket (AF_INET or AF_INET6, SOCK_STREAM) and leaves any other socket alone (the AF_UNIX pair a gateway hands over on Linux). A refusal of ``setsockopt`` on a TCP socket
is raised: a lab whose socket kept Nagle's algorithm would measure a delay that is not the product's.
"""
from __future__ import annotations

import socket


def no_delay(sock: socket.socket) -> None:
    """Set TCP_NODELAY on ``sock`` when it is a TCP socket; any other socket is left as it is."""
    if sock.family in (socket.AF_INET, socket.AF_INET6) and sock.type == socket.SOCK_STREAM:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
