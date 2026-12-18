"""The WebRTC peer of the network-change measure: a lab peer built with aiortc that answers the browser's offers through the page server's signalling and writes down what it sees.

    peer = Peer(events, address, expose)         # ``address``: the lab address the peer's candidate is on; ``expose(tag, port)`` -> ``(address, port)``: where the browser must send its checks to reach that port
    peer.start()                                 # ``PeerError`` when aiortc cannot be imported
    answer_sdp = peer.answer(tag, offer_sdp)     # called by the page server's thread; the answer holds ONE candidate, the one ``expose`` returned
    peer.stop()

THE CANDIDATE. aiortc gathers a host candidate for every address of the machine; the answer keeps only the one on ``address`` and states, as that candidate's address and port, what ``expose`` says: in case A the relay's UDP route to the
peer (so that the browser's checks cross the relay and the peer sees them from the relay's exit), in case B the peer's own address. The offer's candidates that are ``.local`` names (the browser hides its addresses behind mDNS) are
removed before aiortc reads it: they cannot be resolved here, and the peer learns the browser's real address from the first check it receives (a peer-reflexive candidate).

WHAT IT WRITES: ``peer_state`` (connection and ICE states of each peer connection, with the time), ``peer_datachannel``, and ``peer_stun`` for every STUN message that reaches one of its sockets (source address and port, message type):
the source the peer sees of each check. If the hook on the ICE socket cannot be put in place the case says so (``hook_error``) and reads the relay's record of the address each datagram left from instead.
"""
from __future__ import annotations

import asyncio
import re
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from events import Events

CANDIDATE = re.compile(r"^a=candidate:(?P<foundation>\S+) (?P<component>\d+) (?P<transport>\S+) (?P<priority>\d+) (?P<address>\S+) (?P<port>\d+) typ (?P<kind>\S+)")
#: Hang guards, never a pace.
ANSWER_GUARD_S = 90.0
STOP_GUARD_S = 30.0
MAGIC_COOKIE = b"\x21\x12\xa4\x42"


class PeerError(RuntimeError):
    """The peer cannot be built or cannot answer."""


def without_local_names(sdp: str) -> str:
    """The offer without the candidates whose address is an mDNS name (``<uuid>.local``)."""
    return "\r\n".join(line for line in sdp.splitlines() if not (line.startswith("a=candidate:") and ".local " in line)) + "\r\n"


def answer_with_one_candidate(sdp: str, address: str, expose: Callable[[int], Tuple[str, int]]) -> Tuple[str, int, Tuple[str, int]]:
    """``(the answer with the single candidate, the port the peer listens at, what the browser is told)``. ``PeerError`` when the peer gathered no candidate on ``address``."""
    lines = sdp.splitlines()
    chosen: Optional[int] = None
    for line in lines:
        found = CANDIDATE.match(line)
        if found and found.group("address") == address and found.group("transport").lower() == "udp" and found.group("component") == "1":
            chosen = int(found.group("port"))
            break
    if chosen is None:
        raise PeerError("the peer gathered no UDP candidate on %s: %s" % (address, [line for line in lines if line.startswith("a=candidate:")][:6]))
    public_address, public_port = expose(chosen)
    out: List[str] = []
    for line in lines:
        if line.startswith("a=candidate:") or line.startswith("a=end-of-candidates"):
            continue
        if line.startswith("c=IN IP4 "):
            line = "c=IN IP4 %s" % public_address
        out.append(line)
        if line.startswith("a=ice-pwd:"):
            out.append("a=candidate:1 1 udp 2130706431 %s %d typ host" % (public_address, public_port))
    return "\r\n".join(out) + "\r\n", chosen, (public_address, public_port)


class Peer:
    def __init__(self, events: Events, address: str, expose: Callable[[str, int], Tuple[str, int]]) -> None:
        self.events, self.address, self._expose = events, address, expose
        self.hook_error: Optional[str] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._pcs: Dict[str, Any] = {}

    def start(self) -> None:
        try:
            import aiortc  # noqa: F401
        except ImportError as failure:
            raise PeerError("aiortc cannot be imported: %s" % failure) from failure
        self.hook_error = self._hook_stun()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, name="peer-loop", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        assert self._loop is not None
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()
        self._loop.close()

    def _hook_stun(self) -> Optional[str]:
        """Every STUN message that reaches an ICE socket of aioice is written down before aioice handles it. None when the hook is in place, else the reason it is not."""
        try:
            import aioice.ice as ice

            original = ice.StunProtocol.datagram_received
        except (ImportError, AttributeError) as failure:
            return "aioice.ice.StunProtocol.datagram_received cannot be hooked: %s: %s" % (type(failure).__name__, failure)
        events = self.events

        def datagram_received(protocol: Any, data: Any, addr: Any) -> Any:
            if isinstance(data, (bytes, bytearray)) and len(data) >= 20 and bytes(data[4:8]) == MAGIC_COOKIE:
                events.add("peer_stun", src="%s:%d" % (addr[0], addr[1]), message_type=int.from_bytes(bytes(data[0:2]), "big"), bytes=len(data))
            return original(protocol, data, addr)

        ice.StunProtocol.datagram_received = datagram_received
        return None

    def answer(self, tag: str, offer_sdp: str) -> str:
        if self._loop is None:
            raise PeerError("the peer is not started")
        future = asyncio.run_coroutine_threadsafe(self._answer(tag, offer_sdp), self._loop)
        return future.result(ANSWER_GUARD_S)

    async def _answer(self, tag: str, offer_sdp: str) -> str:
        from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription

        pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        self._pcs[tag] = pc
        events = self.events

        @pc.on("connectionstatechange")
        def on_connection() -> None:
            events.add("peer_state", tag=tag, what="connection", state=pc.connectionState)

        @pc.on("iceconnectionstatechange")
        def on_ice() -> None:
            events.add("peer_state", tag=tag, what="ice", state=pc.iceConnectionState)

        @pc.on("datachannel")
        def on_channel(channel: Any) -> None:
            events.add("peer_datachannel", tag=tag, label=channel.label)

            @channel.on("close")
            def on_close() -> None:
                events.add("peer_datachannel_close", tag=tag, label=channel.label)

        await pc.setRemoteDescription(RTCSessionDescription(sdp=without_local_names(offer_sdp), type="offer"))
        await pc.setLocalDescription(await pc.createAnswer())
        answer, port, exposed = answer_with_one_candidate(pc.localDescription.sdp, self.address, lambda local_port: self._expose(tag, local_port))
        events.add("peer_answer", tag=tag, listens_at="%s:%d" % (self.address, port), told_to_browser="%s:%d" % exposed)
        return answer

    def stop(self) -> None:
        if self._loop is None:
            return

        async def close_all() -> None:
            for pc in list(self._pcs.values()):
                try:
                    await pc.close()
                except Exception:      # noqa: BLE001 - a connection that does not close is left; the loop stops anyway
                    pass

        try:
            asyncio.run_coroutine_threadsafe(close_all(), self._loop).result(STOP_GUARD_S)
        except Exception:      # noqa: BLE001
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread is not None:
            self._thread.join(STOP_GUARD_S)
        self._loop = None
