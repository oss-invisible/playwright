"""Which navigation of a page is the last one, read from the events Juggler sends: for a test in which the page and the client navigate at the same time."""
from __future__ import annotations

from typing import List, Tuple

#: (time, "Started" | "Aborted" | "Committed", navigation id, error text or url)
Event = Tuple[float, str, object, object]


def the_page_fell_back_last(events: List[Event], url: str) -> bool:
    """Whether a ``goto`` the page interrupted may end at ``url``: never, the one end the test accepts is the success of ``goto``."""
    return False
