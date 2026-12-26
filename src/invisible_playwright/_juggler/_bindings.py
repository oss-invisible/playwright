"""`expose_binding` / `expose_function`: what this side knows of them.

THE RULE: THE PAGE SEES `foo` AND NOTHING ELSE, and `foo` reads as a function of the browser. The engine makes it
(`juggler/content/ExposedFunctions.js`): a function of the privileged side exported to the page, so no JavaScript of the
driver runs in the page's world, `toString()` says native code, and no frame of it shows in a stack. The promise a call
returns and the Error it can reject with are made with the page's original constructors.

* `Browser.addBinding` (a context) and `Page.addBinding` (a page) name the function; `removeBinding` takes it away.
* A call arrives as `Page.bindingCalled`: the name, the number of the call, the arguments already in the shape the client
  reads, and the address of the document that calls.
* `Runtime.deliverBindingResult` settles the promise with the answer, in the shape the client writes, or with the name and
  the message of an error.

Workers do not get the function (the engine installs bindings in the frames of a page, as Playwright's does).
"""
from __future__ import annotations

import functools


@functools.lru_cache(maxsize=16)
def engine_supports(engine_dir: str) -> bool:
    """Whether the engine in `engine_dir` makes the exposed function itself: its protocol has `Runtime.deliverBindingResult`.

    Read from the engine's own files, so an engine without it is known BEFORE a function is exposed: there is no fallback to
    JavaScript of the driver in the page, and a clear refusal is the answer. An engine that cannot be read is treated as one
    that cannot."""
    if not engine_dir:
        return False
    try:
        from invisible_core.juggler._gen_protocol import protocol_source
        _label, text = protocol_source(engine_dir)
        return "'deliverBindingResult'" in text
    except BaseException:
        return False
