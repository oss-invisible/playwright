"""Every argument of every method of the client, put on the wire, is a word the server knows (no browser here).

`params.py` refuses a name no served protocol has: it is what a newer client sends. The served client itself writes names the protocol does not have (the
title of a call in its log, `polling` beside `pollingInterval`, `contentType` and `json` after it folded them into headers and body, `noWaitAfter` where it
documents no effect), Playwright's own server drops them, and so `mouse.dblclick()`, `locator.clear()`, `wait_for_function(polling=)` and
`route.fulfill(json=)` were refused. Here each client method that sends a command of the table is run with every argument set, against a channel that
records, and nothing it wrote may be a name the table does not know.

Known-bad input: an entry taken out of a `wire` group is red with the method and the name; an entry no method writes any more is red too.
"""
from __future__ import annotations

import ast
import asyncio
import functools
import importlib
import inspect
import os
from pathlib import Path

import pytest

from invisible_playwright._juggler import params
from invisible_playwright._pw import _impl
from invisible_playwright._pw._impl._api_structures import FrameExpectOptions
from invisible_playwright._pw._impl._browser_type import BrowserType

pytestmark = pytest.mark.unit

_SENDS = ("send", "send_return_as_dict", "send_no_reply")
_COMMANDS = {method for commands in params.COMMANDS.values() for method in commands}

#: A class of the client that is not a type of the protocol: whose object its channel is.
_CHANNEL_OF = {
    "ChannelOwner": ("BrowserContext", "Page"), "Keyboard": ("Page",), "Locator": ("Frame",), "Mouse": ("Page",),
    "RootChannelOwner": ("Root",), "Screencast": ("Page",), "Selectors": ("BrowserContext",), "WebStorage": ("Page",),
}
#: Classes whose messages reach no object of this server.
_NOT_SERVED = {"APIRequestContext", "JsonPipeTransport", "Worker"}


class _Any:
    """Stands for whatever a method of the client holds: every attribute, call, await and item is another one, and what is sent through it is recorded.

    A function given to a call is run (the client wraps a send in one), and `state` is what a method reads before it decides to send."""

    def __init__(self, sent: list, **state) -> None:
        self._sent = sent
        self.__dict__.update(state)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name in _SENDS:
            return functools.partial(self._record, name)
        if name == "_prepare_browser_context_params":
            return functools.partial(BrowserType._prepare_browser_context_params, self)
        return _Any(self._sent)

    def _record(self, kind, method, *rest, **named):
        # `send(method, timeout_calculator, params)`; `send_no_reply` has the same order.
        message = rest[1] if len(rest) > 1 else named.get("params")
        assert len(self._sent) < 50, "%s is sent again and again: the method waits for an answer no channel gives here" % method
        self._sent.append((method, dict(message or {})))
        answer = _Any(self._sent)
        return answer if kind == "send_no_reply" else _answered(answer)

    def __call__(self, *args, **kwargs):
        for argument in args:
            if inspect.isfunction(argument):
                return argument()
        return _Any(self._sent)

    def __await__(self):
        yield
        return _Any(self._sent)

    def __aenter__(self):
        return _answered(self)

    def __aexit__(self, *failure):
        return _answered(False)

    def __iter__(self):
        return iter(())

    def __getitem__(self, key):
        return _Any(self._sent)

    def __setitem__(self, key, value):
        pass

    def __contains__(self, item):
        return False


async def _answered(value):
    await asyncio.sleep(0)  # a method that loops on the answers is stopped by the deadline of its run
    return value


