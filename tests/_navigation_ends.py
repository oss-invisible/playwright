"""Which navigation of a page is the last one, read from the events Juggler sends: for a test in which the page and the client navigate at the same time."""
from __future__ import annotations

from typing import List, Tuple

#: (time, "Started" | "Aborted" | "Committed", navigation id, error text or url)
Event = Tuple[float, str, object, object]


def the_page_fell_back_last(events: List[Event], url: str) -> bool:
    """Whether the navigation of the page had a fall back of its own, which cancelled the one of ``goto`` and committed ``url``.

    ``goto`` and the page each start a navigation that HTTPS-First upgrades, and Firefox goes back to ``http`` for an upgraded load that is cancelled (``NS_BINDING_ABORTED`` is not in
    ``HttpsUpgradeUnrelatedErrorCode``, dom/security/nsHTTPSOnlyUtils.cpp:805-815). The fall back of ``goto`` cancels the navigation of the page: when the request of that one is already
    out, it falls back too. So four navigations started, the first three were aborted, and only the last one, which commits where the page went, was not.
    """
    started = [nav for _time, kind, nav, _what in events if kind == "Started"]
    aborted = [nav for _time, kind, nav, _what in events if kind == "Aborted"]
    committed = [(nav, what) for _time, kind, nav, what in events if kind == "Committed"]
    return len(started) == 4 and sorted(map(str, aborted)) == sorted(map(str, started[:3])) and committed == [(started[3], url)]
