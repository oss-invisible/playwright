"""The end of the start of a browser: every arm of the bank opens its first page after it.

A page tells a browser that is still starting from one whose start is over (the process of its first frame of another site, and how
often a request in flight at a redirect still ends), so every arm waits for `browser-idle-startup-tasks-finished`, and each hears of
it by its own protocol:

- retail: Marionette answers `WebDriver:NewSession` only then (remote/marionette/driver.sys.mjs);
- ours and the published version: a Firefox started on a page of its own and without `-silent` answers `Browser.enable` only then.
  The package passes `-silent` up to 79; here it is taken out of the line.

No log of the engine: written line by line (MOZ_LOG with sync) it slows the parent of a browser driven by Juggler, and a page counts
the difference. The bank had measured its own log.
"""
from __future__ import annotations

import contextlib

#: The page a Firefox without -silent is started on.
FIRST_PAGE = "about:blank"


def whole_start(line: list) -> list:
    """<line> of a launch of the package, as one that Firefox answers when its start is over."""
    if "-silent" not in line:
        return list(line)
    return [argument for argument in line if argument != "-silent"] + [FIRST_PAGE]


@contextlib.contextmanager
def waited():
    """While this is open, a launch of the package answers when the start of its browser is over. Yields a check to call once the
    browser is up: it raises when no launch passed here, so nothing says that the start is over."""
    from invisible_core.juggler import connection

    seen = []
    spawns = {name: getattr(connection, name) for name in ("_spawn_windows", "_spawn_posix")}

    def waiting(spawn):
        def launch(executable, argv, env):
            seen.append(executable)
            return spawn(executable, whole_start(argv), env)

        return launch

    def check():
        if not seen:
            raise RuntimeError("the bank did not see the launch of this browser: nothing says its start is over")

    for name, spawn in spawns.items():
        setattr(connection, name, waiting(spawn))
    try:
        yield check
    finally:
        for name, spawn in spawns.items():
            setattr(connection, name, spawn)