#: A value for each argument name, one that asks for something (`params._asks`). A new argument of the client is red until it has one here.
_VALUES = {
    "acceptDownloads": True, "animations": "disabled", "arg": 1, "args": ["-x"], "artifactsDir": "a", "attributeName": "data-testid",
    "baseURL": "http://a/", "body": "b", "boxes": True, "button": "left", "bypassCSP": True, "callback": print, "caret": "hide", "channel": "c",
    "chromiumSandbox": True, "clickCount": 2, "clientCertificates": [{"origin": "https://a"}], "clip": {"x": 1, "y": 1, "width": 1, "height": 1},
    "colorScheme": "dark", "content": "c", "contentType": "text/plain", "contrast": "more", "cookies": [{"name": "a", "value": "b", "url": "http://a/"}],
    "defaultBrowserType": "firefox", "delay": 1, "deltaX": 1, "deltaY": 1, "depth": 1, "deviceScaleFactor": 2, "domain": "a", "downloadsPath": "d",
    "element": None, "enabled": True, "env": {"A": "b"}, "errorCode": "failed", "event": "request", "eventInit": {"a": 1}, "executablePath": "e",
    "expression": "1", "extraHTTPHeaders": {"a": "b"}, "file_path": "f.zip", "files": {"name": "a", "mimeType": "text/plain", "buffer": b"a"},
    "filter": "all", "firefoxUserPrefs": {"a": 1}, "force": True, "forcedColors": "active", "fps": 1, "frames": [], "fullPage": True, "func": print,
    "geolocation": {"latitude": 1, "longitude": 1}, "handleSIGHUP": True, "handleSIGINT": True, "handleSIGTERM": True, "hasTouch": True,
    "headers": {"a": "b"}, "headless": True, "html": "<p>", "httpCredentials": {"username": "a", "password": "b"}, "id": "i",
    "ignoreDefaultArgs": True, "ignoreHTTPSErrors": True, "index": 1, "indexedDB": True, "isMobile": True, "is_fallback": True,
    "javaScriptEnabled": True, "json": {"a": 1}, "key": "a", "label": "l", "locale": "en-US", "mask": [], "maskColor": "red", "media": "print",
    "mode": "ai", "modifiers": ["Shift"], "name": "n", "noViewport": True, "noWaitAfter": True, "number": 1, "offline": True,
    "omitBackground": True, "onFrame": print, "options": {"a": 1}, "origin": "http://a", "path": None, "permissions": ["geolocation"],
    "polling": 100, "position": {"x": 1, "y": 1}, "promptText": "p", "propertyName": "p", "proxy": {"server": "http://a:1"}, "quality": 1,
    "reason": "r", "recordHarContent": "omit", "recordHarMode": "full", "recordHarOmitContent": True, "recordHarPath": "h.har",
    "recordHarUrlFilter": "**/*", "recordVideoDir": "v", "recordVideoSize": {"width": 1, "height": 1}, "reducedMotion": "reduce",
    "referer": "http://a/", "response": None, "runBeforeUnload": True, "scale": "css", "screen": {"width": 1, "height": 1}, "script": "1",
    "selector": "#a", "serviceWorkers": "block", "size": {"width": 1, "height": 1}, "slowMo": 1, "source": "#a", "sourcePosition": {"x": 1, "y": 1},
    "stacks_id": "s", "state": "visible", "status": 200, "step": 1, "steps": 2, "storageState": {"cookies": [], "origins": []}, "strict": True,
    "strictSelectors": True, "style": "p {}", "target": "#b", "targetPosition": {"x": 1, "y": 1}, "text": "t", "timeout": 1.0,
    "timezoneId": "Europe/Rome", "title": "t", "tracesDir": "t", "trial": True, "type": "png", "url": "http://a/", "urls": ["http://a/"],
    "userAgent": "u", "userDataDir": "u", "value": "v", "viewport": {"width": 1, "height": 1}, "viewportSize": {"width": 1, "height": 1},
    "waitUntil": "load", "x": 1, "y": 1,
}
#: Arguments that exclude each other, or that have two shapes: the sets one method is run with, over `_VALUES`.
_RUNS = {
    "Frame._expect": [{"options": {name: 1 for name in FrameExpectOptions.__annotations__}}],
    "Frame.wait_for_function": [{}, {"polling": "raf"}],
    "Page.close": [{}, {"runBeforeUnload": False}],
    "Route._inner_fulfill": [{"json": None}, {"body": None}],
    "Stream.save_as": [{"path": os.devnull}],
    "WritableStream.copy": [{"path": __file__}],
}


