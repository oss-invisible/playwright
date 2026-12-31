"""What goes with an object is read from what lies under it, never by walking everything the server keeps (F589).

A page that closes, a handle let go, a route answered and a batch of the collector each ask what lies under them. Walked, the registry of a session that has lived for long
was read from end to end each time, twice for a frame: twenty frames cost 11 ms of the process of the client at the first navigations of a tab and 52 at the fortieth (run 52805337350 of
oss-invisible/playwright), with 2,500 objects kept.

Known-bad: `descendants_of` or `dispose_many` over `_objects.values()` turns the first test red; a row that `register`, `adopt` or `unregister` does not write turns the second red;
a second place that writes `parent` turns the last red.
"""
from __future__ import annotations

import ast
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler import dispatcher
from invisible_playwright._juggler.dispatcher import Dispatcher, Server

pytestmark = pytest.mark.unit


class _Read(dict):
    """A table of the registry that counts how many times it is read from end to end."""

    whole = 0

    def _counted(self, read):
        self.whole += 1
        return read()

    def __iter__(self):
        return self._counted(super().__iter__)

    def keys(self):
        return self._counted(super().keys)

    def values(self):
        return self._counted(super().values)

    def items(self):
        return self._counted(super().items)


@pytest.fixture
def server():
    made = Server()
    made.messages = []
    made.attach(SimpleNamespace(emit_message=made.messages.append))
    made.gc_min_age = 0.0
    return made


def _session(server: Server) -> SimpleNamespace:
    """A context with a page, its frames and a handle in each, beside a thousand requests kept from the pages before."""
    context = Dispatcher(server, None)
    page = Dispatcher(server, context)
    for _ in range(1000):
        Dispatcher(server, page)
    frames = [Dispatcher(server, page) for _ in range(20)]
    handles = [Dispatcher(server, frame) for frame in frames]
    server._buckets = {bucket: _Read(members) for bucket, members in server._buckets.items()}
    for table in _TABLES & set(vars(server)):
        setattr(server, table, _Read(getattr(server, table)))
    return SimpleNamespace(context=context, page=page, frames=frames, handles=handles)


#: The tables of the registry: every object, every bucket, and what is under each object, which the server that walked did not have.
_TABLES = {"_objects", "_buckets", "_below"}


def _read_whole(server: Server) -> int:
    """How many times a table of the registry, or a bucket, was read from end to end."""
    tables = [getattr(server, table) for table in _TABLES & set(vars(server))]
    return sum(table.whole for table in (*tables, *dict.values(server._buckets)))


@pytest.mark.parametrize("goes, left", [
    (lambda server, s: [server.dispose_many(server.descendants_of(frame), None) for frame in s.frames], 1022),      # what lies under each frame goes and the frame stays (a removed frame keeps its handles, `FrameDispatcher.detach`)
    (lambda server, s: [handle.dispose() for handle in s.handles], 1022),
    (lambda server, s: server.dispose_many(s.frames, "gc"), 1002),
    (lambda server, s: s.page.dispose(), 1),
    (lambda server, s: s.context.dispose(), 0),
], ids=["what lies under twenty frames", "twenty handles", "a batch of the collector", "a page", "a context"])
def test_what_goes_reads_no_other_object_of_the_session(server, goes, left):
    session = _session(server)
    goes(server, session)
    read, kept = _read_whole(server), len(server._objects)
    assert read == 0, "the whole registry was read %d times" % read
    assert kept == left
    empty = [guid for guid, below in dict.items(server._below) if not below]
    assert not empty and (left or not dict.__len__(server._below)), "a row is left for an object with nothing under it: %s" % empty[:3]


def _by_their_parents(server: Server, obj: Dispatcher) -> set:
    """The same question asked the long way: every registered object whose chain of parents reaches ``obj``."""
    found = set()
    for one in server._objects.values():
        above = one.parent
        while above is not None and above is not obj:
            above = above.parent
        if above is obj:
            found.add(one.guid)
    return found


def test_what_an_object_holds_below_it_is_what_its_parents_say(server):
    """Registered, adopted, let go in any order: the two answers are the same, and a parent comes before what lies below it."""
    chance = random.Random(589)
    alive = [Dispatcher(server, None)]
    for _step in range(600):
        act, one = chance.random(), chance.choice(alive)
        if act < 0.6 or len(alive) < 5:
            alive.append(Dispatcher(server, one))
        elif act < 0.8:
            below = {o.guid for o in server.descendants_of(one)} | {one.guid}
            homes = [o for o in alive if o.guid not in below]
            if homes and one.parent is not None:
                server.adopt(one, chance.choice(homes))
        elif one.parent is not None:
            one.dispose()
            alive = [o for o in alive if not o.disposed]
        asked = chance.choice(alive)
        told = [o.guid for o in server.descendants_of(asked)]
        assert len(told) == len(set(told)) and set(told) == _by_their_parents(server, asked)
        assert all(o.parent is asked or told.index(o.parent.guid) < told.index(o.guid) for o in server.descendants_of(asked))


def test_what_lies_below_is_told_in_the_order_playwright_lets_it_go(server):
    """An object, then what lies below it, then the next one of the same parent."""
    top = Dispatcher(server, None)
    first, second = Dispatcher(server, top), Dispatcher(server, top)
    of_second, of_first = Dispatcher(server, second), Dispatcher(server, first)
    assert server.descendants_of(top) == [first, of_first, second, of_second]


def test_the_parent_of_an_object_changes_in_one_place():
    """`parent` is written where an object is made and in `Server.adopt`, and nowhere else: a second place would leave an object under the parent it had."""
    folder = Path(dispatcher.__file__).parent
    written = []
    for path in sorted(folder.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr == "parent" and isinstance(node.ctx, ast.Store):
                written.append((path.name, ast.unparse(node)))
    assert written == [("dispatcher.py", "self.parent"), ("dispatcher.py", "child.parent"), ("server.py", "self.parent")], written
