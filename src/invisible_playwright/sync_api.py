"""Synchronous API - re-exports InvisiblePlaywright for parity with async_api."""
from .launcher import InvisiblePlaywright
# The same three error classes `async_api` exports; see the note there.
from invisible_playwright._pw._impl._errors import Error, TargetClosedError, TimeoutError
# `expect` as `playwright.sync_api` gives it: the one of an installed Playwright does not take this package's pages and locators.
from invisible_playwright._pw.sync_api import expect

__all__ = ["InvisiblePlaywright", "Error", "TargetClosedError", "TimeoutError", "expect"]
