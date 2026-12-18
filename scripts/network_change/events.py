"""The one record of what the lab's own servers saw: a list of events, each with the time it happened (epoch milliseconds, the clock the page and the harness read too), a ``kind`` and the fields of the kind.

    events = Events(path)
    events.add("srv_request", conn=3, path="/ping")      # thread-safe; also written as one JSON line, flushed
    events.since(index)                                   # the events from a position on (a position is a count)

The kinds are prefixed by who wrote them: ``srv_`` the page server, ``h3_`` its HTTP/3 endpoint, ``stun_`` its STUN, ``relay_`` the relay, ``peer_`` the WebRTC peer, ``hole_`` the UDP port nothing answers, ``drop_`` the driver.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


def now_ms() -> float:
    return time.time() * 1000.0


class Events:
    def __init__(self, path: Optional[Path] = None) -> None:
        self._lock = threading.Lock()
        self._items: List[Dict[str, Any]] = []
        self._file = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(path, "w", encoding="utf-8")

    def add(self, kind: str, **fields: Any) -> Dict[str, Any]:
        item: Dict[str, Any] = {"t": now_ms(), "kind": kind}
        item.update(fields)
        with self._lock:
            item["n"] = len(self._items)
            self._items.append(item)
            if self._file is not None:
                self._file.write(json.dumps(item, sort_keys=True, default=str) + "\n")
                self._file.flush()
        return item

    def count(self) -> int:
        with self._lock:
            return len(self._items)

    def since(self, index: int = 0) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._items[index:])

    def of(self, *kinds: str, since: int = 0) -> List[Dict[str, Any]]:
        return [item for item in self.since(since) if item["kind"] in kinds]

    def close(self) -> None:
        with self._lock:
            if self._file is not None:
                self._file.close()
                self._file = None
