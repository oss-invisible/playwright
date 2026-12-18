"""WinDivert 2.2.2 through ctypes, for case A2 (the old flows of the home's router are dropped in silence) and the control that proves the silence happened.

    session = windivert.DropSession(directory)          # ``directory``: the folder of ``WinDivert.dll`` and ``WinDivert64.sys`` (the workflow extracts them after it checked the sha256 of the official zip)
    record = session.start(flows, local, remote)        # at the command: a sniffing handle, then a dropping handle, on the same filter
    ...
    record = session.stop()                             # the handles closed; the record of what the filter matched

THE FILTER is the 4-tuples of the old flows taken at the command: for each flow (``local`` address and port, ``remote`` address and port) both directions, in the form of ``tuple_filter``; with more flows than the filter language holds
(``MAX_FILTER_OBJECTS``) the form of ``port_filter`` (both addresses fixed, the ports of the flows in a set), and the record says which form was used.

TWO HANDLES. ``WINDIVERT_FLAG_DROP`` on the lower priority drops what the filter matches and never queues it. ``WINDIVERT_FLAG_SNIFF`` on the HIGHER priority sees each packet first, passes it on to the dropping handle, and a thread
reads it: the count of the packets the filter matched after the command, by direction, is the positive control of the silence. A count of 0 says the drop did not apply (the packets the filter names never went through the network
layer), and the rows of the case say so; they never pass in silence.

``DriverError`` when the library cannot be loaded or a handle cannot be opened (the message has the Windows error number); the case then says ``not measured: <the message>`` in every row of A2.
"""
from __future__ import annotations

import ctypes
import ipaddress
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

WINDIVERT_LAYER_NETWORK = 0
FLAG_SNIFF = 0x0001
FLAG_DROP = 0x0002
#: The handle of the sniffer sees a packet before the handle that drops it: the higher number is first (WinDivert's priority range is -30000 to 30000).
SNIFF_PRIORITY = 100
DROP_PRIORITY = 0
#: WinDivert refuses a filter of more than 256 objects (``WINDIVERT_FILTER_MAXLEN``); each comparison is one object.
MAX_FILTER_OBJECTS = 250
PACKET_BYTES = 65535
ADDRESS_BYTES = 80
#: ``WinDivertRecv`` on a handle that was shut down for reading: ``ERROR_NO_DATA`` (232). It ends the sniffer's loop.
ERROR_NO_DATA = 232
SHUTDOWN_RECV = 1
#: What the record keeps of the packets the sniffer saw: the first ``KEEP_PACKETS`` of them, one line each.
KEEP_PACKETS = 120
INVALID_HANDLE = 0xFFFFFFFFFFFFFFFF


class DriverError(RuntimeError):
    """The driver could not be loaded or a handle could not be opened."""


def _load(directory: Path) -> Any:
    dll = Path(directory) / "WinDivert.dll"
    if not dll.is_file():
        raise DriverError("WinDivert.dll is not in the folder %s" % directory)
    try:
        lib = ctypes.WinDLL(str(dll), use_last_error=True)       # type: ignore[attr-defined]
    except (OSError, AttributeError) as failure:
        raise DriverError("WinDivert.dll cannot be loaded: %s: %s" % (type(failure).__name__, failure)) from failure
    lib.WinDivertOpen.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int16, ctypes.c_uint64]
    lib.WinDivertOpen.restype = ctypes.c_void_p
    lib.WinDivertRecv.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint), ctypes.c_void_p]
    lib.WinDivertRecv.restype = ctypes.c_int
    lib.WinDivertShutdown.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.WinDivertShutdown.restype = ctypes.c_int
    lib.WinDivertClose.argtypes = [ctypes.c_void_p]
    lib.WinDivertClose.restype = ctypes.c_int
    lib.WinDivertHelperCompileFilter.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(ctypes.c_uint)]
    lib.WinDivertHelperCompileFilter.restype = ctypes.c_int
    return lib


def tuple_filter(flows: Sequence[Tuple[str, int, str, int]]) -> str:
    """The filter of the 4-tuples ``(local address, local port, remote address, remote port)``: each flow in both directions, TCP implied by the port fields."""
    parts = []
    for local, local_port, remote, remote_port in flows:
        parts.append("((ip.SrcAddr == %s and tcp.SrcPort == %d and ip.DstAddr == %s and tcp.DstPort == %d) or (ip.SrcAddr == %s and tcp.SrcPort == %d and ip.DstAddr == %s and tcp.DstPort == %d))"
                     % (local, local_port, remote, remote_port, remote, remote_port, local, local_port))
    return " or ".join(parts)


