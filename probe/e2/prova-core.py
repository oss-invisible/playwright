"""The real core (invisible_core.juggler.injected) against an engine of ours: a wait for a world whose ask was answered by the document that left,
whose world is told and ends before the waiting thread looks, and a next document nobody asked anything of, which says only its commit.
    python -X utf8 -I prova-core.py <folder with invisible_core>      red on d2a1b131, green with core-documents.patch
"""
import sys
import threading
sys.path.insert(0, sys.argv[1])
from invisible_core.juggler.connection import EventListeners  # noqa: E402
from invisible_core.juggler.injected import UTILITY_WORLD, InjectedScript  # noqa: E402

S, F = "S1", "mainframe-1"


class Reply:
    def outcome(self):
        return ({"executionContextId": "c1"}, 0)

    def closed(self):
        return False


class Engine(EventListeners):
    def __init__(self):
        super().__init__()
        self.asks, self.arrived = [], threading.Semaphore(0)

    def post(self, method, params=None, session=None, on_done=None):
        self.asks.append(on_done)
        self.arrived.release()

    def says(self, method, **params):
        self.dispatch_event(method, params, S)


def run(name, before):
    engine = Engine()
    injected = InjectedScript(engine, S)
    # a document the client knows, as of every page but the first
    engine.says("Page.navigationCommitted", frameId=F, navigationId="nav-1", url="http://h/first")
    engine.says("Runtime.executionContextCreated", executionContextId="c-", auxData={"frameId": F, "name": ""})
    got = []

    def wait():
        try:
            got.append(injected.context_id(F, timeout=3.0))
        except TimeoutError as error:
            got.append(str(error))

    waiting = threading.Thread(target=wait, daemon=True)
    waiting.start()
    engine.arrived.acquire(timeout=2)
    before(engine, injected)
    engine.says("Runtime.executionContextsCleared")
    engine.says("Page.navigationCommitted", frameId=F, navigationId="nav-2", url="http://h/landed")
    asked = engine.arrived.acquire(timeout=1)
    if asked:
        engine.says("Runtime.executionContextCreated", executionContextId="c9", auxData={"frameId": F, "name": UTILITY_WORLD})
    waiting.join(4)
    ok = got == ["c9"]
    print(("ok   " if ok else "BAD  ") + name + ("" if ok else ": %s (asks sent: %d)" % (got, len(engine.asks))))
    return ok


def only_answered(engine, injected):
    """The world the answer names is told to nobody."""
    engine.asks[0](Reply())


def gone_before_the_look(engine, injected):
    """The world is told and ends while the waiting thread has not run: the guard is held over the whole of it, as a slow machine does."""
    engine.says("Runtime.executionContextCreated", executionContextId="c0", auxData={"frameId": F, "name": ""})
    engine.arrived.acquire(timeout=0.3)          # the core of before asks again at a main world
    with injected._contexts_changed:
        engine.says("Runtime.executionContextCreated", executionContextId="c1", auxData={"frameId": F, "name": UTILITY_WORLD})
        for answer in engine.asks:
            answer(Reply())
        injected.contexts.clear()


oks = [run("a document that only commits is asked again", only_answered),
       run("so is one that commits after a world that came and went unseen", gone_before_the_look)]
sys.exit(0 if all(oks) else 1)
