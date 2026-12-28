"""The client calls a handler with as many arguments as it declares, and asked
inspect.signature at every event to know how many. A page that loads two hundred
resources under a script that listens pays for that several hundred times (F545).

What is asserted is how many times the signature is read, never a time, and that
every shape of handler still receives what it received before.
"""
import functools
import gc
import inspect
import weakref

import pytest

from invisible_playwright._pw._impl._impl_to_api_mapping import ImplToApiMapping

EVENTS = 1000


@pytest.fixture
def reads(monkeypatch):
    seen = []
    real = inspect.signature

    def counting(obj, *args, **kwargs):
        seen.append(obj)
        return real(obj, *args, **kwargs)

    monkeypatch.setattr(inspect, "signature", counting)
    return seen


def _wrap(handler):
    return ImplToApiMapping().wrap_handler(handler)


class _Listener:
    def __init__(self):
        self.got = []

    def on_event(self, first):
        self.got.append((first,))


def _decorated(got):
    def decorator(function):
        @functools.wraps(function)
        def outer(*args):
            return function(*args)

        return outer

    @decorator
    def handler(first):
        got.append((first,))

    return handler


def _plain(got):
    def handler(first):
        got.append((first,))

    return handler


def _no_parameter(got):
    return lambda: got.append(())


def _two_and_a_keyword(got):
    def handler(first, second="default", *, third="untouched"):
        got.append((first, second, third))

    return handler


def _varargs(got):
    def handler(*args):
        got.append(args)

    return handler


@pytest.mark.parametrize(
    "make, received",
    [
        (_plain, ("a",)),
        (_no_parameter, ()),
        (_two_and_a_keyword, ("a", "b", "untouched")),
        (_varargs, ("a", "b", "c")),
        (_decorated, ("a",)),
    ],
)
def test_the_signature_of_a_function_is_read_once_for_a_thousand_events(make, received, reads):
    got = []
    wrapper = _wrap(make(got))
    for _ in range(EVENTS):
        wrapper("a", "b", "c")
    assert got == [received] * EVENTS
    assert len(reads) == 1


def test_the_signature_of_a_method_is_read_once_and_each_object_keeps_its_own(reads):
    first, second = _Listener(), _Listener()
    mapping = ImplToApiMapping()
    wrappers = [mapping.wrap_handler(first.on_event), mapping.wrap_handler(second.on_event)]
    for _ in range(EVENTS):
        wrappers[0]("a", "b")
        wrappers[1]("c", "d")
    assert first.got == [("a",)] * EVENTS
    assert second.got == [("c",)] * EVENTS
    assert len(reads) == 2
    assert mapping.wrap_handler(first.on_event) is wrappers[0]


def test_two_partials_of_one_function_each_get_their_own_arguments():
    got = []

    def handler(tag, *rest):
        got.append((tag, *rest))

    def pair(tag, first, second):
        got.append((tag, first, second))

    open_ended = functools.partial(handler, "open")
    closed = functools.partial(pair, "closed")
    mapping = ImplToApiMapping()
    wrappers = [mapping.wrap_handler(open_ended), mapping.wrap_handler(closed)]
    for _ in range(2):
        for wrapper in wrappers:
            wrapper("a", "b", "c")
    assert got == [("open", "a", "b", "c"), ("closed", "a", "b")] * 2


def test_a_callable_object_that_changes_its_parameters_is_read_again():
    got = []

    class Handler:
        def __call__(self, first):
            got.append((first,))

    handler = Handler()
    wrapper = _wrap(handler)
    wrapper("a", "b")

    def replaced(self, first, second):
        got.append((first, second))

    Handler.__call__ = replaced
    wrapper("a", "b")
    assert got == [("a",), ("a", "b")]


@pytest.mark.parametrize("decorated", [False, True])
def test_a_function_whose_code_is_replaced_is_read_again(decorated, reads):
    """An auto-reloader replaces the code of the function that is registered."""
    got = []

    def one(first):
        got.append((first,))

    def two(first, second):
        got.append((first, second))

    handler = functools.wraps(one)(lambda *args: one(*args)) if decorated else one
    wrapper = _wrap(handler)
    wrapper("a", "b")
    assert two.__code__.co_freevars == one.__code__.co_freevars
    one.__code__ = two.__code__
    wrapper("a", "b")
    wrapper("a", "b")
    assert got == [("a",), ("a", "b"), ("a", "b")]
    assert len(reads) == 2


def test_a_signature_set_by_hand_after_the_first_event_is_read_again():
    got = []

    def handler(*args):
        got.append(args)

    wrapper = _wrap(handler)
    wrapper("a", "b")
    handler.__signature__ = inspect.Signature(
        [inspect.Parameter("only", inspect.Parameter.POSITIONAL_ONLY)]
    )
    wrapper("a", "b")
    assert got == [("a", "b"), ("a",)]


def test_a_handler_that_takes_the_place_of_a_dead_one_gets_its_own_arguments():
    """Nothing is kept by id: a new function often gets the address of a dead one."""
    mapping = ImplToApiMapping()
    for count in [1, 3, 0, 2] * 20:
        got = []
        namespace = {"got": got}
        names = ", ".join(f"a{i}" for i in range(count))
        exec(f"def handler({names}): got.append(len([{names}]))", namespace)
        mapping.wrap_handler(namespace.pop("handler"))(1, 2, 3)
        assert got == [count]
        gc.collect(0)


@pytest.mark.parametrize("shape", ["function", "method", "partial"])
def test_a_handler_nobody_holds_is_freed_with_its_wrapper(shape):
    mapping = ImplToApiMapping()
    if shape == "method":
        owner = _Listener()
        handler = owner.on_event
    else:
        def owner(first):
            return first

        if shape == "partial":
            owner = functools.partial(owner)
        handler = owner
    wrapper = mapping.wrap_handler(handler)
    wrapper("a")
    watched = [weakref.ref(owner), weakref.ref(wrapper)]
    del owner, handler, wrapper
    gc.collect()
    assert [ref() for ref in watched] == [None, None]
