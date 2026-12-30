"""The two functions of the server as the package has them today, which walk every object it keeps, put back on one server; the package under test has them corrected."""
from __future__ import annotations

import types
from typing import Optional

SERVERS = []


def watch():
    """Every server made from now on is in ``SERVERS``, the newest last."""
    from invisible_playwright._juggler import dispatcher

    real = dispatcher.Server.__init__

    def made(self, *args, **more):
        real(self, *args, **more)
        SERVERS.append(self)

    dispatcher.Server.__init__ = made


def descendants_of(self, obj) -> list:
    """As the package has it today."""
    with self._lock:
        everything = list(self._objects.values())
    out = []
    for candidate in everything:
        walker = candidate.parent
        seen = set()
        while walker is not None and id(walker) not in seen:
            if walker is obj:
                out.append(candidate)
                break
            seen.add(id(walker))
            walker = walker.parent
    return out


def dispose_many(self, victims: list, reason: Optional[str]) -> None:
    """As the package has it today."""
    ids = {id(v) for v in victims}
    params = {"reason": reason} if reason else {}
    told = []
    cascade = []
    with self._tree_lock:
        for victim in victims:
            walker, covered = victim.parent, False
            while walker is not None:
                if id(walker) in ids:
                    covered = True
                    break
                walker = walker.parent
            if covered or victim.disposed:
                continue
            victim.disposed = True
            self.send_up({"guid": victim.guid, "method": "__dispose__", "params": params})
            self.unregister(victim)
            told.append(victim)
        with self._lock:
            everything = list(self._objects.values())
        for candidate in everything:
            walker, seen = candidate.parent, set()
            while walker is not None and id(walker) not in seen:
                if id(walker) in ids:
                    candidate.disposed = True
                    cascade.append(candidate)
                    break
                seen.add(id(walker))
                walker = walker.parent
    for victim in told:
        victim.released()
    for candidate in cascade:
        self.unregister(candidate)
        candidate.released()


def as_published(server):
    server.descendants_of = types.MethodType(descendants_of, server)
    server.dispose_many = types.MethodType(dispose_many, server)