def port_filter(flows: Sequence[Tuple[str, int, str, int]]) -> str:
    """The filter of the same flows when they are too many for ``tuple_filter``: one local address, one remote address (every flow has them), the local ports in a set, in both directions."""
    local, remote = flows[0][0], flows[0][2]
    ports = " or ".join("tcp.SrcPort == %d or tcp.DstPort == %d" % (port, port) for _l, port, _r, _p in flows)
    return "tcp and ((ip.SrcAddr == %s and ip.DstAddr == %s) or (ip.SrcAddr == %s and ip.DstAddr == %s)) and (%s)" % (local, remote, remote, local, ports)


def filter_of(flows: Sequence[Tuple[str, int, str, int]]) -> Tuple[str, str]:
    """``(the filter, the form)``: ``tuple`` when it holds ``MAX_FILTER_OBJECTS`` comparisons or fewer, else ``ports``. Flows to two different remote addresses never take the second form (``ValueError``)."""
    if not flows:
        raise ValueError("no flow to name in the filter")
    if len(flows) * 8 <= MAX_FILTER_OBJECTS:
        return tuple_filter(flows), "tuple"
    if len({(local, remote) for local, _lp, remote, _rp in flows}) != 1:
        raise ValueError("too many flows for the 4-tuple form, and they do not share their two addresses")
    return port_filter(flows), "ports"


def _last_error() -> int:
    return ctypes.get_last_error()       # type: ignore[attr-defined]


class Sniffer(threading.Thread):
    """Reads every packet the sniffing handle is given and counts it by direction (``local`` to ``remote`` and back), with the flags of the TCP header, the bytes of payload and the time of the first and last one."""

    def __init__(self, lib: Any, handle: int, local: str, remote: str) -> None:
        super().__init__(name="windivert-sniffer", daemon=True)
        self._lib, self._handle, self._local = lib, handle, int(ipaddress.ip_address(local))
        self._names = {int(ipaddress.ip_address(local)): "local_to_remote", int(ipaddress.ip_address(remote)): "remote_to_local"}
        self.counts: Dict[str, Dict[str, Any]] = {name: {"packets": 0, "payload_bytes": 0, "syn": 0, "fin": 0, "rst": 0, "first_ms": None, "last_ms": None} for name in self._names.values()}
        self.other = 0
        self.loopback = 0
        self.outbound = 0
        self.packets: List[Dict[str, Any]] = []
        self.error: Optional[str] = None

    def run(self) -> None:
        packet = (ctypes.c_ubyte * PACKET_BYTES)()
        address = (ctypes.c_ubyte * ADDRESS_BYTES)()
        length = ctypes.c_uint(0)
        while True:
            ok = self._lib.WinDivertRecv(self._handle, ctypes.byref(packet), PACKET_BYTES, ctypes.byref(length), ctypes.byref(address))
            now = time.time() * 1000.0
            if not ok:
                code = _last_error()
                if code != ERROR_NO_DATA:
                    self.error = "WinDivertRecv failed with the Windows error %d" % code
                return
            self._count(bytes(packet[:length.value]), bytes(address[:12]), now)

    def _count(self, data: bytes, address: bytes, now: float) -> None:
        if len(data) < 20 or data[0] >> 4 != 4:
            self.other += 1
            return
        flags = int.from_bytes(address[8:12], "little")
        self.outbound += (flags >> 17) & 1
        self.loopback += (flags >> 18) & 1
        header = (data[0] & 15) * 4
        source = int.from_bytes(data[12:16], "big")
        destination = int.from_bytes(data[16:20], "big")
        name = self._names.get(source)
        if name is None or data[9] != 6 or len(data) < header + 20:
            self.other += 1
            return
        tcp_flags = data[header + 13]
        payload = max(0, int.from_bytes(data[2:4], "big") - header - (data[header + 12] >> 4) * 4)
        row = self.counts[name]
        row["packets"] += 1
        row["payload_bytes"] += payload
        row["syn"] += tcp_flags & 2 != 0
        row["fin"] += tcp_flags & 1 != 0
        row["rst"] += tcp_flags & 4 != 0
        row["first_ms"] = row["first_ms"] if row["first_ms"] is not None else now
        row["last_ms"] = now
        if len(self.packets) < KEEP_PACKETS:
            self.packets.append({"t_ms": now, "direction": name, "port": int.from_bytes(data[header:header + 2], "big") if source == self._local else int.from_bytes(data[header + 2:header + 4], "big"),
                                 "flags": tcp_flags, "payload": payload, "loopback": bool((flags >> 18) & 1), "outbound": bool((flags >> 17) & 1), "to": destination})


