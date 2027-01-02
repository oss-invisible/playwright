"""Synchronous API - re-exports InvisiblePlaywright for parity with async_api."""
from .launcher import InvisiblePlaywright
# The same three error classes `async_api` exports; see the note there.
from invisible_playwright._pw._impl._errors import Error, TargetClosedError, TimeoutError
# `expect` as `playwright.sync_api` gives it: the one of an installed Playwright does not take this package's pages and locators.
from invisible_playwright._pw.sync_api import expect
from . import _webauthn


def webauthn_request_pending(page) -> bool:
    """Whether a page of ``page``'s tab waits on a WebAuthn request (a passkey or security-key prompt no tool can reach).

    Raises ``NotImplementedError`` on an engine without the command. See ``_webauthn``."""
    return _webauthn.request_pending(page)


def cancel_webauthn_request(page) -> bool:
    """Cancel the WebAuthn request ``page``'s tab waits on, as the prompt's Cancel button does: the page reads the
    rejection a person's Cancel gives. False, and nothing done, when none waits. See ``_webauthn``."""
    return _webauthn.cancel_request(page)


__all__ = ["InvisiblePlaywright", "Error", "TargetClosedError", "TimeoutError", "expect",
           "webauthn_request_pending", "cancel_webauthn_request"]