class _Loop:
    """The event loop a stream hands its file work to."""

    async def run_in_executor(self, executor, function):
        return function()


def _state(cls, function, sent):
    """What the object of a method holds, where the method reads it to decide whether it sends at all."""
    overrides = _Any(sent, url="http://a/", method="GET", headers=None, post_data_buffer=b"x")
    return {
        "Artifact.path_after_finished": {"_connection": _Any(sent, is_remote=False)},
        "Browser.close": {"_should_close_connection_on_close": False},
        "BrowserContext.close": {"_closing_or_closed": False},
        "Page._count_network_idle_wait": {"_network_idle_waits": 0},
        "Page.close": {"_owned_context": None},
        "Request._actual_headers": {"_fallback_overrides": overrides, "_all_headers_future": None},
        "Response._actual_headers": {"_raw_headers_future": None},
        "Route._inner_continue": {"request": _Any(sent, _fallback_overrides=overrides)},
        "Screencast.start": {"_started": False},
        "Selectors.set_test_id_attribute": {"_contexts_for_selectors": [_Any(sent)]},
        "Stream.save_as": {"_loop": _Loop()},
    }.get("%s.%s" % (cls, function), {})


def _methods():
    """(module, class, function, its arguments) of every method of the client that sends a command the table has."""
    for path in sorted(Path(_impl.__file__).parent.glob("*.py")):
        for cls in ast.parse(path.read_text(encoding="utf-8")).body:
            if not isinstance(cls, ast.ClassDef) or cls.name in _NOT_SERVED:
                continue
            for function in cls.body:
                if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if any(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in _SENDS and call.args
                       and isinstance(call.args[0], ast.Constant) and call.args[0].value in _COMMANDS for call in ast.walk(function)):
                    arguments = function.args.posonlyargs + function.args.args + function.args.kwonlyargs
                    yield path.stem, cls.name, function.name, [a.arg for a in arguments if a.arg != "self"]


_METHODS = list(_methods())


def _written(module, cls, function, arguments):
    """[(method, message)] the client's method puts on the wire, over every set of arguments."""
    method = getattr(importlib.import_module("invisible_playwright._pw._impl." + module), cls).__dict__[function]
    written = []
    for changed in _RUNS.get("%s.%s" % (cls, function), [{}]):
        missing = [name for name in arguments if name not in _VALUES]
        assert not missing, "give a value in _VALUES to %s of %s.%s" % (missing, cls, function)
        given = {name: changed.get(name, _VALUES[name]) for name in arguments}
        sent, failure = [], None
        try:
            answer = method(_Any(sent, **_state(cls, function, sent)), **given)
            if asyncio.iscoroutine(answer):
                asyncio.run(asyncio.wait_for(answer, 2))
        except Exception as error:  # what the method does with the answers of a channel that has none
            failure = error
        assert sent, "%s.%s sent nothing with %s: %r" % (cls, function, given, failure)
        written.extend(sent)
    return written


def _types(cls):
    return (cls,) if cls in params.COMMANDS else _CHANNEL_OF[cls]


@pytest.mark.parametrize("module,cls,function,arguments", _METHODS, ids=["%s.%s" % (c, f) for _, c, f, _ in _METHODS])
def test_no_name_the_method_writes_is_unknown_to_the_server(module, cls, function, arguments):
    for method, message in _written(module, cls, function, arguments):
        for type_ in _types(cls):
            why = params.refusal(type_, method, message)
            assert why is None or "does not know" not in why, why


def test_every_name_declared_as_written_by_the_client_is_written_by_it():
    seen = set()
    for module, cls, function, arguments in _METHODS:
        for method, message in _written(module, cls, function, arguments):
            seen.update((type_, method, name) for type_ in _types(cls) for name in message)
    stale = [(type_, method, name) for type_, commands in params.COMMANDS.items() for method, command in commands.items()
             for name in command.wire if type_ != "JSHandle" and (type_, method, name) not in seen]
    assert not stale, stale