class DropSession:
    """The two handles of A2 and the record of what they matched. ``start`` opens them (the sniffer first), ``stop`` closes them and returns the record."""

    def __init__(self, directory: Path) -> None:
        self._directory = Path(directory)
        self._lib: Any = None
        self._sniff: Optional[int] = None
        self._drop: Optional[int] = None
        self._sniffer: Optional[Sniffer] = None
        self.record: Dict[str, Any] = {"driver": "WinDivert 2.2.2", "started_ms": None, "stopped_ms": None, "filter": None, "form": None, "flows": 0, "error": None}

    def probe(self) -> Optional[str]:
        """None when the driver loads and a sniffing handle opens on a filter that matches nothing (and is closed again), else the reason it does not: what A2 asks before it builds anything."""
        try:
            self._lib = _load(self._directory)
            self._sniff = self._open("false", SNIFF_PRIORITY, FLAG_SNIFF, "probe")
        except DriverError as failure:
            return str(failure)
        self._lib.WinDivertClose(self._sniff)
        self._sniff = None
        return None

    def _open(self, filter_text: str, priority: int, flags: int, what: str) -> int:
        handle = self._lib.WinDivertOpen(filter_text.encode("ascii"), WINDIVERT_LAYER_NETWORK, priority, flags)
        if handle is None or handle == INVALID_HANDLE or handle == 0:
            raise DriverError("WinDivertOpen (%s) failed with the Windows error %d" % (what, _last_error()))
        return int(handle)

    def start(self, flows: Sequence[Tuple[str, int, str, int]], local: str, remote: str) -> Dict[str, Any]:
        """Opens the handles on the filter of ``flows`` (``local`` and ``remote``: the two addresses the sniffer tells the directions by). ``DriverError`` (the record has the message) when the driver does not load or the filter is refused."""
        try:
            self._lib = _load(self._directory)
            text, form = filter_of(flows)
            self.record.update({"filter": text, "form": form, "flows": len(flows)})
            message = ctypes.c_char_p()
            position = ctypes.c_uint(0)
            buffer = ctypes.create_string_buffer(16384)
            if not self._lib.WinDivertHelperCompileFilter(text.encode("ascii"), WINDIVERT_LAYER_NETWORK, buffer, 16384, ctypes.byref(message), ctypes.byref(position)):
                raise DriverError("the filter was refused at %d: %s" % (position.value, message.value.decode("ascii", "replace") if message.value else "no message"))
            self._sniff = self._open(text, SNIFF_PRIORITY, FLAG_SNIFF, "sniff")
            self._sniffer = Sniffer(self._lib, self._sniff, local, remote)
            self._sniffer.start()
            self._drop = self._open(text, DROP_PRIORITY, FLAG_DROP, "drop")
            self.record["started_ms"] = time.time() * 1000.0
        except (DriverError, ValueError) as failure:
            self.record["error"] = str(failure)
            self.stop()
            raise DriverError(str(failure)) from failure
        return self.record

    def stop(self) -> Dict[str, Any]:
        """The handles closed (the dropping one first: the packets flow again, then the sniffer is shut down for reading and closed), and the record with the counts. Safe to call twice."""
        if self._lib is not None:
            if self._drop is not None:
                self._lib.WinDivertClose(self._drop)
                self._drop = None
            if self._sniff is not None:
                self._lib.WinDivertShutdown(self._sniff, SHUTDOWN_RECV)
                if self._sniffer is not None:
                    self._sniffer.join(30)
                self._lib.WinDivertClose(self._sniff)
                self._sniff = None
        if self._sniffer is not None and self.record["stopped_ms"] is None:
            sniffer = self._sniffer
            self.record["stopped_ms"] = time.time() * 1000.0
            self.record.update({"matched": sniffer.counts, "matched_packets": sum(row["packets"] for row in sniffer.counts.values()), "outbound_flag": sniffer.outbound, "loopback_flag": sniffer.loopback,
                                "unparsed": sniffer.other, "sniffer_error": sniffer.error, "first_packets": sniffer.packets})
        return self.record

    def matched(self) -> int:
        """How many packets the filter has matched so far (0 before the sniffer saw one, or when it never started)."""
        return sum(row["packets"] for row in self._sniffer.counts.values()) if self._sniffer is not None else 0
