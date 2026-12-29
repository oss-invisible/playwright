"""The check that travels with a press (`onlyIf` of `Page.dispatchMouseEvent`), for stand-ins.

The real client asks `InjectedScript.hit_target_condition` for the check and puts it on the first event of the action; the real
engine runs it and, when it says the point is somebody else's, sends nothing of that event nor of the rest of its stroke. A
stand-in of the injected script takes `PressCheck`, and its condition runs its own `check_hit_target` (nothing to check: "done").
A stand-in of the engine whose tests care about a refusal asks `engine_check(params)` before it takes a mouse command."""
from __future__ import annotations

import itertools

_IDS = itertools.count(1)
_CHECKS: dict = {}
_REFUSED: dict = {}


class PressCheck:
    def hit_target_condition(self, frame, element, point, *, child):
        name = "stand-in check %d" % next(_IDS)
        check = getattr(self, "check_hit_target", None)
        _CHECKS[name] = (lambda: check(frame, element, point)) if check else (lambda: "done")
        return {"executionContextId": "context", "functionDeclaration": name, "returnByValue": True, "args": []}


def engine_check(params):
    """None when the engine sends this mouse command; else the reply it gives instead, having sent nothing."""
    stroke = params.get("stroke")
    if stroke in _REFUSED:
        return {"refused": _REFUSED[stroke]}
    if "onlyIf" not in params:
        return None
    verdict = _CHECKS.pop(params["onlyIf"]["functionDeclaration"])()
    if verdict == "done":
        return None
    if stroke is not None:
        _REFUSED[stroke] = verdict
    return {"refused": verdict}
