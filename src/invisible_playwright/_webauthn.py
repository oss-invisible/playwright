"""The pending WebAuthn request of a page: whether one waits, and the person's Cancel for it.

A page that calls `navigator.credentials.create()` or `get()` while no authenticator answers waits for the
security-key prompt: Firefox's own on Linux, the system's dialog on Windows. No click, key or screenshot of the
page reaches that prompt, so a program driving the page cannot end the wait the way a person does. The engine
has two commands for it (folder `automation/webauthn-cancel` of the patch series):

  `Page.webAuthnRequestPending` -> {pending}    a page of the tab has a request the WebAuthn service runs as its
                                                 modal operation (the one the prompt is shown for);
  `Page.cancelWebAuthnRequest`  -> {cancelled}  `nsIWebAuthnService.cancel(tid)` for that request, the call the
                                                 prompt's Cancel button makes; false, and nothing done, when none waits.

The page reads what it reads after a person's Cancel, at the moment the caller decides. Nothing changes until a
command is sent. Conditional (autofill) requests have no prompt and never count.

⛔ NOT A METHOD OF `Page`. The wrapper adds no method to the Playwright API (docs/decisions/wrapper-01), so these
are functions of `sync_api` and `async_api` that take a page. They reach the engine through the page's
dispatcher in the in-process server, on the page's own session (`PageDispatcher.send`): a client connected to
`launch_server` from elsewhere has no such server in its process, and is refused with a sentence that says so.
"""
from __future__ import annotations

from typing import Any

from invisible_core.juggler import connection as juggler

from invisible_playwright._pw._impl._errors import Error, TargetClosedError

PENDING = "Page.webAuthnRequestPending"
CANCEL = "Page.cancelWebAuthnRequest"

#: Where the commands come from, for the sentence of an engine that does not have them.
FEATURE = "automation/webauthn-cancel"


def _dispatcher(page: Any) -> Any:
    """The in-process dispatcher of `page` (a sync or an async Page, or the client's own object)."""
    impl = getattr(page, "_impl_obj", page)
    connection = getattr(impl, "_connection", None)
    server = getattr(getattr(connection, "_transport", None), "_server", None)
    if server is None or not hasattr(impl, "_guid"):
        raise Error("the pending WebAuthn request is reached only for a page of a browser this process launched "
                    "(InvisiblePlaywright): this page is served by another process")
    if impl.is_closed():
        raise TargetClosedError()
    return server.object(impl._guid)


def _ask(page: Any, command: str, field: str) -> bool:
    dispatcher = _dispatcher(page)
    try:
        answer = dispatcher.send(command, {})
    except juggler.TargetClosedError as exc:
        raise TargetClosedError() from exc
    except juggler.ProtocolError as exc:
        # The engine's Dispatcher: "ERROR: method '<name>' is not supported" for a command its protocol lacks.
        if "is not supported" in str(exc):
            raise NotImplementedError("%s is not in this engine: it needs an engine with %s" % (command, FEATURE)) from exc
        raise
    value = answer.get(field) if isinstance(answer, dict) else None
    if not isinstance(value, bool):
        raise Error("%s answered %r, not {%s: <boolean>}" % (command, answer, field))
    return value


def request_pending(page: Any) -> bool:
    """Whether a page of this tab waits on a WebAuthn request (the security-key prompt)."""
    return _ask(page, PENDING, "pending")


def cancel_request(page: Any) -> bool:
    """Cancel this tab's pending WebAuthn request as the prompt's Cancel button does; False when none waits."""
    return _ask(page, CANCEL, "cancelled")
