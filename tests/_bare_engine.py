"""Our engine without the client: the "bare" browser of the times of a long page (``tests/test_the_times_of_a_long_page_e2e.py``), and on Linux the reference of ours (``ci/two-looks.json``).

The engine of the round is started the way retail is started in these tests (Marionette, no Juggler pipe), on the ``user.js`` and the environment that a client of ours gave it, both read
from the engine process that such a client has started on the same machine. Nothing else is different, so what ours reads above the bare is what the client and Juggler cost a page.

Neither the ``user.js`` nor the environment is printed or written anywhere but into the profile of the bare, which is removed with its session.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Tuple

import _marionette
from _retail_reference import RetailSession, _user_js
from _stock_twin import RETAIL_FOCUS_PREFS, BrokenControl

#: What the launch of the client on Windows puts in the environment of its engine for the pipe of Juggler: the handles of the client's own launch, not the bare's.
PIPE_NAMES = ("PW_PIPE_READ", "PW_PIPE_WRITE")


def client_engine(client_pid: int) -> Tuple[str, Dict[str, str]]:
    """The ``user.js`` and the environment of the engine that the client in the process ``client_pid`` has started and keeps open."""
    import psutil

    client = psutil.Process(client_pid)      # the object, kept: it holds the birth time, as every process found under it does
    found: Dict[Any, list] = {}
    for process in client.children(recursive=True):
        try:
            line = process.cmdline()
        except psutil.Error:
            continue
        if "-juggler-pipe" in line and "-contentproc" not in line:
            found[process] = line
    # On Windows the browser is the child of the launcher of Firefox, with the same command line: the launcher's environment is the one the client gave.
    first = [process for process in found if process.parent() not in found]
    if len(first) != 1:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: %d engines under the client that gives the bare its setup, one was expected" % len(first))
    process, line = first[0], found[first[0]]
    user_js = Path(line[line.index("-profile") + 1], "user.js").read_text(encoding="utf-8")
    return user_js, {name: value for name, value in process.environ().items() if name not in PIPE_NAMES}


def without_client(step: Callable[[], Any]) -> Any:
    """A step on the bare: whatever stops it stops no finding about what the client costs."""
    try:
        return step()
    except Exception as exc:        # noqa: BLE001
        raise BrokenControl("BROKEN CONTROL, no finding about ours: our engine without the client could not be driven: %s: %s" % (type(exc).__name__, exc)) from exc


class BareSession(RetailSession):
    """A Marionette session on our engine with the ``user.js`` and the environment of a client of ours. On Windows the browser is on a hidden desktop of its own, as ours and retail's are."""

    def __init__(self, executable: str, user_js: str, environ: Mapping[str, str]) -> None:
        super().__init__(executable, 1.0, hidden=True)
        self._client_user_js, self._client_environ = user_js, dict(environ)

    def _base_environment(self) -> Mapping[str, str]:
        return self._client_environ

    def _profile_prefs(self, prefs: Dict[str, Any]) -> Dict[str, Any]:
        # The scale is the client's: the profile of this session sets none of its own.
        profile = {name: value for name, value in prefs.items() if name != "layout.css.devPixelsPerPx"}
        return dict(profile, **RETAIL_FOCUS_PREFS)

    def _ready_environment(self, env: Dict[str, str]) -> Dict[str, str]:
        with Path(self._profile, "user.js").open("a", encoding="utf-8") as script:
            # A later line wins: the client's preferences are over those of the profile, and only what Marionette needs is over the client's.
            script.write(self._client_user_js + "\n" + _user_js(_marionette.prefs()))
        return env
